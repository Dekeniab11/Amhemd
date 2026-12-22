#!/usr/bin/env python3
"""Throwaway: what does the توست search page really show, and what do we read?

Opens the exact brand-search URL the radar uses, with the same jar and the same
browser fingerprint, scrolls until the page stops growing, then reads every card
three ways: visible current price, struck-through old price, and the discount
badge drawn over the image. Prints counts and the top discounts so the bot's own
number can be compared against the page.
"""
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

URL = ("https://www.amazon.eg/tez/browse/search?qcbrand=sAuWWBROaG"
       "&searchKeyword=%D8%AA%D9%88%D8%B3%D8%AA")
UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")

READ_JS = r"""
() => {
  const cards = [...document.querySelectorAll('a[href*="/dp/"]')]
    .map(a => a.closest('div,li') || a);
  const seen = new Set();
  const out = [];
  for (const a of document.querySelectorAll('a[href*="/dp/"]')) {
    const card = a.closest('div,li') || a;
    if (!card || seen.has(card)) continue;
    seen.add(card);
    const text = (card.innerText || '').replace(/\s+/g, ' ').trim();
    const href = a.getAttribute('href') || '';
    const m = href.match(/\/(?:dp|gp\/product)\/([A-Z0-9]{10})/i);
    const asin = m ? m[1].toUpperCase() : '';
    if (!asin) continue;
    // old price: a span that carries a line-through, or a sibling of the current price
    let oldPrice = '';
    for (const el of card.querySelectorAll('span,div')) {
      const st = (el.getAttribute('style') || '').toLowerCase();
      const cls = (el.className || '').toString().toLowerCase();
      if ((st.includes('line-through') || cls.includes('text-price')) && /EGP|\d/.test(el.innerText || '')) {
        const t = (el.innerText || '').trim();
        if (t && t !== text) { oldPrice = t; break; }
      }
    }
    // badge drawn over the image: short text containing a percentage
    let badge = '';
    for (const el of card.querySelectorAll('span,div,img[alt]')) {
      const t = (el.innerText || el.getAttribute('alt') || '').trim();
      if (t && t.length <= 18 && /%/.test(t)) { badge = t; break; }
    }
    out.push({asin, text: text.slice(0, 160), oldPrice, badge});
  }
  return out;
}
"""

NUM = re.compile(r"(\d[\d,]*\.?\d*)")


def money(s):
    m = NUM.search((s or "").replace(",", ""))
    return float(m.group(1)) if m else None


def main():
    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    if not raw:
        print("PROBE: no jar")
        return 2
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
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        time.sleep(4)
        last = 0
        for i in range(12):
            n = page.evaluate("() => document.querySelectorAll('a[href*=\"/dp/\"]').length")
            if n == last:
                break
            last = n
            page.mouse.wheel(0, 2400)
            time.sleep(1.5)
        try:
            print("PROBE: url = %s" % page.url[:120])
            print("PROBE: title = %r" % (page.title() or "")[:120])
            body = page.inner_text("body") or ""
            flat = " ".join(body.split())
            print("PROBE: body_chars = %d" % len(flat))
            print("PROBE: BODY >>> %s" % flat[:1200])
            print("PROBE: egp_prices = %d | percent_signs = %d"
                  % (flat.count("EGP"), flat.count("%")))
            diag = page.evaluate(
                "() => ({a: document.querySelectorAll('a').length,"
                " dp: document.querySelectorAll(\"a[href*='/dp/']\").length,"
                " imgs: document.querySelectorAll('img').length,"
                " qa: document.querySelectorAll('[data-qa]').length,"
                " tez: document.querySelectorAll('[data-tez]').length,"
                " html: document.documentElement.innerHTML.length})"
            )
            print("PROBE: diag = %s" % json.dumps(diag))
        except Exception as e:
            print("PROBE: diag failed with %s" % type(e).__name__)
        rows = page.evaluate(READ_JS) or []
        print("PROBE: cards on page = %d" % len(rows))
        with_old = 0
        with_badge = 0
        best = 0
        top = []
        for r in rows:
            cur = money(r["text"].split("EGP")[-1]) if "EGP" in r["text"] else None
            # current price: the first EGP figure after the title block
            prices = [money(x) for x in re.findall(r"EGP\s*[\d.,]+", r["text"])]
            prices = [x for x in prices if x]
            old = money(r["oldPrice"]) if r["oldPrice"] else None
            badge = money(r["badge"]) if r["badge"] else None
            disc = None
            if len(prices) >= 2 and prices[0] and prices[1] and prices[1] > prices[0]:
                disc = round((prices[1] - prices[0]) / prices[1] * 100)
                with_old += 1
            elif badge:
                disc = int(badge)
                with_badge += 1
            if disc:
                top.append((disc, r["asin"], r["text"][:70]))
                best = max(best, disc)
        top.sort(reverse=True)
        print("PROBE: with two prices = %d | with badge = %d | best discount = %d%%"
              % (with_old, with_badge, best))
        for disc, asin, txt in top[:8]:
            print("PROBE: %3d%%  %s  %s" % (disc, asin, txt))
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
