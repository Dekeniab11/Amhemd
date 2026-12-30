#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Amazon Warehouse (Amazon Resale) radar for amazon.eg.

Amazon renamed its used/returned store from "Amazon Warehouse" to
"Amazon Resale" on amazon.eg. Everything it sells sits under one seller id
(A2N2MP47XAP1MK), so the whole used catalogue is reachable with the seller
filter on the normal search pages -- no sign-in, no saved cookies.

Two facts shaped this file:

  * Search result cards for these items carry no price at all ("See options"),
    so a discount can only be read from the product page itself. That is what
    the scan does: one request per ASIN.
  * The catalogue is thousands of ASINs deep, far more than one hourly round
    can open. So the pool of ASINs and the scan position both live in
    warehouse_state.json, are committed back after every round, and each round
    walks on from where the last one stopped. A full sweep takes a few hours,
    the highest-discount items first is not possible, and the round says in its
    summary how much of the pool it covered.

Rules from Mohamed:
  * big appliances (fridges, washing machines, air conditioners, TVs, laptops)
    go out at 25% off or more, everything else at 50% or more;
  * every link carries his affiliate tag;
  * offers go to the warehouse channel, round summaries to his chat only;
  * anything at 80% or more is also copied to the main deals channel.
"""
import asyncio
import html as H
import json
import os
import re
import sys
import time
import urllib.parse

import requests
from playwright.async_api import async_playwright

from main_channel import maybe_forward

SELLER = (os.environ.get("WAREHOUSE_SELLER") or "A2N2MP47XAP1MK").strip()
TELEGRAM_TOKEN = (os.environ.get("WAREHOUSE_TELEGRAM_TOKEN") or "").strip()
CHANNEL_ID = (os.environ.get("WAREHOUSE_CHAT_ID") or "").strip()
OWNER_CHAT_ID = (os.environ.get("WAREHOUSE_OWNER_CHAT_ID") or "").strip()

MIN_DISCOUNT = int((os.environ.get("WAREHOUSE_MIN_DISCOUNT") or "50").strip())
BIG_MIN_DISCOUNT = int((os.environ.get("WAREHOUSE_BIG_MIN_DISCOUNT") or "25").strip())
MAX_RUN_SECONDS = int((os.environ.get("MAX_RUN_SECONDS") or "1140").strip())
CONCURRENCY = int((os.environ.get("WAREHOUSE_CONCURRENCY") or "4").strip())
POOL_PAGES_PER_RUN = int((os.environ.get("WAREHOUSE_POOL_PAGES") or "40").strip())
SCAN_BUDGET = int((os.environ.get("WAREHOUSE_SCAN_BUDGET") or "700").strip())
STATE_FILE = (os.environ.get("WAREHOUSE_STATE") or "warehouse_state.json").strip()
DRY_RUN = (os.environ.get("WAREHOUSE_DRY_RUN") or "").strip() not in ("", "0")

AFFILIATE_TAG = "shoppingof14-21"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

BASE = "https://www.amazon.eg"


def with_affiliate_tag(url):
    # Same helper as amazon_now_bot.py, same tag, same params left alone.
    if not url or not AFFILIATE_TAG:
        return url
    u = str(url).strip()
    if "amazon.eg" not in u:
        return url
    if re.search(r"[?&]tag=", u):
        return url
    sep = "&" if "?" in u else "?"
    return f"{u}{sep}tag={AFFILIATE_TAG}"


# ---------------------------------------------------------------- state

def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            st = json.load(fh)
    except Exception:
        st = {}
    st.setdefault("pool", [])
    st.setdefault("pool_page", 1)
    st.setdefault("pool_done", False)
    st.setdefault("scan_idx", 0)
    st.setdefault("sent", {})
    st.setdefault("rounds", 0)
    return st


def save_state(st):
    st["updated"] = int(time.time())
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False, indent=0)
    os.replace(tmp, STATE_FILE)


# ---------------------------------------------------------------- parsing

def to_text(h):
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", h)
    t = H.unescape(re.sub(r"<[^>]+>", "\n", t))
    t = t.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t


def money(s):
    try:
        return round(float(str(s).replace(",", "")), 2)
    except Exception:
        return None


BIG_BC = (
    "large appliances", "refrigerators", "washing machines", "air conditioners",
    "televisions", "laptops", "home appliances", "major appliances", "freezers",
    "washers & dryers", "washer dryers", "air conditioners & fans",
)
BIG_TITLE = re.compile(
    r"(refrigerator|fridge|freezer|washing machine|washer|dryer|air conditioner"
    r"|airconditioner|split ac|television|smart tv|led tv|\btv\b|laptop|notebook"
    r"|ثلاج|تلاج|غسال|تكييف|تلفزيون|شاشة|لاب ?توب|كمبيوتر محمول)", re.I)
NOT_BIG_TITLE = re.compile(
    r"(bag|backpack|case|cover|sleeve|skin|stand|mount|holder|protector|screen protector"
    r"|charger|adapter|cable|remote control|wall bracket|filter for|bracket|keyboard cover"
    r"|حافظة|شنطة|كفر|استاند|حامل|ريموت)", re.I)


def classify(h, text, title):
    """'big' gets the 25% rule, everything else the 50% rule."""
    i = h.find("wayfinding-breadcrumbs_feature_div")
    crumbs = ""
    if i > 0:
        crumbs = to_text(h[i:i + 4000]).lower()
    if any(k in crumbs for k in BIG_BC):
        return "big"
    if BIG_TITLE.search(title or "") and not NOT_BIG_TITLE.search(title or ""):
        return "big"
    return "other"


def parse_dp(h):
    """Read title, prices and condition out of one product page."""
    out = {"title": "", "new": None, "used": None, "condition": "", "list": None,
           "img": "", "crumbs": "", "big": "other", "blocked": False, "avail": True}
    if not h:
        out["blocked"] = True
        return out
    low = h.lower()
    if "api-services-support@amazon.com" in low or "captcha" in low[:20000] or "robot check" in low:
        out["blocked"] = True
        return out
    m = re.search(r'id="productTitle"[^>]*>\s*(.*?)</span>', h, re.S)
    if not m:
        out["blocked"] = True
        return out
    out["title"] = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", "", m.group(1)))).strip()

    t = to_text(h)
    new = re.search(r"Buy New\s*\nEGP\s?([\d,]+\.\d{2})", t)
    if new:
        out["new"] = money(new.group(1))
    lst = (re.search(r"List Price:?\s*EGP\s?([\d,]+\.\d{2})", t)
           or re.search(r"M\.R\.P\.?:?\s*EGP\s?([\d,]+\.\d{2})", t)
           or re.search(r"Was:?\s*EGP\s?([\d,]+\.\d{2})", t))
    if lst:
        out["list"] = money(lst.group(1))

    best = None
    for m in re.finditer(r"Used\s*[\u2013\u2014-]\s*([A-Za-z ]{3,20})\s*\nEGP\s?([\d,]+\.\d{2})", t):
        price = money(m.group(2))
        if price is None:
            continue
        tail = t[m.end():m.end() + 900]
        if "Amazon Resale" not in tail:
            continue
        if best is None or price < best[1]:
            best = (m.group(1).strip(), price)
    if best:
        out["condition"], out["used"] = best

    img = (re.search(r'data-old-hires="([^"]+)"', h)
           or re.search(r'id="landingImage"[^>]*src="([^"]+)"', h)
           or re.search(r'"hiRes":"([^"]+)"', h))
    if img:
        out["img"] = img.group(1)

    if "currently unavailable" in t.lower()[:6000] and not out["used"]:
        out["avail"] = False

    out["big"] = classify(h, t, out["title"])
    return out


def evaluate(p):
    """Return (discount, reference price, threshold) or None."""
    used = p.get("used")
    if not used:
        return None
    new, lst = p.get("new"), p.get("list")
    ref = None
    # The "Buy New" block can belong to another variant, which shows up as a
    # new price well above the item's own list price. Trust it only then.
    if new and (not lst or new <= lst * 1.05):
        ref = new
    elif lst:
        ref = lst
    elif new:
        ref = new
    if not ref or ref <= used:
        return None
    disc = round((ref - used) / ref * 100)
    threshold = BIG_MIN_DISCOUNT if p.get("big") == "big" else MIN_DISCOUNT
    return disc, ref, threshold


# ---------------------------------------------------------------- telegram

TELEGRAM_MIN_GAP = float((os.environ.get("WAREHOUSE_TG_GAP") or "2.5").strip())
_last_send = [0.0]


def _post(url, payload):
    """One Telegram call, paced and retried.

    A round can send twenty offers in a few seconds, and Telegram answers a
    burst with 429 "Too Many Requests: retry after N" - the first real round
    lost its photos that way. So every call waits out the gap, and a 429 is
    waited out and retried instead of dropped.
    """
    if DRY_RUN or not TELEGRAM_TOKEN:
        print("DRY SEND ->", payload.get("chat_id"), str(payload.get("caption") or payload.get("text"))[:200])
        return True
    for _attempt in range(3):
        gap = TELEGRAM_MIN_GAP - (time.time() - _last_send[0])
        if gap > 0:
            time.sleep(gap)
        try:
            r = requests.post(url, json=payload, timeout=20)
        except Exception as e:
            print("Telegram exception", type(e).__name__)
            return False
        _last_send[0] = time.time()
        if r.status_code == 200:
            return True
        if r.status_code == 429:
            wait = 5
            try:
                wait = int((r.json().get("parameters") or {}).get("retry_after") or 5)
            except Exception:
                pass
            print("Telegram 429: waiting", wait, "s")
            time.sleep(min(wait + 1, 65))
            continue
        print("Telegram error", r.status_code, r.text[:160])
        return False
    print("Telegram: gave up after 3 tries")
    return False


def send_offer(caption, img, buttons):
    if not CHANNEL_ID:
        print("NO CHANNEL ID YET -> would send:", caption[:180].replace("\n", " | "))
        return False
    api = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
    hi = re.sub(r"\._[^.]+_\.", "._SL500_.", img) if img else ""
    if hi:
        payload = {"chat_id": CHANNEL_ID, "photo": hi, "caption": caption[:1020]}
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        if _post(api + "/sendPhoto", payload):
            return True
    payload = {"chat_id": CHANNEL_ID, "text": caption}
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}
    return _post(api + "/sendMessage", payload)


def send_owner_text(text):
    cid = OWNER_CHAT_ID or ""
    if not cid or not TELEGRAM_TOKEN:
        print("SUMMARY:", text.replace("\n", " | "))
        return
    _post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
          {"chat_id": cid, "text": text})


# ---------------------------------------------------------------- scan

async def fetch_listing(ctx, page_no):
    url = f"{BASE}/-/en/s?me={SELLER}&page={page_no}"
    r = await ctx.request.get(url, timeout=45000)
    h = await r.text()
    if r.status != 200 or "s-search-result" not in h:
        # A bare request can be refused where a rendered page gets through.
        page = await ctx.new_page()
        try:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            h = await page.content()
            if resp is None or resp.status != 200:
                return (resp.status if resp else 0), []
        finally:
            await page.close()
        if "s-search-result" not in h:
            return 503, []
    if "api-services-support@amazon.com" in h.lower() and "s-search-result" not in h:
        return 503, []
    asins = []
    for m in re.finditer(r"/dp/([A-Z0-9]{10})", h):
        a = m.group(1)
        if a not in asins:
            asins.append(a)
    return 200, asins


async def fetch_dp(ctx, sem, asin, stats):
    async with sem:
        url = f"{BASE}/-/en/dp/{asin}"
        try:
            r = await ctx.request.get(url, timeout=45000)
            h = await r.text()
            p = parse_dp(h)
            if p.get("blocked"):
                stats["soft_fail"] += 1
                # One retry as a real navigation: a rendered page gets through
                # where a bare request is refused.
                page = await ctx.new_page()
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                    p = parse_dp(await page.content())
                finally:
                    await page.close()
            return asin, p
        except Exception as e:
            stats["errors"] += 1
            print("fetch error", asin, type(e).__name__)
            return asin, None


def caption_for(asin, p, disc, ref):
    link = with_affiliate_tag(f"{BASE}/dp/{asin}")
    cond = p.get("condition") or "مستعمل"
    header = f"🛒 خصم {disc}% في أمازون المستعمل (Warehouse)"
    return (
        f"{header}\n"
        f"📦 {p['title'][:180]}\n"
        f"🏷 الحالة: مستعمل – {cond}\n"
        f"💰 {p['used']:.0f} جنيه بدل {ref:.0f}\n"
        f"🔗 {link}"
    ), link


async def main():
    st = load_state()
    started = time.time()
    stats = {"checked": 0, "sent": 0, "max_disc": 0, "soft_fail": 0, "errors": 0,
             "qualifying": 0, "pages": 0}

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = await browser.new_context(
            user_agent=UA, locale="en-EG", viewport={"width": 1400, "height": 900},
            extra_http_headers={"Accept-Language": "en-EG,en;q=0.9"})
        async def _route(route):
            if route.request.resource_type in ("image", "media", "font", "stylesheet"):
                await route.abort()
            else:
                await route.continue_()
        await ctx.route("**/*", _route)
        page = await ctx.new_page()
        await page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(1500)

        # ---- 1. grow the pool of ASINs sold by Amazon Resale
        if st["pool_done"]:
            print("pool: previous sweep finished, starting a fresh one")
            st["pool"], st["pool_page"], st["pool_done"] = [], 1, False
        pages_this_run = 0
        while pages_this_run < POOL_PAGES_PER_RUN and time.time() - started < MAX_RUN_SECONDS - 240:
            status, asins = await fetch_listing(ctx, st["pool_page"])
            pages_this_run += 1
            stats["pages"] += 1
            if status != 200:
                print("listing page", st["pool_page"], "->", status, "stopping enumeration")
                break
            if not asins:
                print("listing page", st["pool_page"], "empty: pool complete")
                st["pool_done"] = True
                break
            known = set(st["pool"])
            added = [a for a in asins if a not in known]
            st["pool"].extend(added)
            st["pool_page"] += 1
            await asyncio.sleep(0.4)
        print(f"pool: {len(st['pool'])} ASINs, next page {st['pool_page']}, done={st['pool_done']}")

        # ---- 2. scan the next slice of the pool
        sem = asyncio.Semaphore(CONCURRENCY)
        sent = st["sent"]
        pool = st["pool"]
        idx = st["scan_idx"] % max(len(pool), 1)
        order = pool[idx:] + pool[:idx]
        batch = []
        for a in order:
            if len(batch) >= SCAN_BUDGET:
                break
            if time.time() - started > MAX_RUN_SECONDS - 150:
                break
            batch.append(a)
        print(f"scan: {len(batch)} ASINs starting at pool position {idx}")

        results = await asyncio.gather(*[fetch_dp(ctx, sem, a, stats) for a in batch])

        for asin, p in results:
            if not p or not p.get("used"):
                continue
            stats["checked"] += 1
            ev = evaluate(p)
            if not ev:
                continue
            disc, ref, threshold = ev
            if disc > stats["max_disc"]:
                stats["max_disc"] = disc
            if disc < threshold:
                continue
            stats["qualifying"] += 1
            prev = sent.get(asin)
            if prev and p["used"] >= prev.get("p", 0) * 0.95:
                continue  # already sent, and no real price drop since
            caption, link = caption_for(asin, p, disc, ref)
            buttons = [[{"text": "📦 صفحة المنتج", "url": link}]]
            if send_offer(caption, p.get("img"), buttons):
                sent[asin] = {"p": p["used"], "t": int(time.time()), "d": disc}
                stats["sent"] += 1
                print("SENT LINK:", link, "|", disc, "%", "|", p["big"])
                if TELEGRAM_TOKEN and not DRY_RUN:
                    maybe_forward(TELEGRAM_TOKEN, caption, photo=p.get("img") or "", buttons=buttons)

        await browser.close()

    st["scan_idx"] = (idx + len(batch)) % max(len(pool), 1)
    if st["pool_done"] and st["scan_idx"] == 0:
        pass
    st["rounds"] += 1
    save_state(st)

    covered = 100.0 * len(batch) / len(pool) if pool else 0
    summary = (
        "🏁 انتهت جولة أمازون المستعمل (Warehouse):\n"
        f"• فُحص: {stats['checked']} منتج مستعمل\n"
        f"• أُرسل: {stats['sent']} عرض\n"
        f"• أعلى خصم: {stats['max_disc']}%\n"
        f"• حجم القائمة: {len(pool)} منتج (تغطية هذه الجولة {covered:.0f}%)\n"
        f"• صفحات القائمة الجديدة: {stats['pages']} | فشل مؤقت: {stats['soft_fail']}"
    )
    print(summary)
    send_owner_text(summary)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print("ROUND FAILED:", type(e).__name__, e)
        sys.exit(1)
