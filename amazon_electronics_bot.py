#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Amazon Egypt electronics deals radar.

Scans the electronics departments of amazon.eg, works each product's discount
out of the prices Amazon itself shows (current vs struck-through), and sends
every offer that clears its section's threshold to the electronics bot's
channel and the owner's chats. The round summary goes to the owner's chats
only, never to a channel.

Mohamed's rules, kept from the old electronics bot (Dec 9 2026) and updated by
him on Dec 30 2026:
  * every electronics department is scanned, not only the eleven sections the
    old bot had; a section with no threshold of its own takes the 50% default
  * sneakers 60%, fridges 20% (the two numbers he set on Dec 9)
  * an offer already sent is not sent again unless its discount climbed to
    REPEAT_HIGH_DISCOUNT_MIN (66%) and the price actually dropped
  * any offer at 80% or more is also copied to the main deals channel
  * every product link carries his Amazon Associates tag, through the same
    with_affiliate_tag() helper the Amazon Now radar uses

Env:
  AMAZON_TELEGRAM_TOKEN   bot token of the electronics bot (@Amazonsas2bot)
  AMAZON_CHAT_ID          channel + owner chats, comma separated (offers)
  AMAZON_OWNER_CHAT_ID    owner chats only (round summary); falls back to the
                          non-channel ids of AMAZON_CHAT_ID
  AMAZON_COOKIES          amazon.eg cookies (JSON, same shape as the Now radar)
  AFFILIATE_TAG           default shoppingof14-21
  DEFAULT_MIN_DISCOUNT_PERCENT  default 50
  MAX_PAGES_PER_SECTION   default 2
  MAX_RUN_SECONDS         default 1500
