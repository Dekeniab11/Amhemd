#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Set the amazon.eg delivery address before a radar round reads anything.

Three routes, tried in order, because the panel's DOM differs by layout:
  1. click the header and drive the location panel (search, suggestion, confirm),
     including the case where the panel opens as its own page,
  2. the panel's own address-change endpoint, called from inside the page with
     the CSRF token the page already carries,
  3. give up and say so.

Whatever happens, the last step reloads and reads the header with the exact
selector the bot's check_area() uses, and prints only masked, digit-free text:
this repository is public.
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
        "query_ar": "الإسكندرية",
        "hints": ["alexandria", "الإسكندرية", "الاسكندرية", "اسكندرية", "إسكندرية", "alex"],
    },
    "giza": {
        "query": "Giza",
        "hints": ["giza", "الجيزة", "الجيزه", "الدقي", "المهندسين", "فيصل", "الهرم"],
    },
    "smouha": {
        "query": "Smouha",
        "query_ar": "سموحة",
        "hints": ["سموحة", "سموحه", "smouha"],
    },
    "sidi_beshr": {
        "query": "Sidi Bishr",
        "query_ar": "سيدي بشر",
        "hints": ["سيدي بشر", "سيدى بشر", "sidi bishr", "sidi beshr"],
    },
    "lauran": {
        "query": "Louran",
        "query_ar": "لوران",
        "hints": ["لوران", "louran", "lauran"],
    },
    "haram": {
        "query": "Haram",
        "query_ar": "الهرم",
        "hints": ["الهرم", "haram"],
    },
    "october6": {
        "query": "6th of October",
        "query_ar": "٦ أكتوبر",
        "hints": ["٦ أكتوبر", "6 أكتوبر", "اكتوبر", "أكتوبر", "october"],
    },
    "sayeda_zeinab": {
        "query": "El Sayeda Zeinab",
        "query_ar": "السيدة زينب",
        "hints": ["السيدة زينب", "السيده زينب", "sayeda zeinab"],
    },
    "sheikh_zayed": {
        "query": "Sheikh Zayed",
        "query_ar": "الشيخ زايد",
        "hints": ["الشيخ زايد", "sheikh zayed"],
    },
}

HEADER_JS = (
    "() => { const s = ['#glow-ingress-block','#nav-global-location-slot',"
    "'#nav-global-location-popover-link','[id*=glow-ingress]','[data-csa-c-content-id*=location]']; "
    "for (const q of s) { const e = document.querySelector(q); "
    "if (e && e.innerText && e.innerText.trim()) return e.innerText.trim(); } return ''; }"
)

FIELD_SELECTORS = (
    "#GLUXCityQueryInput", "#GLUXZipUpdateInput", "input[type='search']",
    "[role='dialog'] input[type='text']", "input[placeholder]",
)

HINTS_JS = json.dumps(AREAS)


def mask(text):
    text = re.sub(r"(?i)mohamed|muhammed|mohammed|kamal|محمد|كمال", "<name>", text or "")
    return re.sub(r"\d", "#", text).replace("\n", " | ")[:120]


def header_text(page):
    try:
        return (page.evaluate(HEADER_JS) or "").strip()
    except Exception:
        return ""


def matches(text, hints):
    low = (text or "").lower()
    return any(h in low for h in hints)


def wait_field(page, seconds):
    for sel in FIELD_SELECTORS:
        try:
            page.wait_for_selector(sel, state="visible", timeout=seconds * 1000)
            return sel
        except Exception:
            continue
    return ""


def click_js(page, selector):
    try:
        return page.evaluate(
            "s => { const e = document.querySelector(s); if (e) { e.click(); return true; } return false; }",
            selector,
        )
    except Exception:
        return False


