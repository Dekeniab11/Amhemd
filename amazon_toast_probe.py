#!/usr/bin/env python3
"""Throwaway: read the توست page with the bot's OWN extractor, and check whether
the jar is a signed-in session. Prints every card with its prices, then counts."""
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

from amazon_now_bot import EXTRACT_JS, SCROLL_JS

URL = ("https://www.amazon.eg/tez/browse/search?qcbrand=sAuWWBROaG"
       "&searchKeyword=%D8%AA%D9%88%D8%B3%D8%AA")
HOME = "https://www.amazon.eg/"
UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")


def pct(cur, old):
    try:
        c, o = float(cur), float(old)
        if o > c > 0:
            return round((o - c) / o * 100)
    except Exception:
        pass
    return 0


def main():
    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    if not raw:
        print("PROBE: no jar")
        return 2
    print("PROBE: LABEL = %s" % (os.environ.get("PROBE_LABEL") or "(none)"))
    cookies = json.loads(raw)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True,
                                    args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = browser.new_context(user_agent=UA, locale="ar-EG",
                                  viewport={"width": 412, "height": 915},
                                  extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
        ctx.add_cookies(cookies)
        page = ctx.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        # 1) is this jar signed in?
        try:
            page.goto(HOME, wait_until="domcontentloaded", timeout=60000)
            time.sleep(3)
            acct = page.evaluate(
                "() => { const e = document.querySelector('#nav-link-accountList');"
                " return e ? (e.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 120) : '(no account block)'; }")
            flat = " ".join((page.inner_text("body") or "").split())
            print("PROBE: HOME account block = %r" % acct)
            print("PROBE: HOME signed_in_hint = %s | sign_in_prompt = %s"
                  % (("تسجيل الخروج" in flat or "Sign Out" in flat or "خروج" in flat),
                     ("تسجيل الدخول" in flat or "Sign in" in flat)))
            print("PROBE: HOME hello_line = %r" % (flat[:160]))
        except Exception as e:
            print("PROBE: home check failed %s" % type(e).__name__)

        # 2) the توست page, read with the bot's own extractor
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        time.sleep(3)
        items = {}
        last = 0
        last_h = 0
        stagnant = 0
        for _ in range(30):
            for it in (page.evaluate(EXTRACT_JS) or []):
                items[it["prodId"]] = it
            h = page.evaluate(SCROLL_JS)
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(1.4)
            for it in (page.evaluate(EXTRACT_JS) or []):
                items[it["prodId"]] = it
            if len(items) == last and h == last_h:
                stagnant += 1
            else:
                stagnant = 0
            last, last_h = len(items), h
            if stagnant >= (2 if len(items) < 15 else 5) and items:
                break
        print("PROBE: cards read = %d" % len(items))
        disc_count = 0
        best = 0
        rows = []
        for it in items.values():
            cur = it.get("currPrices") or []
            old = it.get("oldPrices") or []
            c = cur[0] if cur else None
            o = old[0] if old else None
            d = pct(c, o) if (c and o) else 0
            if d:
                disc_count += 1
                best = max(best, d)
            rows.append((d, it.get("title", "")[:62], c, o))
        rows.sort(key=lambda r: -r[0])
        for d, t, c, o in rows:
            print("PROBE: %3d%% | cur=%-8s old=%-8s | %s" % (d, c, o, t))
        print("PROBE: SUMMARY cards=%d discounted=%d best=%d%%"
              % (len(items), disc_count, best))
        flat = " ".join((page.inner_text("body") or "").split())
        print("PROBE: page_has_signin_banner = %s" % ("Sign in to see products" in flat))
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
