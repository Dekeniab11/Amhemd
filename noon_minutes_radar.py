#!/usr/bin/env python3
"""Anonymous Noon Minutes scan worker and one-writer result aggregator."""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

HOME = "https://minutes.noon.com/egypt-en/"
CATEGORIES = HOME + "categories/"
GH_REPO = "Akheer55/amazon-now-radar"
GH_API = f"https://api.github.com/repos/{GH_REPO}/contents/.noon-offers"
AREA_LABELS = {"nasr_city":"Nasr City", "fifth_settlement":"Fifth Settlement", "shorouk":"Shorouk", "giza":"Giza", "october":"October"}
AREAS = {
    "nasr_city": {
        "query": "Nasr City",
        "hints": ["Al Manteqah Al Oula", "Nasr City"],
        "terms": ["nasr"],
        "expected": (30.0566104, 31.3301076),
    },
    "fifth_settlement": {
        "query": "Ahmead Orabey-Haroun Al Rasheeed-18",
        "hints": ["Ahmead Orabey", "New Cairo", "Fifth Settlement"],
        "terms": ["new cairo", "fifth", " التجمع"],
        "expected": (29.9919759, 31.4227912),
    },
    "shorouk": {
        "query": "El Shorouk",
        "hints": ["El Shorouk", "Shorouk"],
        "terms": ["shorouk"],
        "expected": (30.1612404, 31.6233759),
    },
    "giza": {
        "query": "Giza Square Station",
        "hints": ["Giza Square Station"],
        "terms": ["giza", "al giza"],
        "expected": (30.0156600, 31.2117700),
    },
    "october": {
        "query": "6th Of October City Authority",
        "hints": ["First 6th of October", "6th Of October City Authority"],
        "terms": ["october", "6th"],
        "expected": (29.9794572, 30.953033),
    },
}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def number(s):
    if not s:
        return None
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(s).replace("\u00a0", " "))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def extract_cards(page):
    return page.locator('a[href*="/now-product/"]').evaluate_all("""els => els.map(a => {
      const text = (a.innerText || '').replace(/\\s+/g, ' ').trim();
      const heading = [...a.querySelectorAll('h2,h3,h4,[role=heading]')]
        .map(x => (x.innerText || '').trim()).filter(Boolean).join(' ');
      const img = a.querySelector('img');
      const strong = a.querySelector('strong');
      const struck = a.querySelector('del,s,[class*=strike],[class*=original]');
      const nums = [...text.matchAll(/(?:EGP|E£)\\s*([\\d,]+(?:\\.\\d+)?)/gi)].map(x => x[1]);
      const afterEgp = text.match(/(?:EGP|E£)\\s*([\\s\\S]*)/i);
      const trailingNums = afterEgp ? [...afterEgp[1].matchAll(/[\\d,]+(?:\\.\\d+)?/g)].map(x => x[0]) : [];
      const price = (strong && strong.innerText) || trailingNums[0] || nums[0] || '';
      const oldPrice = (struck && struck.innerText) || trailingNums[1] || nums[1] || '';
      const off = text.match(/(\\d+(?:\\.\\d+)?)\\s*%\\s*OFF/i);
      const title = heading || text.split(/\\bADD\\b/i)[0].replace(/^\\d+\\s*%\\s*OFF\\s*/i,'').trim();
      return {title, text, href:a.href, image:(img && (img.currentSrc || img.getAttribute('data-src') || img.getAttribute('src'))) || '', price, oldPrice, discount:off ? off[1] : ''};
    })""")


def is_offer(p):
    price = number(p.get("price"))
    discount = number(p.get("discount"))
    old = number(p.get("oldPrice"))
    if discount is None and price is not None and old and old > 0:
        discount = (old - price) * 100 / old
    return (price is not None and price < 5) or (discount is not None and discount > 60)


def dedupe_key(p):
    name = normalize(p.get("title"))
    price = number(p.get("price"))
    basis = f"{name}|{price if price is not None else ''}"
    return hashlib.sha256(basis.encode()).hexdigest()


