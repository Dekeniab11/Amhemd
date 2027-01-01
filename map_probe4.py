#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-off probe 6: the option values behind #GLUXCityList, and district data.

Established so far: the desktop panel's #GLUXCityList has 27 governorate texts
whose option values are district names (Alexandria -> Qism El-Raml, Cairo ->
New Cairo City, Giza -> Sheikh Zayed City). This probe:
  1. prints every option as text -> value,
  2. picks Giza, reloads and reads the header back (does a district hold?),
  3. searches the page for the full district dataset (سموحة / Smouha) so we know
     whether a district can be chosen by its own identifier.

Masked text only; this repository is public.
"""
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

DESKTOP_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

PAIRS_JS = """
() => {
  const s = document.querySelector('#GLUXCityList');
  if (!s) return null;
  return {value: s.value, pairs: [...s.options].map(o => [(o.text || '').trim(), o.value])};
}
"""

SEARCH_JS = """
([needles]) => {
  const out = {scripts: [], attrs: [], globals: []};
  const scripts = [...document.querySelectorAll('script')];
  for (const sc of scripts) {
    const t = sc.textContent || '';
    for (const n of needles) {
      if (t.indexOf(n) >= 0) {
        out.scripts.push({src: (sc.src || 'inline').slice(0, 120), needle: n, around: t.slice(Math.max(0, t.indexOf(n) - 120), t.indexOf(n) + 160)});
        break;
      }
    }
    if (out.scripts.length >= 6) break;
  }
  for (const el of document.querySelectorAll('*')) {
    for (const a of el.attributes || []) {
      if (needles.some(n => (a.value || '').indexOf(n) >= 0)) {
        out.attrs.push(el.tagName + '#' + (el.id || '-') + '@' + a.name + '=' + (a.value || '').slice(0, 160));
        break;
      }
    }
    if (out.attrs.length >= 8) break;
  }
  for (const k of Object.keys(window)) {
    try {
      const v = window[k];
      if (typeof v === 'string' && needles.some(n => v.indexOf(n) >= 0)) out.globals.push(k + ' :: ' + v.slice(0, 160));
      if (v && typeof v === 'object' && !(v instanceof Node)) {
        const s = JSON.stringify(v).slice(0, 200000);
        if (needles.some(n => s.indexOf(n) >= 0)) out.globals.push(k + ' (object)');
      }
    } catch (e) {}
    if (out.globals.length >= 6) break;
  }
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
        print("PROBE6: no AMAZON_COOKIES")
        return []
    try:
        arr = json.loads(raw)
    except Exception as e:
        print("PROBE6: cookies not JSON:", type(e).__name__)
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
    print("PROBE6: cookies loaded =", len(out))
    return out


def header(page):
    try:
        return mask(page.evaluate("() => { const e = document.querySelector('#glow-ingress-line2'); return e ? (e.innerText || '') : ''; }"))
    except Exception:
        return "?"


def open_panel(page):
    el = page.query_selector("#nav-global-location-popover-link")
    if el and el.is_visible():
        try:
            el.click(timeout=4000)
        except Exception:
            el.evaluate("e => e.click()")
    time.sleep(3.0)


def main():
    cookies = load_cookies()
    if not cookies:
        raise SystemExit("no cookies")
    needles = ["سموحة", "Smouha", "سيدي بشر", "لوران", "الشيخ زايد", "٦ أكتوبر"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=[
            "--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = browser.new_context(user_agent=DESKTOP_UA, locale="ar-EG",
                                  viewport={"width": 1366, "height": 900},
                                  extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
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
                        time.sleep(1.2)
                        break
                except Exception:
                    continue
            print("PROBE6: header before = %r" % header(page))
            open_panel(page)
            pairs = page.evaluate(PAIRS_JS)
            if pairs:
                print("PROBE6: current value = %r" % mask(pairs.get("value")))
                print("PROBE6: PAIRS = " + json.dumps([[mask(t), mask(v)] for t, v in pairs.get("pairs", [])], ensure_ascii=False)[:2400])
            else:
                print("PROBE6: no GLUXCityList")

            # Does a district-level pick survive a reload?
            picked = page.evaluate("""
            () => {
              const s = document.querySelector('#GLUXCityList');
              if (!s) return 'no select';
              const opt = [...s.options].find(o => (o.text || '').trim().toLowerCase() === 'giza');
              if (!opt) return 'no giza option';
              const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
              setter.call(s, opt.value);
              s.dispatchEvent(new Event('change', {bubbles: true}));
              return 'set to ' + opt.value;
            }
            """)
            print("PROBE6: pick giza = %s" % mask(picked))
            time.sleep(5.0)
            try:
                page.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=45000)
                time.sleep(3.0)
            except Exception:
                pass
            after = header(page)
            print("PROBE6: header after reload = %r" % after)
            print("PROBE6: header names a district = %s" % any(n in after for n in ["زايد", "Zayed", "الهرم", "Haram"]))

            found = page.evaluate(SEARCH_JS, [needles])
            print("PROBE6: SCRIPT_HITS = " + json.dumps([{k: mask(str(v)) for k, v in h.items()} for h in found.get("scripts", [])], ensure_ascii=False)[:1800])
            print("PROBE6: ATTR_HITS = " + json.dumps([mask(a) for a in found.get("attrs", [])], ensure_ascii=False)[:900])
            print("PROBE6: GLOBAL_HITS = " + json.dumps([mask(g) for g in found.get("globals", [])], ensure_ascii=False)[:900])
        except Exception as e:
            print("PROBE6: failed %s" % type(e).__name__)
        finally:
            ctx.close()
            browser.close()
    print("PROBE6: DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
