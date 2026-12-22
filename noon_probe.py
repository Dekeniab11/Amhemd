#!/usr/bin/env python3
"""Throwaway: does a GitHub runner's IP get the real noon Minutes page?

Full Chromium, no request blocking, realistic viewport, wait for the page, then
say whether the HTML holds products or a challenge page. Prints only public page
facts: url, title, counts.
"""
import sys
import time

from playwright.sync_api import sync_playwright

PAGES = [
    "https://minutes.noon.com/egypt-en/",
    "https://minutes.noon.com/egypt-en/categories/",
]

CHALLENGE_TITLES = ("just a moment", "attention required", "access denied", "are you a robot")


def probe(page, url):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        print("PROBE %s -> goto failed with %s" % (url, type(e).__name__))
        return
    time.sleep(25)
    try:
        title = page.title()
    except Exception:
        title = ""
    try:
        body = page.inner_text("body") or ""
    except Exception:
        body = ""
    counts = page.evaluate(
        "() => ({links: document.querySelectorAll(\"a[href*='/dp/']\").length,"
        " imgs: document.querySelectorAll('img').length,"
        " cards: document.querySelectorAll('[data-qa], [data-testid]').length,"
        " html: document.documentElement.innerHTML.length})"
    )
    if any(t in (title or "").lower() for t in CHALLENGE_TITLES):
        # Cloudflare's JS challenge can take a while on a slow runner: give it
        # one more chance with a real wait before calling it a block.
        time.sleep(20)
        try:
            title = page.title()
            body = page.inner_text("body") or ""
            counts = page.evaluate(
                "() => ({links: document.querySelectorAll(\"a[href*='/dp/']\").length,"
                " imgs: document.querySelectorAll('img').length,"
                " cards: document.querySelectorAll('[data-qa], [data-testid]').length,"
                " html: document.documentElement.innerHTML.length})"
            )
        except Exception:
            pass
        print("  after a second wait: title = %r" % (title or "")[:120])
    low = (title or "").lower()
    verdict = "CHALLENGE" if any(t in low for t in CHALLENGE_TITLES) else ("OK" if counts["html"] > 20000 else "EMPTY")
    print("PROBE %s" % url)
    print("  title = %r" % (title or "")[:120])
    print("  verdict = %s" % verdict)
    print("  body_chars = %d | links_dp = %d | imgs = %d | cards = %d | html = %d"
          % (len(body), counts["links"], counts["imgs"], counts["cards"], counts["html"]))
    snippet = " ".join(body.split())[:160]
    print("  body_start = %r" % snippet)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  locale="en-US",
                                  extra_http_headers={"Accept-Language": "en-US,en;q=0.9"})
        page = ctx.new_page()
        for url in PAGES:
            probe(page, url)
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