def set_cookie_consent(page):
    accept = page.get_by_role("button", name=re.compile(r"^ACCEPT ALL$", re.I))
    if accept.count() and accept.first.is_visible():
        accept.first.click()
    got_it = page.get_by_role("button", name=re.compile(r"^Got it$", re.I))
    if got_it.count() and got_it.first.is_visible():
        got_it.first.click()


def choose_location(page, area):
    cfg = AREAS[area]
    print("NOON_PAGE_URL", page.url, "NOON_PAGE_TITLE", page.title(), "NOON_PAGE_BODY", (page.inner_text("body") or "")[:200].replace("\n", " "), flush=True)
    # Open Noon’s normal delivery-location picker, never sign in or use GPS.
    header = page.get_by_role("button", name=re.compile(r"Cairo|Nasr|New Cairo|Shorouk|Giza|October", re.I))
    if not header.count():
        raise RuntimeError("location picker button missing")
    header.first.click()
    search = page.get_by_role("textbox", name=re.compile(r"Search for your building, area", re.I))
    search.wait_for(state="visible", timeout=15000)
    search.fill(cfg["query"])
    page.wait_for_timeout(1800)
    results = page.get_by_role("listitem").get_by_role("button")
    try:
        results.first.wait_for(state="visible", timeout=15000)
    except Exception:
        raise RuntimeError("location search returned no results")
    n = results.count()
    if not n:
        raise RuntimeError("location search returned no results")
    candidates = []
    hints = [normalize(x) for x in cfg["hints"]]
    for i in range(n):
        b = results.nth(i)
        if not b.is_visible():
            continue
        txt = b.inner_text().strip()
        nt = normalize(txt)
        score = max((len(h) for h in hints if h and h in nt), default=0)
        candidates.append((score, i, txt))
    candidates.sort(reverse=True)
    last = "no candidate tested"
    for _, i, label in candidates:
        b = results.nth(i)
        try:
            with page.expect_response(lambda r: "serviceable-geo-info/by-location" in r.url, timeout=15000) as pending:
                b.click()
            response = pending.value
            data = response.json()
        except Exception as e:
            last = f"location lookup failed ({type(e).__name__})"
            continue
        loc = data.get("location") or {}
        lat, lng = loc.get("lat"), loc.get("lng")
        expected = cfg["expected"]
        close = lat is not None and lng is not None and abs(float(lat)-expected[0]) < 0.005 and abs(float(lng)-expected[1]) < 0.006
        area_text = normalize(" ".join(str(data.get(k, "")) for k in ("area", "placeName", "suggestedLabel")) + " " + label)
        area_ok = any(normalize(t) in area_text for t in cfg["terms"])
        if not data.get("isServiceable") or not close or not area_ok:
            last = f"candidate rejected (serviceable={bool(data.get('isServiceable'))}, point_matches={close}, area_matches={area_ok})"
            continue
        confirm = page.get_by_role("button", name=re.compile(r"^CONFIRM LOCATION$", re.I))
        confirm.wait_for(state="visible", timeout=5000)
        confirm.click()
        page.wait_for_timeout(1200)
        return {"label": data.get("placeName") or label, "area": data.get("area"), "lat": lat, "lng": lng}
    raise RuntimeError(last)