"""

import json
import os
import re
import sys
import time
import urllib.parse

import requests

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover - the workflow installs it
    sync_playwright = None

# His existing helper, so an Amazon link is tagged the same way in every radar.
try:
    from amazon_now_bot import with_affiliate_tag
except Exception:  # pragma: no cover - identical fallback
    def with_affiliate_tag(url):
        tag = (os.environ.get("AFFILIATE_TAG") or "shoppingof14-21").strip()
        if not url or not tag:
            return url
        u = str(url).strip()
        if "amazon.eg" not in u:
            return url
        if re.search(r"[?&]tag=", u):
            return url
        sep = "&" if "?" in u else "?"
        return "%s%stag=%s" % (u, sep, tag)

TELEGRAM_TOKEN = (os.environ.get("AMAZON_TELEGRAM_TOKEN") or "").strip()
CHAT_RAW = (
    os.environ.get("AMAZON_CHAT_ID")
    or os.environ.get("NOW_CHAT_ID")
    or os.environ.get("CHAT_ID")
    or ""
).strip()
OWNER_RAW = (
    os.environ.get("AMAZON_OWNER_CHAT_ID")
    or os.environ.get("NOW_OWNER_CHAT_ID")
    or ""
).strip()
COOKIES_RAW = (os.environ.get("AMAZON_COOKIES") or "").strip()

DEFAULT_MIN_DISCOUNT = int((os.environ.get("DEFAULT_MIN_DISCOUNT_PERCENT") or "50").strip())
MAX_PAGES = int((os.environ.get("MAX_PAGES_PER_SECTION") or "2").strip())
MAX_RUN_SECONDS = int((os.environ.get("MAX_RUN_SECONDS") or "1500").strip())
MAX_SECTIONS = int((os.environ.get("MAX_SECTIONS") or "40").strip())
REPEAT_HIGH_DISCOUNT_MIN = int((os.environ.get("REPEAT_HIGH_DISCOUNT_MIN") or "66").strip())
HEADED = (os.environ.get("HEADED") or "").strip() == "1"

STATE_FILE = "sent_amazon_electronics.json"
BASE = "https://www.amazon.eg"
SEARCH = BASE + "/s?i={alias}&language=ar_AE"
ENTRY_ALIAS = "electronics"

# Section thresholds he set by name, matched against the label the site shows.
# Anything not matched takes DEFAULT_MIN_DISCOUNT.
SECTION_RULES = [
    (("كوتش", "sneaker", "أحذية رياضية", "running shoes"), 60),
    (("ثلاج", "refrigerat", "fridge", "freezer"), 20),
]

# Used only when the site's own department tree cannot be read.
FALLBACK_SECTIONS = [
    ("الإلكترونيات", "electronics"),
    ("الكمبيوتر", "computers"),
    ("الموبايلات", "mobile"),
    ("الأجهزة المنزلية", "appliances"),
    ("التلفزيونات", "televisions"),
    ("السماعات", "headphones"),
    ("الساعات الذكية", "wearable-technology"),
    ("الكاميرات", "camera"),
    ("ألعاب الفيديو", "videogames"),
    ("الأجهزة اللوحية", "tablets"),
]

AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789.")


# ------------------------------------------------------------------ helpers
def log(msg):
    print(msg, flush=True)


def to_price(text):
    """'‏1,234.00 جنيه' -> 1234.0, or None when there is no number."""
    if not text:
        return None
    s = str(text).translate(AR_DIGITS).replace(",", "").replace("\u200f", "").replace("\u200e", "")
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def product_link(asin):
    return with_affiliate_tag("https://www.amazon.eg/dp/%s" % asin)


def cart_link(asin):
    return with_affiliate_tag(
        "https://www.amazon.eg/gp/aws/cart/add.html?ASIN.1=%s&Quantity.1=1" % asin
    )


def section_threshold(label):
    low = (label or "").lower()
    for words, value in SECTION_RULES:
        for w in words:
            if w in low:
                return value
    return DEFAULT_MIN_DISCOUNT


def fmt_price(value):
    if value is None:
        return "—"
    if abs(value - round(value)) < 0.005:
        return "{:,}".format(int(round(value)))
    return "{:,.2f}".format(value)


# ------------------------------------------------------------------ state
def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, STATE_FILE)


# --------------------------------------------------------------- telegram
def _split_ids(raw, owners_only=False):
    ids = [c.strip() for c in (raw or "").split(",") if c.strip()]
    if owners_only:
        ids = [c for c in ids if not c.startswith("-100")]
    return ids


def offer_targets():
    """The electronics channel plus the owner's own chats.

    AMAZON_CHAT_ID holds the electronics channel; the owner chats come from the
    shared chat secret, with anything starting with -100 (a channel) dropped so
    an offer can never land in another bot's channel. An unset channel leaves
    the owner chats alone rather than guessing one.
    """
    ids = []
    for cid in _split_ids(os.environ.get("AMAZON_CHAT_ID") or ""):
        if cid not in ids:
            ids.append(cid)
    for cid in _split_ids(CHAT_RAW, owners_only=True):
        if cid not in ids:
            ids.append(cid)
    return ids


def summary_targets():
    if OWNER_RAW:
        return _split_ids(OWNER_RAW)
    return _split_ids(CHAT_RAW, owners_only=True)


def send_text(text, targets):
    if not TELEGRAM_TOKEN or not targets:
        log("TELEGRAM: no token or no target, summary dropped")
        return False
    ok = False
    for cid in targets:
        try:
            r = requests.post(
                "https://api.telegram.org/bot%s/sendMessage" % TELEGRAM_TOKEN,
                json={"chat_id": cid, "text": text, "disable_web_page_preview": True},
                timeout=20,
            )
            if r.status_code == 200:
                ok = True
            else:
                log("TELEGRAM: summary to %s… -> %s" % (cid[:6], r.status_code))
        except Exception as exc:
            log("TELEGRAM: summary to %s… failed: %s" % (cid[:6], type(exc).__name__))
    return ok


def send_offer(caption, photo="", link="", asin=""):
    if not TELEGRAM_TOKEN:
        log("TELEGRAM: no token, offer dropped")
        return False
    targets = offer_targets()
    if not targets:
        log("TELEGRAM: no offer target, offer dropped")
        return False
    buttons = []
    if asin:
        buttons.append([{"text": "🛒 أضف للسلة فوراً", "url": cart_link(asin)}])
    if link:
        buttons.append([{"text": "📦 صفحة المنتج", "url": link}])
    reply_markup = {"inline_keyboard": buttons} if buttons else None
    sent = False
    for cid in targets:
        delivered = False
        if photo:
            payload = {"chat_id": cid, "photo": photo, "caption": caption[:1020]}
            if reply_markup:
                payload["reply_markup"] = reply_markup
            try:
                r = requests.post(
                    "https://api.telegram.org/bot%s/sendPhoto" % TELEGRAM_TOKEN,
                    json=payload, timeout=25,
                )
                if r.status_code == 200:
                    delivered = True
            except Exception:
                pass
        if not delivered:
            payload = {"chat_id": cid, "text": caption, "disable_web_page_preview": False}
            if reply_markup:
                payload["reply_markup"] = reply_markup
            try:
                r = requests.post(
                    "https://api.telegram.org/bot%s/sendMessage" % TELEGRAM_TOKEN,
                    json=payload, timeout=20,
                )
                if r.status_code == 200:
                    delivered = True
            except Exception:
                pass
        if delivered:
            sent = True
        else:
            log("TELEGRAM: offer to %s… failed" % cid[:6])
    return sent


def forward_to_main_channel(caption, photo=""):
    """80%+ offers are copied to the main deals channel by the shared helper."""
    try:
        import main_channel
        return main_channel.maybe_forward(TELEGRAM_TOKEN, caption, photo or "")
    except Exception as exc:
        log("MAIN CHANNEL: skipped (%s)" % type(exc).__name__)
        return False


# ---------------------------------------------------------------- cookies
def parse_cookies(raw):
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except Exception:
        log("COOKIES: AMAZON_COOKIES is not valid JSON")
        return []
    far = int(time.time()) + 180 * 86400
    out = []
    for c in items:
        if not isinstance(c, dict) or not c.get("name") or c.get("value") is None:
            continue
        domain = str(c.get("domain") or ".amazon.eg")
        if "amazon.eg" not in domain:
            continue
        cookie = {
            "name": str(c["name"]),
            "value": str(c["value"]),
            "domain": domain,
            "path": c.get("path", "/"),
            "secure": bool(c.get("secure", True)),
            "httpOnly": bool(c.get("httpOnly", False)),
            "expires": far,
        }
        same = str(c.get("sameSite", "")).lower()
        if same == "strict":
            cookie["sameSite"] = "Strict"
        elif same == "lax":
            cookie["sameSite"] = "Lax"
        elif same in ("none", "no_restriction"):
            cookie["sameSite"] = "None"
            cookie["secure"] = True
        out.append(cookie)
    return out


# ----------------------------------------------------------------- parsing
CARD_JS = """
() => Array.from(document.querySelectorAll('div[data-asin]'))
  .map(card => {
    const asin = (card.getAttribute('data-asin') || '').trim();
    if (!asin) return null;
    // Search results and browse grids share data-asin; a product tile always
    // carries a price, which is what tells it apart from the cart or nav widgets.
    const priceEl = card.querySelector('.a-price:not(.a-text-price) .a-offscreen')
                 || card.querySelector('.a-price .a-offscreen');
    if (!priceEl) return null;
    const h2 = card.querySelector('h2, h3');
    const imgEl = card.querySelector('img.s-image, img[src*="images-amazon"], img[data-image-index]');
    const listEl = card.querySelector('span.a-price.a-text-price .a-offscreen')
                || card.querySelector('.a-text-price .a-offscreen');
    const text = (card.innerText || '');
    const badge = text.match(/-\\s?(\\d{1,2})\\s?%/);
    const alt = imgEl ? (imgEl.getAttribute('alt') || '') : '';
    return {
      asin: asin,
      title: h2 ? (h2.innerText || '').trim().replace(/\\s+/g, ' ') : alt.trim().replace(/\\s+/g, ' '),
      price: priceEl ? priceEl.textContent : '',
      list: listEl ? listEl.textContent : '',
      img: imgEl ? imgEl.src : '',
      badge: badge ? badge[1] : '',
      sponsored: /Sponsored|مُموّل|مدعوم/.test(text)
    };
  })
  .filter(x => x && x.asin && (x.title || x.img))
