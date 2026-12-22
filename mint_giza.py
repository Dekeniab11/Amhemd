#!/usr/bin/env python3
"""Mint a fresh amazon.eg GUEST session whose delivery address is Giza.

A guest session carries its own session-id, so no other run can move its
address. This opens a clean browser (no jar), lets Amazon issue a new guest
session, sets the delivery address to Giza through the location panel, checks
the header, and prints nothing secret: the jar itself is committed to the
private store repo, never to this public one.
"""
import json
import os
import re
import sys
import time

import requests
from playwright.sync_api import sync_playwright

DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
HINTS = ["giza", "الجيزة", "الجيزه", "الدقي", "المهندسين", "فيصل", "الهرم", "dokki", "haram"]

HEADER_JS = (
    "() => { const s = ['#glow-ingress-block','#nav-global-location-slot',"
    "'#nav-global-location-popover-link','[id*=glow-ingress]','[data-csa-c-content-id*=location]']; "
    "for (const q of s) { const e = document.querySelector(q); "
    "if (e && e.innerText && e.innerText.trim()) return e.innerText.trim(); } return ''; }"
)


def mask(t):
    t = re.sub(r"(?i)mohamed|muhammed|mohammed|kamal|محمد|كمال", "<name>", t or "")
    return re.sub(r"\d", "#", t).replace("\n", " | ")[:80]


def header(page):
    try:
        return (page.evaluate(HEADER_JS) or "").strip()
    except Exception:
        return ""


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True,
                                    args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = browser.new_context(user_agent=DESKTOP_UA, locale="ar-EG",
                                  viewport={"width": 1280, "height": 900},
                                  extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
        page = ctx.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        try:
            page.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=45000)
            time.sleep(3)
            print("MINT: header before = %r" % mask(header(page)))
            for label in ("ACCEPT ALL", "Accept All", "قبول الكل", "Got it"):
                try:
                    b = page.get_by_role("button", name=re.compile(label, re.I)).first
                    if b.count() and b.is_visible():
                        b.click(timeout=4000); time.sleep(1.5); break
                except Exception:
                    continue
            # open the location popover
            for sel in ("#nav-global-location-popover-link", "#glow-ingress-block", "[id*=glow-ingress]"):
                if page.evaluate("s => { const e = document.querySelector(s); if (e) { e.click(); return true; } return false; }", sel):
                    print("MINT: trigger = %s" % sel); break
            time.sleep(3)
            # a governorate dropdown, if the popover offers one
            picked = ""
            for sel in ("select#GLUXCityList", "select[name='city']", "select[id*='City']"):
                try:
                    loc = page.locator(sel).first
                    if loc.count():
                        opts = loc.locator("option").all_inner_texts()
                        for o in opts:
                            if any(h in o.lower() for h in HINTS):
                                loc.select_option(label=o)
                                picked = "select:" + o
                                print("MINT: city = %s" % mask(o)); break
                except Exception:
                    continue
                if picked:
                    break
            if not picked:
                # otherwise type into the search field
                for sel in ("#GLUXCityQueryInput", "#GLUXZipUpdateInput", "input[type='search']",
                            "input[placeholder]"):
                    try:
                        box = page.locator(sel).first
                        if box.count() and box.is_visible():
                            box.click(timeout=4000); box.fill(""); box.type("Giza", delay=90)
                            print("MINT: field = %s" % sel)
                            time.sleep(3)
                            for hint in HINTS:
                                cand = page.locator("li:has-text('%s'), [role='option']:has-text('%s'), a:has-text('%s')"
                                                    % (hint, hint, hint)).first
                                if cand.count() and cand.is_visible():
                                    cand.click(timeout=6000)
                                    picked = "text:" + hint
                                    print("MINT: suggestion = %s" % hint)
                                    break
                            break
                    except Exception:
                        continue
            if not picked:
                print("MINT: could not pick Giza")
                return 3
            time.sleep(2)
            for sel in ("#GLUXPostalUpdateButton", "input[name='glowDoneButton']",
                        "button[name='glowDoneButton']", "button:has-text('Done')",
                        "button:has-text('تم')", "input[type='submit']"):
                try:
                    loc = page.locator(sel).first
                    if loc.count() and loc.is_visible():
                        loc.click(timeout=6000)
                        print("MINT: confirm = %s" % sel)
                        break
                except Exception:
                    continue
            time.sleep(2)
            page.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=45000)
            after = ""
            for _ in range(12):
                time.sleep(1.5)
                after = header(page)
                if after:
                    break
            if not after:
                # The header can be empty while the page is still painting, so
                # fall back to the location cookie the site itself keeps.
                try:
                    lc = [c for c in ctx.cookies() if c.get("name") == "lc-acbeg"]
                    print("MINT: lc cookie present = %s" % ("yes" if lc else "no"))
                except Exception:
                    pass
                try:
                    body = page.evaluate("() => (document.body.innerText || '').slice(0, 160)")
                    print("MINT: page text = %r" % mask(body))
                except Exception:
                    pass
            print("MINT: header after = %r" % mask(after))
            ok_header = any(h in after.lower() for h in HINTS)
            if not ok_header:
                print("MINT: header is not Giza, not saving")
                return 4
            jar = ctx.cookies()
            names = sorted({c["name"] for c in jar})
            print("MINT: cookies = %d, names = %s" % (len(jar), ",".join(names)))
            token = (os.environ.get("SUBS_TOKEN") or "").strip()
            repo = (os.environ.get("SUBS_REPO") or "").strip()
            if not token or not repo:
                print("MINT: no store token, not saving")
                return 5
            import base64
            url = "https://api.github.com/repos/%s/contents/jars/giza.json" % repo
            hdr = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}
            body = json.dumps(jar, ensure_ascii=False)
            cur = requests.get(url, headers=hdr, timeout=30)
            payload = {"message": "mint: Giza guest jar",
                       "content": base64.b64encode(body.encode()).decode(),
                       "branch": "main"}
            if cur.status_code == 200:
                payload["sha"] = cur.json().get("sha")
            put = requests.put(url, headers=hdr, data=json.dumps(payload), timeout=30)
            print("MINT: store write = %s" % put.status_code)
            return 0 if put.status_code in (200, 201) else 6
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