def scan_area(area, output):
    from playwright.sync_api import sync_playwright
    from urllib.parse import urlsplit, urlunsplit, parse_qs, urlencode
    started = time.time()
    result = {"area_key": area, "started_at": utc_now(), "categories": 0, "products_checked": 0,
              "offers_found": 0, "offers_sent": [], "duplicates_skipped": 0, "send_failures": [],
              "errors": [], "complete": False, "location": None}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1365, "height": 900}, locale="en-US")
        page = context.new_page()
        page.set_default_timeout(15000)
        try:
            page.goto(HOME, wait_until="domcontentloaded", timeout=40000)
            set_cookie_consent(page)
            result["location"] = choose_location(page, area)
            page.goto(CATEGORIES, wait_until="domcontentloaded", timeout=40000)
            page.wait_for_selector('a[href*="/category/"]', timeout=20000)
            links = page.locator('a[href*="/category/"]').evaluate_all("els => els.map(a => a.href)")
            categories = {}
            for u in links:
                purl = urlsplit(u)
                if purl.hostname != "minutes.noon.com" or not purl.path.startswith("/egypt-en/category/"):
                    continue
                q = parse_qs(purl.query)
                cap = max([int(x) for x in q.get("manual_boost_cap", []) if x.isdigit()] or [0])
                old = categories.get(purl.path)
                if old is None or cap > old[0]:
                    query = urlencode({"manual_boost_cap": cap}) if cap else ""
                    categories[purl.path] = (cap, urlunsplit((purl.scheme, purl.netloc, purl.path, query, "")))
            urls = [v[1] for _, v in sorted(categories.items())]
            result["categories"] = len(urls)
            for idx, url in enumerate(urls, 1):
                try:
                    resp = page.goto(url, wait_until="domcontentloaded", timeout=35000)
                    status = resp.status if resp else 0
                    if status != 200:
                        result["errors"].append({"category": idx, "status": status})
                        continue
                    page.wait_for_selector('a[href*="/now-product/"]', timeout=18000)
                    products = extract_cards(page)
                    if not products:
                        result["errors"].append({"category": idx, "status": "empty"})
                        continue
                    result["products_checked"] += len(products)
                    cat_name = page.locator("h1").first.inner_text(timeout=3000) if page.locator("h1").count() else f"Category {idx}"
                    for prod in products:
                        if not prod.get("title") or not prod.get("href") or not prod.get("image") or not is_offer(prod):
                            continue
                        result["offers_found"] += 1
                        prod.update({"category": cat_name, "area": area})
                        prod["dedupe_key"] = dedupe_key(prod)
                        try:
                            outcome, message_id = send_offer(prod, area)
                        except Exception as e:
                            outcome, message_id = f"send_{type(e).__name__}", None
                        if outcome in ("sent", "sent_state_update_failed"):
                            result["offers_sent"].append({"title": prod.get("title", "")[:160], "price": number(prod.get("price")), "discount": number(prod.get("discount")), "category": cat_name, "url": prod.get("href"), "message_id": message_id})
                            time.sleep(3.5)
                        elif outcome == "duplicate":
                            result["duplicates_skipped"] += 1
                        else:
                            result["send_failures"].append({"category": idx, "status": outcome})
                except Exception as e:
                    result["errors"].append({"category": idx, "status": type(e).__name__})
            result["complete"] = (result["categories"] == 57 and not result["errors"] and not result["send_failures"] and result["location"] is not None)
        except Exception as e:
            result["errors"].append({"area_error": type(e).__name__})
        finally:
            result["finished_at"] = utc_now()
            result["elapsed_seconds"] = round(time.time() - started, 2)
            context.close()
            browser.close()
    Path(output).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return 0
def telegram(method, token, payload):
    import requests
    url = f"https://api.telegram.org/bot{token}/{method}"
    r = requests.post(url, json=payload, timeout=30)
    try:
        data = r.json()
    except Exception:
        data = {}
    return r.status_code, data


def github_json(method, url, token, payload=None):
    import requests
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"}
    return requests.request(method, url, headers=headers, json=payload, timeout=30)


