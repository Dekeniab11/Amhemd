#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-off probe 4: find the map picker, mobile layout and desktop layout.

Probe 3 found nothing because it looked inside [role=dialog] and found an empty
one. This probe dumps the whole location sheet instead: every GLUX* element,
the sheet's own text, every visible button/link in it, and the same again with a
desktop user agent, where Amazon's location panel has a search field.

Read-only: nothing is confirmed, no address is submitted. Masked text only.
"""
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

MOBILE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
DESKTOP_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

DUMP_JS = """
() => {
  const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
  const out = {header: '', glux: [], clicks: [], text: '', mapish: [], inputs: []};
  const h = document.querySelector('#glow-ingress-line2') || document.querySelector('#glow-ingress-block');
  out.header = h ? (h.innerText || '').trim().slice(0, 60) : '';
  out.glux = [...document.querySelectorAll('[id^=GLUX],[id*=glux],[id^=glow],[id*=glow]')]
    .filter(vis).slice(0, 60)
    .map(e => e.tagName + '#' + (e.id || '-') + (e.className ? '.' + String(e.className).slice(0, 30) : '')
              + ' :: ' + (e.innerText || '').trim().slice(0, 50).replace(/\\n/g, ' '));
  out.clicks = [...document.querySelectorAll('a,button,[role=button],input[type=submit],span[role=link]')]
    .filter(vis).slice(0, 300)
    .map(e => e.tagName + '#' + (e.id || '-') + ' :: ' + (e.innerText || e.value || '').trim().slice(0, 40).replace(/\\n/g, ' '))
    .filter(s => s.length > 8).slice(0, 60);
  out.mapish = [...document.querySelectorAll('*')]
    .filter(e => vis(e) && (/map/i.test(e.id || '') || /map/i.test(String(e.className || ''))))
    .slice(0, 30).map(e => e.tagName + '#' + (e.id || '-') + '.' + String(e.className || '').slice(0, 40));
  out.inputs = [...document.querySelectorAll('input,select,textarea')].filter(vis).slice(0, 30)
    .map(e => e.tagName + '#' + (e.id || '-') + '[name=' + (e.name || '-') + '][ph=' + (e.placeholder || '-').slice(0, 25) + ']');
  const sheet = document.querySelector('#GLUXMobilePrimaryCityList')
    || document.querySelector('[id*=GLUX]') || document.querySelector('[role=dialog]');
  out.text = sheet ? (sheet.innerText || '').trim().slice(0, 1200) : '';
  return out;
}
"""


def mask(text):
    text = re.sub(r"(?i)mohamed|muhammed|mohammed|kamal|محمد|كمال", " ", text or "")
    text = re.sub(r"\d{5,}", "#####", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def load_cookies():
    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    if not raw:
        print("PROBE4: no AMAZON_COOKIES")
        return []
    try:
        arr = json.loads(raw)
    except Exception as e:
        print("PROBE4: cookies not JSON:", type(e).__name__)
        return []
    out = []
    for c in arr if isinstance(arr, list) else []:
        if not isinstance(c, dict):
            continue
        name, value = str(c.get("name") or ""), str(c.get("value") or "")
        if not name or not value:
            continue
        out.append({
            "name": name, "value": value,
            "domain": str(c.get("domain") or ".amazon.eg"),
            "path": str(c.get("path") or "/"),
            "expires": c.get("expires") if isinstance(c.get("expires"), (int, float)) else -1,
            "httpOnly": bool(c.get("httpOnly")), "secure": bool(c.get("secure")),
            "sameSite": c.get("sameSite") or "Lax",
        })
    print("PROBE4: cookies loaded =", len(out))
    return out


def report(tag, page):
    try:
        d = page.evaluate(DUMP_JS)
    except Exception as e:
        print("PROBE4: %s dump failed %s" % (tag, type(e).__name__))
        return
    print("PROBE4: %s header = %r" % (tag, mask(d.get("header"))))
    print("PROBE4: %s GLUX = %s" % (tag, json.dumps([mask(x) for x in d.get("glux", [])], ensure_ascii=False)[:2200]))
    print("PROBE4: %s MAPISH = %s" % (tag, json.dumps(d.get("mapish", []), ensure_ascii=False)[:900]))
    print("PROBE4: %s INPUTS = %s" % (tag, json.dumps(d.get("inputs", []), ensure_ascii=False)[:1200]))
    print("PROBE4: %s CLICKS = %s" % (tag, json.dumps([mask(x) for x in d.get("clicks", [])], ensure_ascii=False)[:2200]))
    print("PROBE4: %s TEXT = %s" % (tag, json.dumps(mask(d.get("text", ""))[:1200], ensure_ascii=False)))


def run_layout(pw, tag, ua, viewport):
    print("PROBE4: ===== %s =====" % tag)
    browser = pw.chromium.launch(headless=True, args=[
        "--disable-blink-features=AutomationControlled", "--no-sandbox"])
    ctx = browser.new_context(user_agent=ua, locale="ar-EG", viewport=viewport,
                              extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
    cookies = load_cookies()
    if not cookies:
        browser.close()
        return
    ctx.add_cookies(cookies)
    page = ctx.new_page()
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    try:
        page.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        for label in ("ACCEPT ALL", "Accept All", "قبول الكل", "Got it", "حسناً"):
            try:
                b = page.get_by_role("button", name=re.compile(label, re.I)).first
                if b.count() and b.is_visible():
                    b.click(timeout=4000)
                    time.sleep(1.5)
                    break
            except Exception:
                continue
        report(tag + "-before", page)
        for opener in ("#nav-global-location-popover-link", "#glow-ingress-block",
                       "#nav-global-location-slot a", "#nav-global-location-slot"):
            try:
                el = page.query_selector(opener)
                if el and el.is_visible():
                    try:
                        el.click(timeout=3000)
                    except Exception:
                        el.evaluate("e => e.click()")
                    print("PROBE4: %s opened with %s" % (tag, opener))
                    break
            except Exception:
                continue
        time.sleep(3.5)
        report(tag + "-sheet", page)
    except Exception as e:
        print("PROBE4: %s failed %s" % (tag, type(e).__name__))
    finally:
        ctx.close()
        browser.close()


def main():
    with sync_playwright() as pw:
        run_layout(pw, "mobile", MOBILE_UA, {"width": 412, "height": 915})
        run_layout(pw, "desktop", DESKTOP_UA, {"width": 1366, "height": 900})
    print("PROBE4: DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
