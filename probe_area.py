#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Throwaway: what does the amazon.eg location panel actually look like today?

set_area.py drives two routes - the panel's UI and the panel's own endpoint - and
both stopped working. Rather than guess selectors again, this opens the panel on
a live page and prints the controls that are really there.
"""
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

from amazon_now_bot import parse_playwright_cookies

UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
HOME = "https://www.amazon.eg/?language=ar_AE"

DUMP_JS = r"""
() => {
  const out = [];
  const seen = new Set();
  const nodes = Array.from(document.querySelectorAll("input, button, a[role='button'], [role='button'], select, [role='combobox'], [role='dialog'], [id*='glow'], [id*='GLUX'], [id*='location'], [data-csa-c-content-id*='location']"));
  for (const el of nodes) {
    const r = el.getBoundingClientRect();
    const visible = r.width > 0 && r.height > 0;
    if (!visible) continue;
    const sig = el.tagName + "|" + (el.id || "") + "|" + (el.getAttribute("placeholder") || "") + "|" + (el.innerText || "").slice(0, 40);
    if (seen.has(sig)) continue;
    seen.add(sig);
    out.push({
      tag: el.tagName,
      id: el.id || "",
      cls: (typeof el.className === "string" ? el.className : "").slice(0, 60),
      role: el.getAttribute("role") || "",
      type: el.getAttribute("type") || "",
      placeholder: el.getAttribute("placeholder") || "",
      aria: el.getAttribute("aria-label") || "",
      text: (el.innerText || "").replace(/\s+/g, " ").slice(0, 60),
      href: (el.getAttribute("href") || "").slice(0, 90),
      y: Math.round(r.top), h: Math.round(r.height)
    });
  }
  return out;
}
"""


def main():
    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    cookies = parse_playwright_cookies(raw)
    print("PROBE: jar cookies = %d" % len(cookies))
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True,
                              args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = b.new_context(user_agent=UA, locale="ar-EG", viewport={"width": 412, "height": 915},
                            extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
        if cookies:
            ctx.add_cookies(cookies)
        page = ctx.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        page.goto(HOME, wait_until="domcontentloaded", timeout=60000)
        time.sleep(3)
        hdr = page.evaluate("() => { const e = document.querySelector('#glow-ingress-block'); return e ? e.innerText.trim() : ''; }")
        print("PROBE: header before = %r" % hdr[:80])

        clicked = None
        for sel in ("#nav-global-location-popover-link", "#glow-ingress-block",
                    "#nav-global-location-slot a", "[data-csa-c-content-id*='location']"):
            try:
                el = page.query_selector(sel)
                if el and el.is_visible():
                    el.click(timeout=5000)
                    clicked = sel
                    break
            except Exception:
                continue
        print("PROBE: clicked = %r" % clicked)
        time.sleep(3)
        print("PROBE: url after click = %s" % (page.url or "")[:120])

        try:
            controls = page.evaluate(DUMP_JS) or []
        except Exception as e:
            controls = []
            print("PROBE: dump failed %s" % type(e).__name__)
        print("PROBE: visible controls = %d" % len(controls))
        for c in controls[:35]:
            print("PROBE: %-7s id=%-28s role=%-10s ph=%-18s aria=%-16s text=%r" % (
                c["tag"], c["id"][:28], c["role"][:10], c["placeholder"][:18], c["aria"][:16], c["text"][:40]))

        # The guest sheet offers a governorate picker; open it and see what it lists.
        try:
            city = page.query_selector("#GLUXMobileCityLink")
            if city and city.is_visible():
                city.click(timeout=5000)
                time.sleep(3)
                print("PROBE: clicked GLUXMobileCityLink")
                more = page.evaluate(DUMP_JS) or []
                print("PROBE: controls after city click = %d" % len(more))
                for c in more[:40]:
                    print("PROBE2: %-7s id=%-26s role=%-9s text=%r href=%s" % (
                        c["tag"], c["id"][:26], c["role"][:9], c["text"][:40], c["href"][:60]))
        except Exception as e:
            print("PROBE: city link failed %s" % type(e).__name__)

        for sel in ("[role='dialog']", "#GLUXAddressChangeForm", "form[id*='GLUX']", "#nav-global-location-slot form"):
            try:
                el = page.query_selector(sel)
                if el:
                    html = el.evaluate("e => e.outerHTML")[:1800]
                    print("PROBE: form %s >>> %s" % (sel, html))
                    break
            except Exception:
                continue
        b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