def claim_offer(offer):
    """Atomically claim a product key by creating one unique GitHub Contents file."""
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        return {"ok": False, "error": "github_token_missing"}
    key = offer["dedupe_key"]
    url = f"{GH_API}/{key}.json"
    record = {"status": "pending", "claimed_at": time.time(), "title": str(offer.get("title", ""))[:180], "price": number(offer.get("price"))}
    for attempt in range(3):
        content = __import__("base64").b64encode(json.dumps(record, ensure_ascii=False).encode()).decode()
        payload = {"message": f"Noon offer claim {key[:12]}", "content": content, "branch": "main"}
        r = github_json("PUT", url, token, payload)
        if r.status_code == 201:
            return {"ok": True, "url": url, "sha": r.json().get("content", {}).get("sha"), "record": record}
        if r.status_code not in (409, 422):
            return {"ok": False, "error": f"claim_http_{r.status_code}"}
        existing = github_json("GET", url, token)
        if existing.status_code == 404:
            continue
        if existing.status_code != 200:
            return {"ok": False, "error": f"claim_read_http_{existing.status_code}"}
        try:
            obj = existing.json()
            old = json.loads(__import__("base64").b64decode(obj.get("content", "")).decode())
        except Exception:
            return {"ok": False, "error": "claim_state_unreadable"}
        if old.get("status") == "sent":
            return {"ok": False, "duplicate": True}
        age = time.time() - float(old.get("claimed_at", 0) or 0)
        if old.get("status") == "pending" and age < 1800:
            return {"ok": False, "duplicate": True}
        payload["sha"] = obj.get("sha")
        r = github_json("PUT", url, token, payload)
        if r.status_code == 200:
            return {"ok": True, "url": url, "sha": r.json().get("content", {}).get("sha"), "record": record}
    return {"ok": False, "error": "claim_race"}


def finish_claim(claim, status, message_id=None):
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token or not claim.get("url") or not claim.get("sha"):
        return False
    rec = dict(claim.get("record", {}))
    rec["status"] = status
    rec["finished_at"] = time.time()
    if message_id is not None:
        rec["telegram_message_id"] = message_id
    content = __import__("base64").b64encode(json.dumps(rec, ensure_ascii=False).encode()).decode()
    r = github_json("PUT", claim["url"], token, {"message": f"Noon offer {status}", "content": content, "sha": claim["sha"], "branch": "main"})
    if r.status_code == 200:
        claim["sha"] = r.json().get("content", {}).get("sha")
        claim["record"] = rec
        return True
    return False


def release_claim(claim):
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token or not claim.get("url") or not claim.get("sha"):
        return False
    r = github_json("DELETE", claim["url"], token, {"message": "Release failed Noon offer claim", "sha": claim["sha"], "branch": "main"})
    return r.status_code == 200


def send_offer(offer, area):
    token = os.environ.get("NOON_TELEGRAM_TOKEN", "").strip()
    channel = os.environ.get("NOON_CHAT_ID", "").strip()
    if not token or not channel:
        return "send_secrets_missing", None
    claim = claim_offer(offer)
    if claim.get("duplicate"):
        return "duplicate", None
    if not claim.get("ok"):
        return claim.get("error", "claim_failed"), None
    from urllib.parse import urlsplit
    link = str(offer.get("href", ""))
    image = str(offer.get("image", ""))
    if urlsplit(link).hostname != "minutes.noon.com" or not urlsplit(link).path.startswith("/egypt-en/now-product/"):
        release_claim(claim)
        return "invalid_product_link", None
    img_host = urlsplit(image).hostname or ""
    if not img_host.endswith(".nooncdn.com"):
        release_claim(claim)
        return "invalid_image_host", None
    price = number(offer.get("price"))
    discount = number(offer.get("discount"))
    old = number(offer.get("oldPrice"))
    if discount is None and price is not None and old and old > 0:
        discount = (old-price)*100/old
    title = html.escape(str(offer.get("title", ""))[:320])
    category = html.escape(str(offer.get("category", ""))[:80])
    caption = f"<b>{title}</b>\n"
    if price is not None:
        caption += f"السعر: {price:g} جنيه"
    if discount is not None:
        caption += f"\nالخصم: {discount:.0f}%"
    caption += f"\n{category}\n<a href=\"{html.escape(link, quote=True)}\">رابط المنتج</a>"
    try:
        status, data = telegram("sendPhoto", token, {"chat_id": channel, "photo": image, "caption": caption, "parse_mode": "HTML"})
    except Exception as e:
        release_claim(claim)
        return f"telegram_{type(e).__name__}", None
    if status != 200 or not data.get("ok"):
        release_claim(claim)
        return f"telegram_http_{status}", None
    message_id = (data.get("result") or {}).get("message_id")
    if not finish_claim(claim, "sent", message_id):
        # The successful Telegram send is preserved in this run report; the pending claim
        # prevents another area from racing it, and expires for repair on a later sweep.
        return "sent_state_update_failed", message_id
    return "sent", message_id