"""


def read_cards(page):
    try:
        return page.evaluate(CARD_JS) or []
    except Exception as exc:
        log("PARSE: card read failed (%s)" % type(exc).__name__)
        return []


ELECTRONICS_HINTS = (
    "mobile", "phone", "electronic", "computer", "laptop", "tablet", "appliance",
    "headphone", "camera", "video game", "videogame", "wearable", "smart", "tv",
    "television", "pc", "monitor", "printer", "network", "audio", "speaker",
    "power", "kitchen", "console", "gaming", "storage", "accessor",
    "موبايل", "هاتف", "إلكترون", "الكترون", "كمبيوتر", "لاب توب", "تابلت",
    "أجهزة", "اجهزة", "سماع", "كاميرا", "ألعاب", "العاب", "ساعة", "تلفزي",
    "شاش", "طابع", "شبك", "صوت", "مطبخ", "منزل",
)


def looks_electronics(label):
    low = (label or "").lower()
    return any(h in low for h in ELECTRONICS_HINTS)


def section_links(page):
    """Every /s?i= or ?node= link on the page, as (label, url)."""
    try:
        links = page.evaluate(
            """
            () => Array.from(document.querySelectorAll('a[href*="/s?i="], a[href*="node="]'))
              .map(a => ({href: a.getAttribute('href') || '',
                          label: (a.innerText || '').trim().replace(/\\s+/g, ' ')}))
              .filter(x => x.label && x.label.length <= 60)
            """
        )
    except Exception as exc:
        log("DISCOVER: nav read failed (%s)" % type(exc).__name__)
        return []
    out = []
    for item in links or []:
        href = item.get("href") or ""
        label = item.get("label") or ""
        if not href.startswith("/"):
            continue
        if "/s?i=" in href:
            alias = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("i", [""])[0]
            if not alias:
                continue
            out.append((label, "i:" + alias, SEARCH.format(alias=alias)))
        elif "node=" in href:
            node = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("node", [""])[0]
            if not node:
                continue
            out.append((label, "node:" + node,
                        BASE + "/s?rh=n%%3A%s&language=ar_AE" % node))
    return out


def discover_sections(page):
    """The electronics departments the site itself lists.

    The search page carries a left-hand department tree for the category it is
    showing, so that tree is the section list. When it is missing the top nav
    is filtered down to the electronics departments, and when even that fails
    the built-in list is used.
    """
    url = SEARCH.format(alias=ENTRY_ALIAS)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except Exception as exc:
        log("DISCOVER: could not open %s (%s)" % (url, type(exc).__name__))
        return []
    if "/ap/signin" in (page.url or ""):
        log("DISCOVER: bounced to sign-in, cookies need renewing")
        return []

    tree = []
    try:
        tree = page.evaluate(
            """
            () => Array.from(document.querySelectorAll(
                '#departments a, #departments-refinement a, [data-testid="departments"] a'))
              .map(a => ({href: a.getAttribute('href') || '',
                          label: (a.innerText || '').trim().replace(/\\s+/g, ' ')}))
              .filter(x => x.label && x.label.length <= 60)
            """
        ) or []
    except Exception:
        tree = []
    log("DISCOVER: %d links in the department tree" % len(tree))

    found = []
    seen = set()
    if len(tree) >= 3:
        for item in tree:
            href = item.get("href") or ""
            label = item.get("label") or ""
            if not href.startswith("/"):
                continue
            if "/s?i=" in href:
                alias = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("i", [""])[0]
                key = "i:" + alias
                target = SEARCH.format(alias=alias) if alias else ""
            elif "node=" in href:
                node = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("node", [""])[0]
                key = "node:" + node
                target = BASE + "/s?rh=n%%3A%s&language=ar_AE" % node if node else ""
            else:
                continue
            if not target or key in seen:
                continue
            seen.add(key)
            found.append((label, target))
    if not found:
        log("DISCOVER: no department tree, falling back to the electronics top nav")
        for label, key, target in section_links(page):
            if key in seen or not looks_electronics(label):
                continue
            seen.add(key)
            found.append((label, target))
    log("DISCOVER: %d sections selected" % len(found))
    return found


def page_facts(page):
    try:
        return page.evaluate(
            """
            () => ({
              title: document.title || '',
              url: location.href || '',
              asins: document.querySelectorAll('div[data-asin]').length,
              results: document.querySelectorAll('div[data-asin][data-component-type="s-search-result"]').length,
              body: (document.body ? (document.body.innerText || '').slice(0, 180).replace(/\\s+/g, ' ') : '')
            })
            """
        )
    except Exception as exc:
        return {"error": type(exc).__name__}


# -------------------------------------------------------------------- main
def run():
    started = time.time()
    state = load_state()
    offers_sent = 0
    checked = 0
    top_discount = 0
    sample_link = ""
    section_report = []
    seen_this_round = set()

    if sync_playwright is None:
        log("FATAL: playwright is not installed")
        return 2

    cookies = parse_cookies(COOKIES_RAW)
    log("COOKIES: %d amazon.eg cookies loaded" % len(cookies))
    log("TARGETS: offers -> %d, summary -> %d" % (len(offer_targets()), len(summary_targets())))
    if TELEGRAM_TOKEN:
        try:
            me = requests.get(
                "https://api.telegram.org/bot%s/getMe" % TELEGRAM_TOKEN, timeout=20
            ).json()
            log("BOT: @%s" % ((me.get("result") or {}).get("username") or "unknown"))
        except Exception as exc:
            log("BOT: getMe failed (%s)" % type(exc).__name__)
    else:
        log("BOT: no token in AMAZON_TELEGRAM_TOKEN")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=not HEADED,
            args=["--no-sandbox", "--disable-dev-shm-usage",
                  "--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            locale="ar-EG",
            viewport={"width": 1366, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
        )
        if cookies:
            try:
                context.add_cookies(cookies)
            except Exception as exc:
                log("COOKIES: rejected (%s)" % type(exc).__name__)
        page = context.new_page()

        sections = discover_sections(page)
        if len(sections) < 4:
            log("DISCOVER: falling back to the built-in section list")
            sections = [(label, SEARCH.format(alias=alias)) for label, alias in FALLBACK_SECTIONS]
        sections = sections[:MAX_SECTIONS]
        log("SECTIONS: %d to scan" % len(sections))

        for label, url in sections:
            if time.time() - started > MAX_RUN_SECONDS:
                log("CLOCK: stopping before section %s" % label)
                break
            threshold = section_threshold(label)
            section_checked = 0
            section_sent = 0
            for page_no in range(1, MAX_PAGES + 1):
                if time.time() - started > MAX_RUN_SECONDS:
                    break
                page_url = url + ("&page=%d" % page_no if page_no > 1 else "")
                try:
                    page.goto(page_url, wait_until="domcontentloaded", timeout=45000)
                except Exception as exc:
                    log("SECTION %s page %d: load failed (%s)" % (label, page_no, type(exc).__name__))
                    break
                if "/ap/signin" in (page.url or ""):
                    log("SECTION %s: bounced to sign-in, cookies need renewing" % label)
                    break
                try:
                    page.wait_for_selector(
                        'div[data-component-type="s-search-result"], div[data-asin]',
                        timeout=12000,
                    )
                except Exception:
                    pass
                # Browse grids fill in as they scroll, so nudge the page once
                # before giving up on it.
                try:
                    page.evaluate("() => window.scrollTo(0, document.body.scrollHeight * 0.6)")
                    page.wait_for_timeout(1200)
                    page.evaluate("() => window.scrollTo(0, 0)")
                    page.wait_for_timeout(400)
                except Exception:
                    pass
                cards = read_cards(page)
                if not cards:
                    if page_no == 1:
                        facts = page_facts(page)
                        log("SECTION %s: no cards | title=%r | url=%s | asin_divs=%s | result_cards=%s | text=%r"
                            % (label, facts.get("title", ""), facts.get("url", ""),
                               facts.get("asins"), facts.get("results"), facts.get("body", "")))
                    break
                for card in cards:
                    asin = (card.get("asin") or "").strip()
                    if not asin or card.get("sponsored") or asin in seen_this_round:
                        continue
                    price = to_price(card.get("price"))
                    old = to_price(card.get("list"))
                    if price is None:
                        continue
                    seen_this_round.add(asin)
                    section_checked += 1
                    checked += 1
                    if old and old > price > 0:
                        discount = int(round((old - price) / old * 100))
                    else:
                        badge = to_price(card.get("badge"))
                        discount = int(badge) if badge else 0
                    if discount < threshold:
                        continue
                    prev = state.get(asin)
                    if isinstance(prev, dict):
                        prev_price = prev.get("p")
                        repeat_ok = (
                            discount >= REPEAT_HIGH_DISCOUNT_MIN
                            and isinstance(prev_price, (int, float))
                            and price < prev_price * 0.99
                        )
                        if not repeat_ok:
                            continue
                    link = product_link(asin)
                    caption = (
                        "🛒 خصم %d%% في أمازون\n"
                        "📦 %s\n"
                        "💰 %s جنيه بدل %s\n"
                        "🏷 القسم: %s\n"
                        "🔗 %s"
                    ) % (
                        discount,
                        (card.get("title") or asin)[:180],
                        fmt_price(price),
                        fmt_price(old) if old else "—",
                        label,
                        link,
                    )
                    if send_offer(caption, card.get("img") or "", link, asin):
                        state[asin] = {"p": price, "d": discount, "t": int(time.time())}
                        offers_sent += 1
                        section_sent += 1
                        top_discount = max(top_discount, discount)
                        if not sample_link:
                            sample_link = link
                            log("SENT LINK: %s" % link)
                        if discount >= 80:
                            forward_to_main_channel(caption, card.get("img") or "")
                    time.sleep(0.4)
            section_report.append((label, threshold, section_checked, section_sent))
            log("SECTION %s (>=%d%%): %d checked, %d sent" % (label, threshold, section_checked, section_sent))
        browser.close()

    save_state(state)

    for label, threshold, seen, sent in section_report:
        log("SUMMARY ROW | %s | %d%% | %d | %d" % (label, threshold, seen, sent))
    summary = (
        "🏁 انتهت جولة أمازون إلكترونيات:\n"
        "• الأقسام: %d\n"
        "• المنتجات المفحوصة: %d\n"
        "• العروض المُرسلة: %d\n"
        "• أعلى خصم: %d%%\n"
        "• المدة: %d دقيقة"
    ) % (
        len(section_report),
        checked,
        offers_sent,
        top_discount,
        int((time.time() - started) / 60),
    )
    if checked == 0:
        log("WARNING: nothing was read this round, no message sent")
    else:
        send_text(summary, summary_targets())
    log(summary)
    if sample_link:
        log("SAMPLE TAGGED LINK: %s" % sample_link)
    return 0


if __name__ == "__main__":
    sys.exit(run())
