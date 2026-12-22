#!/usr/bin/env python3
"""Throwaway: is the current AMAZON_COOKIES jar still a live signed-in session?"""
import json, os, sys, time
from playwright.sync_api import sync_playwright
from amazon_now_bot import EXTRACT_JS, SCROLL_JS, parse_playwright_cookies

URL = ("https://www.amazon.eg/tez/browse/search?qcbrand=sAuWWBROaG"
       "&searchKeyword=%D8%AA%D9%88%D8%B3%D8%AA")
HOME = "https://www.amazon.eg/"
UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")


def pct(c, o):
    try:
        c, o = float(c), float(o)
        if o > c > 0:
            return round((o - c) / o * 100)
    except Exception:
        pass
    return 0


def main():
    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    cookies = parse_playwright_cookies(raw)
    print("PROBE: jar cookies after parse = %d" % len(cookies))
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = b.new_context(user_agent=UA, locale="ar-EG", viewport={"width": 412, "height": 915},
                            extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
        ctx.add_cookies(cookies)
        page = ctx.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        for label, url in (("HOME", HOME), ("SEARCH", URL)):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                time.sleep(3)
                flat = " ".join((page.inner_text("body") or "").split())
                print("PROBE: %s url=%s title=%r" % (label, page.url[:90], (page.title() or "")[:60]))
                print("PROBE: %s signed_in=%s sign_in_prompt=%s login_wall=%s" %
                      (label,
                       ("تسجيل الخروج" in flat or "Sign Out" in flat),
                       ("تسجيل الدخول" in flat or "Sign in" in flat),
                       ("/ap/signin" in page.url)))
                if label == "SEARCH":
                    items = {}
                    for _ in range(8):
                        for it in (page.evaluate(EXTRACT_JS) or []):
                            items[it["prodId"]] = it
                        page.evaluate(SCROLL_JS); page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                        time.sleep(1.3)
                    disc = 0; best = 0
                    for it in items.values():
                        cur = it.get("currPrices") or []; old = it.get("oldPrices") or []
                        d = pct(cur[0], old[0]) if (cur and old) else 0
                        if d:
                            disc += 1; best = max(best, d)
                    print("PROBE: SEARCH cards=%d discounted=%d best=%d%%" % (len(items), disc, best))
            except Exception as e:
                print("PROBE: %s failed %s" % (label, type(e).__name__))
        b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