def aggregate(directory):
    files = list(Path(directory).rglob("*.json"))
    scans = []
    for f in files:
        try:
            scans.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    by_area = {x.get("area_key"): x for x in scans}
    now = time.time()
    starts = []
    for x in scans:
        try:
            starts.append(datetime.fromisoformat(x["started_at"].replace("Z", "+00:00")).timestamp())
        except Exception:
            pass
    elapsed = round(now - min(starts), 2) if starts else 0
    total_categories = sum(int(x.get("categories", 0)) for x in scans)
    total_products = sum(int(x.get("products_checked", 0)) for x in scans)
    total_sent = sum(len(x.get("offers_sent", [])) for x in scans)
    failures = []
    lines = []
    for area, label in AREA_LABELS.items():
        x = by_area.get(area)
        if not x:
            lines.append(f"{label}: لم تكتمل، لا توجد نتيجة.")
            failures.append(area)
            continue
        area_sent = len(x.get("offers_sent", []))
        line = f"{label}: {x.get('categories', 0)}/57 فئة، {x.get('products_checked', 0)} منتج، {area_sent} عرض."
        if not x.get("complete"):
            errcount = len(x.get("errors", []))
            line += f" لم تكتمل ({errcount} أخطاء)."
            failures.append(area)
        if x.get("send_failures"):
            line += f" تعذر إرسال {len(x['send_failures'])}."
            failures.append(area)
        lines.append(line)
    token = os.environ.get("NOON_TELEGRAM_TOKEN", "").strip()
    owner = os.environ.get("NOON_OWNER_CHAT_ID", "").strip()
    summary = (f"ملخص جولة نون مينتس\n{total_categories}/285 صفحة فئات عبر المناطق، "
               f"{total_products} منتج، {total_sent} عرض جديد، {elapsed/60:.1f} دقيقة.\n" + "\n".join(lines))
    summary_status = None
    if token and owner:
        summary_status, data = telegram("sendMessage", token, {"chat_id": owner, "text": summary})
        if summary_status != 200 or not data.get("ok"):
            print(json.dumps({"summary_send_status": summary_status, "summary_send_ok": bool(data.get("ok"))}))
    else:
        print("summary not sent: required secrets missing")
    report = {"areas": {a: {"complete": bool(by_area.get(a, {}).get("complete")),
                            "categories": by_area.get(a, {}).get("categories", 0),
                            "products": by_area.get(a, {}).get("products_checked", 0),
                            "offers_found": by_area.get(a, {}).get("offers_found", 0),
                            "offers_sent": by_area.get(a, {}).get("offers_sent", []),
                            "duplicates_skipped": by_area.get(a, {}).get("duplicates_skipped", 0),
                            "send_failures": by_area.get(a, {}).get("send_failures", []),
                            "elapsed_seconds": by_area.get(a, {}).get("elapsed_seconds"),
                            "location": by_area.get(a, {}).get("location"),
                            "errors": by_area.get(a, {}).get("errors", [])} for a in AREAS},
              "total_categories": total_categories, "total_products": total_products,
              "offers_sent": total_sent, "duration_seconds": elapsed,
              "failed_areas": failures, "summary_send_status": summary_status}
    print(json.dumps(report, ensure_ascii=False))
    return 1 if failures or total_categories != 285 or summary_status != 200 else 0
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("scan", "aggregate"))
    ap.add_argument("--area", choices=tuple(AREAS))
    ap.add_argument("--output", default="scan.json")
    ap.add_argument("--directory", default="artifacts")
    args = ap.parse_args()
    if args.mode == "scan":
        if not args.area:
            ap.error("scan mode requires --area")
        return scan_area(args.area, args.output)
    return aggregate(args.directory)

if __name__ == "__main__":
    sys.exit(main())