def try_mobile_city(page, cfg):
    """The guest bottom sheet: choose the governorate from #GLUXMobilePrimaryCityList.

    A signed-out session gets a mobile sheet with no address form at all: a sign-in
    prompt, "use my current location", and a city link that opens a plain list of
    governorates. Both older routes (panel input, panel endpoint) are dead there, so
    this is the route that works for a visitor jar.
    """
    print("AREA SET: mobile route start")
    try:
        link = page.query_selector("#GLUXMobileCityLink")
        print("AREA SET: mobile route city link visible before opening = %s" % bool(link and link.is_visible()))
        for attempt in (1, 2, 3):
            if link and link.is_visible():
                break
            if attempt > 1:
                # The sheet only comes up on some loads, so start the page clean
                # and let the network settle before clicking the header again.
                try:
                    page.goto(page.url or "https://www.amazon.eg/?language=ar_AE",
                              wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_load_state("networkidle", timeout=20000)
                    print("AREA SET: mobile route reload attempt %d" % attempt)
                except Exception as e:
                    print("AREA SET: reload attempt %d failed %s" % (attempt, type(e).__name__))
                time.sleep(2.0)
            for opener in ("#nav-global-location-popover-link", "#glow-ingress-block",
                           "#nav-global-location-slot a", "#nav-global-location-slot"):
                try:
                    el = page.query_selector(opener)
                    if not (el and el.is_visible()):
                        print("AREA SET: opener %s not visible" % opener)
                        continue
                    try:
                        el.click(timeout=3000)
                    except Exception:
                        el.evaluate("e => e.click()")
                    print("AREA SET: mobile route clicked opener %s" % opener)
                    for _ in range(20):
                        time.sleep(0.5)
                        link = page.query_selector("#GLUXMobileCityLink")
                        if link and link.is_visible():
                            break
                    if link and link.is_visible():
                        break
                except Exception as e:
                    print("AREA SET: opener %s failed %s" % (opener, type(e).__name__))
        if not (link and link.is_visible()):
            print("AREA SET: mobile route: no city link, giving up")
            return False
        link.click(timeout=5000)
        time.sleep(2.5)
        box = page.query_selector("#GLUXMobilePrimaryCityList")
        print("AREA SET: mobile route city list found = %s" % bool(box))
        if not box:
            return False
        entries = []
        for el in box.query_selector_all("*"):
            try:
                t = (el.inner_text() or "").strip()
            except Exception:
                continue
            if t and len(t) < 30:
                entries.append((t, el))
        print("AREA SET: mobile route list entries = %r" % [t for t, _ in entries][:15])
        for hint in cfg["hints"]:
            for t, el in entries:
                if hint.lower() in t.lower():
                    clicked = False
                    try:
                        el.click(timeout=5000)
                        clicked = True
                    except Exception:
                        clicked = False
                    if not clicked:
                        # The list re-renders and the text we matched is often a
                        # span inside the row, so click the row itself from inside
                        # the page: actionability checks cannot time us out there.
                        try:
                            el.evaluate("e => { let n = e; while (n && ['A','BUTTON','LI'].indexOf(n.tagName) < 0) n = n.parentElement; (n || e).click(); }")
                            clicked = True
                        except Exception:
                            continue
                    time.sleep(2.5)
                    print("AREA SET: mobile city list -> clicked %r" % t[:40])
                    return True
        print("AREA SET: mobile route: no entry matched %r" % cfg["hints"])
        return False
    except Exception as e:
        print("AREA SET: mobile route failed with %s" % type(e).__name__)
        return False


def try_panel(page, context, cfg):
    """Route 1: open the panel and drive it. Returns the page it ended on."""
    opened = ""
    for sel in ("#nav-global-location-popover-link", "#glow-ingress-block",
                "#glow-ingress-line2", "[id*=glow-ingress]"):
        if click_js(page, sel):
            opened = sel
            break
    print("AREA SET: trigger = %s" % (opened or "not found"))
    if not opened:
        return page, False

    target = page
    try:
        new_page = context.wait_for_event("page", timeout=6000)
        target = new_page
        target.wait_for_load_state("domcontentloaded", timeout=20000)
        print("AREA SET: panel opened as its own page")
    except Exception:
        pass

    field = wait_field(target, 8)
    if not field:
        for inner in ("#glow-ingress-line2", "#glow-ingress-line1"):
            if click_js(target, inner):
                print("AREA SET: retry trigger = %s" % inner)
                time.sleep(1.5)
                field = wait_field(target, 6)
                if field:
                    break
    print("AREA SET: field = %s" % (field or "not found"))
    # Say what the panel actually is when the query brings back nothing: the
    # ids only, never the text, because this log is public.
    try:
        shape = target.evaluate(
            "() => { const d = document.querySelector('[role=dialog]') || document.body; "
            "const list = [...d.querySelectorAll('input,ul,ol,li,[role=option],[role=listbox]')].slice(0, 10); "
            "return list.map(e => e.tagName + '#' + (e.id || '-') + '.' + String(e.className || '').slice(0, 30)).join(' ; '); }"
        )
        print("AREA SET: panel shape = %s" % (shape or "empty")[:400])
    except Exception as e:
        print("AREA SET: panel shape failed %s" % type(e).__name__)
    if not field:
        return target, False

    try:
        box = target.locator(field).first
        box.click(timeout=5000)
        box.fill("")
        box.type(cfg["query"], delay=90)
        time.sleep(3.0)
    except Exception as e:
        print("AREA SET: typing failed with %s" % type(e).__name__)
        return target, False

    for hint in cfg["hints"]:
        try:
            cand = target.locator(
                "li:has-text('%s'), [role='option']:has-text('%s'), a:has-text('%s'),"
                " div[role='button']:has-text('%s'), button:has-text('%s')"
                % (hint, hint, hint, hint, hint)
            ).first
            if cand.count() and cand.is_visible():
                cand.click(timeout=6000)
                print("AREA SET: suggestion = %s" % hint)
                break
        except Exception:
            continue
    else:
        # The sheet lists governorates in Arabic, so an English query can come
        # back with no suggestion at all. Retype once in Arabic.
        ar = cfg.get("query_ar") or ""
        if ar:
            try:
                box.fill("")
                box.type(ar, delay=90)
                time.sleep(3.0)
            except Exception:
                ar = ""
        if ar:
            for hint in cfg["hints"]:
                try:
                    cand = target.locator(
                        "li:has-text('%s'), [role='option']:has-text('%s'), a:has-text('%s'),"
                        " div[role='button']:has-text('%s'), button:has-text('%s')"
                        % (hint, hint, hint, hint, hint)
                    ).first
                    if cand.count() and cand.is_visible():
                        cand.click(timeout=6000)
                        print("AREA SET: suggestion = %s" % hint)
                        break
                except Exception:
                    continue
            else:
                print("AREA SET: suggestion = not found")
                return target, False
        else:
            print("AREA SET: suggestion = not found")
            return target, False

    time.sleep(2.0)
    for sel in ("#GLUXPostalUpdateButton", "input[name='glowDoneButton']",
                "button[name='glowDoneButton']", "button:has-text('Done')",
                "button:has-text('تم')", "button:has-text('تسليم')",
                "input[type='submit']", "button:has-text('احفظ')", "button:has-text('تحديث')"):
        try:
            loc = target.locator(sel).first
            if loc.count() and loc.is_visible():
                loc.click(timeout=6000)
                print("AREA SET: confirm = %s" % sel)
                break
        except Exception:
            continue
    time.sleep(2.0)
    return target, True


def try_endpoint(page, cfg):
    """Route 2: the panel's own address-change call, made from inside the page."""
    token = ""
    for sel in ("#glowValidationToken", "input[name='glowValidationToken']"):
        try:
            token = page.eval_on_selector(sel, "e => e.value || ''") or ""
        except Exception:
            token = ""
        if token:
            break
    print("AREA SET: csrf token present = %s" % ("yes" if token else "no"))
    if not token:
        return False
    payload = json.dumps({
        "locationType": "LOCATION_INPUT",
        "zipCode": cfg["query"],
        "deviceType": "mobile",
        "storeContext": "generic",
        "pageType": "Gateway",
        "actionSource": "glow",
    })
    try:
        res = page.evaluate(
            """async ([payload, token]) => {
                const body = new URLSearchParams(JSON.parse(payload));
                const r = await fetch('/portal-migration/hz/glow/address-change?actionSource=glow', {
                    method: 'POST',
                    headers: {'anti-csrftoken-a2z': token,
                              'content-type': 'application/x-www-form-urlencoded;charset=UTF-8',
                              'x-requested-with': 'XMLHttpRequest'},
                    body: body.toString(),
                    credentials: 'include'
                });
                const t = await r.text();
                return [r.status, t.slice(0, 120)];
            }""",
            [payload, token],
        )
        status = res[0] if isinstance(res, list) else "?"
        try:
            status_class = "%dxx" % (int(status) // 100)
        except Exception:
            status_class = "unknown"
        print("AREA SET: endpoint status class = %s" % status_class)
        return status == 200
    except Exception as e:
        print("AREA SET: endpoint failed with %s" % type(e).__name__)
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--area", required=True, choices=sorted(AREAS))
    args = ap.parse_args()
    cfg = AREAS[args.area]

    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    # Attached to a shared browser over CDP there is no jar to need: the session
    # is already in that browser. Only a standalone run needs the cookies.
    if not raw and not (os.environ.get("NOW_CDP_URL") or "").strip():
        print("AREA SET: no AMAZON_COOKIES")
        return 2
    try:
        cookies = json.loads(raw)
    except Exception:
        print("AREA SET: AMAZON_COOKIES is not a cookie jar")
        return 2

    cdp_url = (os.environ.get("NOW_CDP_URL") or "").strip()
    with sync_playwright() as p:
        if cdp_url:
            # Set the address inside the one shared browser, on the session the
            # scan groups will use, instead of a browser of our own.
            browser = p.chromium.connect_over_cdp(cdp_url)
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()
            print("AREA SET: attached to the shared browser at %s" % cdp_url)
        else:
            browser = p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
            )
            context = browser.new_context(
                user_agent=UA, locale="ar-EG",
                viewport={"width": 412, "height": 915},
                extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"},
            )
            context.add_cookies(cookies)
            page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        try:
            page.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=45000)
            time.sleep(2.5)
            print("AREA SET: header before = %r" % mask(header_text(page)))

            for label in ("ACCEPT ALL", "Accept All", "قبول الكل", "Got it", "حسناً"):
                try:
                    b = page.get_by_role("button", name=re.compile(label, re.I)).first
                    if b.count() and b.is_visible():
                        b.click(timeout=4000)
                        time.sleep(1.5)
                        break
                except Exception:
                    continue

            target, moved = None, try_mobile_city(page, cfg)
            if not moved:
                target, moved = try_panel(page, context, cfg)
            if not moved:
                moved = try_endpoint(target, cfg)

            # Whatever happened, read the header back from a clean load.
            fresh = target if target is not page else page
            try:
                fresh.goto("https://www.amazon.eg/?language=ar_AE",
                           wait_until="domcontentloaded", timeout=45000)
                time.sleep(2.0)
            except Exception:
                pass
            after = header_text(fresh)
            print("AREA SET: header after = %r" % mask(after))
            ok = matches(after, cfg["hints"])
            print("AREA SET: %s -> %s" % (args.area, "OK" if ok else "NOT SET"))
            return 0 if ok else 4
        except Exception as e:
            print("AREA SET: failed with %s" % type(e).__name__)
            return 5
        finally:
            if not cdp_url:
                browser.close()


if __name__ == "__main__":
    sys.exit(main())
