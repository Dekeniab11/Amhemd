#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Set the amazon.eg delivery address before a radar round reads anything.

The jar only carries a session; the delivery address is one stored value inside
that session, and whichever run last set it leaves it behind for the next one.
So every round sets the address itself first, then reads the header back with
the same selector the bot's own check_area() uses. The workflow guard still
decides whether the round may run.

Prints only masked, digit-free text: the repository is public.
"""
import argparse
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")

AREAS = {
    "alexandria": {
        "query": "Alexandria",
        "hints": ["alexandria", "الإسكندرية", "الاسكندرية", "اسكندرية", "إسكندرية", "alex"],
    },
    "giza": {
        "query": "Giza",
        "hints": ["giza", "الجيزة", "الجيزه", "الدقي", "المهندسين", "فيصل", "الهرم"],
    },
}

HEADER_JS = (
    "() => { const s = ['#glow-ingress-block','#nav-global-location-slot',"
    "'#nav-global-location-popover-link','[id*=glow-ingress]','[data-csa-c-content-id*=location]']; "
    "for (const q of s) { const e = document.querySelector(q); "
    "if (e && e.innerText && e.innerText.trim()) return e.innerText.trim(); } return ''; }"
)

TRIGGER_SELECTORS = [
    "#nav-global-location-popover-link",
    "#glow-ingress-line2",
    "#glow-ingress-block",
    "[data-csa-c-content-id*='location']",
]

SEARCH_SELECTORS = [
    "#GLUXCityQueryInput",
    "#GLUXZipUpdateInput",
    "input[type='search']",
    "input[name='city']",
    "input[placeholder*='ابحث']",
    "input[placeholder*='Search']",
    "input[type='text']",
]

DONE_SELECTORS = [
    "#GLUXPostalUpdateButton",
    "input[name='glowDoneButton']",
    "button[name='glowDoneButton']",
    "button:has-text('Done')",
    "button:has-text('تم')",
    "button:has-text('تسليم')",
    "input[type='submit']",
    "[data-csa-c-content-id*='glow'] button",
    "button:has-text('احفظ')",
    "button:has-text('تحديث')",
]


def mask(text):
    text = re.sub(r"(?i)mohamed|muhammed|mohammed|kamal|محمد|كمال", "<name>", text or "")
    return re.sub(r"\d", "#", text).replace("\n", " | ")[:90]


def header_text(page):
    try:
        return (page.evaluate(HEADER_JS) or "").strip()
    except Exception:
        return ""


def click_first(page, selectors):
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible():
                loc.click(timeout=5000)
                return sel
        except Exception:
            continue
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--area", required=True, choices=sorted(AREAS))
    ap.add_argument("--language", default="ar_AE")
    args = ap.parse_args()

    cfg = AREAS[args.area]
    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    if not raw:
        print("AREA SET: no AMAZON_COOKIES, nothing to do")
        return 2
    try:
        cookies = json.loads(raw)
    except Exception:
        print("AREA SET: AMAZON_COOKIES is not a cookie jar, nothing to do")
        return 2

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        context = browser.new_context(
            user_agent=UA,
            locale="ar-EG",
            viewport={"width": 412, "height": 915},
            extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"},
        )
        context.add_cookies(cookies)
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        try:
            page.goto("https://www.amazon.eg/?language=%s" % args.language,
                      wait_until="domcontentloaded", timeout=45000)
            time.sleep(2.5)
            before = header_text(page)
            print("AREA SET: header before = %r" % mask(before))

            # A consent banner sits over the header on a fresh session and eats
            # the click, so clear it first.
            for label in ("ACCEPT ALL", "Accept All", "قبول الكل", "Got it", "حسناً"):
                try:
                    b = page.get_by_role("button", name=re.compile(label, re.I)).first
                    if b.count() and b.is_visible():
                        b.click(timeout=4000)
                        print("AREA SET: consent = %s" % label)
                        time.sleep(1.5)
                        break
                except Exception:
                    continue

            opened = ""
            try:
                opened = page.evaluate(
                    "() => { const qs = ['#nav-global-location-popover-link',"
                    "'#glow-ingress-block','#glow-ingress-line2','[id*=glow-ingress]',"
                    "'[data-csa-c-content-id*=location]'];"
                    " for (const q of qs) { const e = document.querySelector(q);"
                    " if (e) { e.click(); return q; } } return ''; }"
                ) or ""
            except Exception:
                opened = ""
            if not opened:
                opened = click_first(page, TRIGGER_SELECTORS)
            print("AREA SET: picker trigger = %s" % (opened or "not found"))
            def wait_for_field(seconds):
                for sel in ("#GLUXCityQueryInput", "#GLUXZipUpdateInput",
                            "input[type='search']", "[role='dialog'] input[type='text']",
                            "input[placeholder]"):
                    try:
                        page.wait_for_selector(sel, state="visible", timeout=seconds * 1000)
                        print("AREA SET: dialog field = %s" % sel)
                        return sel
                    except Exception:
                        continue
                return ""

            if opened and not wait_for_field(6):
                # The block click often lands on the container, not the control.
                for inner in ("#glow-ingress-line2", "#glow-ingress-line1"):
                    try:
                        page.evaluate(
                            "s => { const e = document.querySelector(s); if (e) e.click(); }", inner)
                        print("AREA SET: retry trigger = %s" % inner)
                        time.sleep(1.5)
                        if wait_for_field(6):
                            break
                    except Exception:
                        continue
            if not opened:
                print("AREA SET: could not open the address picker")
                try:
                    dump = page.evaluate(
                        "() => { const out = [];"
                        " const els = document.querySelectorAll('a,button,div[role=button],input');"
                        " for (const e of els) {"
                        "   const id = e.id || ''; const al = e.getAttribute('aria-label') || '';"
                        "   const cs = e.getAttribute('data-csa-c-content-id') || '';"
                        "   const tx = (e.innerText || '').trim().slice(0, 40);"
                        "   if (!(id || al || cs || tx)) continue;"
                        "   if (!/loc|glow|deliver|address|عنوان|توصيل|تسليم/i.test(id + al + cs + tx)) continue;"
                        "   out.push([e.tagName, id, al, cs, tx]);"
                        "   if (out.length >= 12) break; }"
                        " return out; }"
                    ) or []
                    for row in dump:
                        print("AREA SET: candidate = %s" % mask(" | ".join([str(x) for x in row])))
                except Exception as e:
                    print("AREA SET: dump failed with %s" % type(e).__name__)
                return 3
            time.sleep(2.5)

            typed = ""
            for sel in SEARCH_SELECTORS:
                try:
                    loc = page.locator(sel).first
                    if loc.count() and loc.is_visible():
                        loc.click(timeout=5000)
                        loc.fill("")
                        loc.type(cfg["query"], delay=90)
                        typed = sel
                        break
                except Exception:
                    continue
            print("AREA SET: search box = %s" % (typed or "not found"))
            if not typed:
                try:
                    print("AREA SET: frames = %d" % len(page.frames))
                    boxes = page.evaluate(
                        "() => [...document.querySelectorAll('input,textarea')]"
                        ".slice(0, 12)"
                        ".map(e => [e.tagName, e.id || '', e.type || '',"
                        " (e.getAttribute('aria-label') || '').slice(0, 24),"
                        " (e.placeholder || '').slice(0, 24), e.name || '',"
                        " (e.offsetParent !== null) ? 'vis' : 'hid'])"
                    ) or []
                    for row in boxes:
                        print("AREA SET: input = %s" % mask(" | ".join([str(x) for x in row])))
                    dlg = page.evaluate(
                        "() => [...document.querySelectorAll('[role=dialog],.a-popover,.a-modal')]"
                        ".map(e => (e.id || e.className || '').slice(0, 40)).slice(0, 6)"
                    ) or []
                    for d in dlg:
                        print("AREA SET: panel = %s" % mask(str(d)))
                except Exception as e:
                    print("AREA SET: input dump failed with %s" % type(e).__name__)
            if not typed:
                print("AREA SET: no address search box appeared")
                return 3
            time.sleep(3.0)

            picked = ""
            for hint in cfg["hints"]:
                try:
                    cand = page.locator(
                        "li:has-text('%s'), [role='option']:has-text('%s'), a:has-text('%s'),"
                        " div[role='button']:has-text('%s'), button:has-text('%s')"
                        % (hint, hint, hint, hint, hint)
                    ).first
                    if cand.count() and cand.is_visible():
                        picked = hint
                        cand.click(timeout=6000)
                        break
                except Exception:
                    continue
            print("AREA SET: suggestion = %s" % (picked or "not found"))
            if not picked:
                print("AREA SET: no suggestion matched %s" % args.area)
                return 3
            time.sleep(2.5)

            done = click_first(page, DONE_SELECTORS)
            print("AREA SET: confirm = %s" % (done or "not found"))
            time.sleep(2.5)

            page.goto("https://www.amazon.eg/?language=%s" % args.language,
                      wait_until="domcontentloaded", timeout=45000)
            time.sleep(2.0)
            after = header_text(page)
            print("AREA SET: header after = %r" % mask(after))
            low = after.lower()
            ok = any(h in low for h in cfg["hints"])
            print("AREA SET: %s -> %s" % (args.area, "OK" if ok else "NOT SET"))
            return 0 if ok else 4
        except Exception as e:
            print("AREA SET: failed with %s" % type(e).__name__)
            return 5
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
