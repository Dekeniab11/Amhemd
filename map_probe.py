#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-off probe 3: the map picker.

Mohamed says districts are chosen on the map, not from the governorate list.
This probe (a) discovers the map entry point and its search input in the
location sheet, printing the ids/classes it finds, then (b) types a district
name into that search, prints what the map returns, and (c) if a suggestion
matches, confirms it and reads the header back after a clean reload.

Prints masked, truncated text only; this repository is public.
"""
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")

TERM = os.environ.get("MAP_TERM") or "سموحة"
HINTS = ["سموحة", "سموحه", "smouha"]

SHAPE_JS = """
() => {
  const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
  const panel = document.querySelector('[role=dialog]') || document.body;
  const out = {mapish: [], inputs: [], nodes: []};
  out.mapish = [...document.querySelectorAll('*')]
    .filter(e => vis(e) && (/map/i.test(e.id || '') || /map/i.test(String(e.className || ''))))
    .slice(0, 40)
    .map(e => e.tagName + '#' + (e.id || '-') + '.' + String(e.className || '').slice(0, 50)
              + ' :: ' + (e.innerText || '').trim().slice(0, 50).replace(/\\n/g, ' '));
  out.inputs = [...panel.querySelectorAll('input,textarea')].filter(vis).slice(0, 25)
    .map(e => e.tagName + '#' + (e.id || '-') + '[name=' + (e.name || '-') + ']'
              + '[ph=' + (e.placeholder || '-').slice(0, 30) + '][type=' + (e.type || '-') + ']');
  out.nodes = [...panel.querySelectorAll('[id]')].filter(vis).slice(0, 120)
    .map(e => e.tagName + '#' + (e.id || '-') + ' :: ' + (e.innerText || '').trim().slice(0, 40).replace(/\\n/g, ' '));
  return out;
}
"""

MAPTEXT_JS = """
() => {
  const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
  const hits = [];
  for (const e of document.querySelectorAll('a,button,[role=button],span,div')) {
    if (!vis(e)) continue;
    const t = (e.innerText || '').trim();
    if (!t || t.length > 40) continue;
    if (/map|خريطة|الخريطة|على الخريطة|حدد موقع/i.test(t)) {
      hits.push(e.tagName + '#' + (e.id || '-') + ' :: ' + t.slice(0, 40));
      if (hits.length >= 15) break;
    }
  }
  return hits;
}
"""

RESULTS_JS = """
() => {
  const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
  const out = [];
  const sel = '[role=option], li, [role=listbox] a, [role=listbox] div, [class*=suggest] div, [class*=result] li';
  for (const e of document.querySelectorAll(sel)) {
    if (!vis(e)) continue;
    const t = (e.innerText || '').trim().replace(/\\s+/g, ' ');
    if (!t || t.length > 80) continue;
    if (out.indexOf(t) >= 0) continue;
    out.push(t);
    if (out.length >= 40) break;
  }
  return out;
}
"""


def mask(text):
    text = re.sub(r"(?i)mohamed|muhammed|mohammed|kamal|محمد|كمال", " ", text or "")
    text = re.sub(r"\d{5,}", "#####", text)
    return re.sub(r"\s+", " ", text).strip()


def load_cookies():
    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    if not raw:
        print("PROBE3: no AMAZON_COOKIES")
        return []
    try:
        arr = json.loads(raw)
    except Exception as e:
        print("PROBE3: cookies not JSON:", type(e).__name__)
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
    print("PROBE3: cookies loaded =", len(out))
    return out


HEADER_JS = ("() => { const e = document.querySelector('#glow-ingress-line2') || "
             "document.querySelector('#glow-ingress-block'); return e ? (e.innerText || '') : ''; }")


def header(page):
    try:
        return mask(page.evaluate(HEADER_JS))
    except Exception:
        return ""


def open_sheet(page):
    link = page.query_selector("#GLUXMobileCityLink")
    for attempt in (1, 2, 3):
        if link and link.is_visible():
            break
        if attempt > 1:
            try:
                page.goto("https://www.amazon.eg/?language=ar_AE",
                          wait_until="domcontentloaded", timeout=45000)
                page.wait_for_load_state("networkidle", timeout=20000)
            except Exception:
                pass
            time.sleep(2.0)
        for opener in ("#nav-global-location-popover-link", "#glow-ingress-block",
                       "#nav-global-location-slot a", "#nav-global-location-slot"):
            try:
                el = page.query_selector(opener)
                if not (el and el.is_visible()):
                    continue
                try:
                    el.click(timeout=3000)
                except Exception:
                    el.evaluate("e => e.click()")
                time.sleep(3.0)
                break
            except Exception:
                continue
        link = page.query_selector("#GLUXMobileCityLink")
        if link and link.is_visible():
            break
    return bool(page.query_selector("#GLUXMobileCityLink"))


def main():
    cookies = load_cookies()
    if not cookies:
        raise SystemExit("no cookies")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=[
            "--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = browser.new_context(user_agent=UA, locale="ar-EG",
                                  viewport={"width": 412, "height": 915},
                                  extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
        ctx.add_cookies(cookies)
        page = ctx.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        page.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        print("PROBE3: header before = %r" % header(page))
        print("PROBE3: sheet opened = %s" % open_sheet(page))
        time.sleep(1.5)

        shape = page.evaluate(SHAPE_JS)
        print("PROBE3: MAPISH = " + json.dumps([mask(x) for x in shape.get("mapish", [])], ensure_ascii=False)[:1500])
        print("PROBE3: INPUTS = " + json.dumps(shape.get("inputs", []), ensure_ascii=False)[:1200])
        print("PROBE3: NODES = " + json.dumps([mask(x) for x in shape.get("nodes", [])], ensure_ascii=False)[:2500])
        print("PROBE3: MAPTEXT = " + json.dumps([mask(x) for x in page.evaluate(MAPTEXT_JS)], ensure_ascii=False)[:1200])

        # Try to open the map view.
        opened = page.evaluate("""
        () => {
          const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
          const cands = [...document.querySelectorAll('a,button,[role=button],span')].filter(e => {
            if (!vis(e)) return false;
            const t = (e.innerText || '').trim();
            const id = (e.id || '') + ' ' + String(e.className || '');
            return /map/i.test(id) || (/خريطة|map/i.test(t) && t.length < 40);
          });
          if (!cands.length) return 'none';
          const e = cands[0];
          try { e.click(); } catch (err) { return 'clickfail'; }
          return 'clicked ' + e.tagName + '#' + (e.id || '-') + ' :: ' + (e.innerText || '').trim().slice(0, 30);
        }
        """)
        print("PROBE3: map open = %s" % mask(opened))
        time.sleep(3.0)

        shape2 = page.evaluate(SHAPE_JS)
        print("PROBE3: AFTER INPUTS = " + json.dumps(shape2.get("inputs", []), ensure_ascii=False)[:1200])
        print("PROBE3: AFTER MAPISH = " + json.dumps([mask(x) for x in shape2.get("mapish", [])], ensure_ascii=False)[:1200])

        # Type the district into whatever search box the map view offers.
        typed = page.evaluate("""
        ([term]) => {
          const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
          const boxes = [...document.querySelectorAll('input[type=search],input[type=text],input:not([type])')]
            .filter(e => vis(e) && !e.readOnly);
          if (!boxes.length) return 'no input';
          const b = boxes[0];
          b.focus();
          b.value = '';
          const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
          setter.call(b, term);
          b.dispatchEvent(new Event('input', {bubbles: true}));
          b.dispatchEvent(new Event('change', {bubbles: true}));
          return 'typed into ' + b.tagName + '#' + (b.id || '-') + '[ph=' + (b.placeholder || '-').slice(0, 30) + ']';
        }
        """, [TERM])
        print("PROBE3: type = %s" % mask(typed))
        time.sleep(4.0)
        results = page.evaluate(RESULTS_JS)
        print("PROBE3: RESULTS = " + json.dumps([mask(r) for r in results][:30], ensure_ascii=False)[:2000])

        # Click the first result that matches the district, then confirm.
        picked = page.evaluate("""
        ([hints]) => {
          const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
          const nodes = [...document.querySelectorAll('[role=option], li, a, div[role=button], button')];
          for (const h of hints) {
            for (const e of nodes) {
              if (!vis(e)) continue;
              const t = (e.innerText || '').trim();
              if (!t || t.length > 80) continue;
              if (t.toLowerCase().indexOf(h.toLowerCase()) >= 0) {
                try { e.click(); } catch (err) { continue; }
                return 'clicked :: ' + t.slice(0, 50);
              }
            }
          }
          return 'no match';
        }
        """, [HINTS])
        print("PROBE3: pick = %s" % mask(picked))
        time.sleep(3.0)

        for sel in ("#GLUXPostalUpdateButton", "input[name='glowDoneButton']",
                    "button[name='glowDoneButton']", "button:has-text('تم')",
                    "button:has-text('Done')", "input[type='submit']"):
            try:
                loc = page.locator(sel).first
                if loc.count() and loc.is_visible():
                    loc.click(timeout=5000)
                    print("PROBE3: confirm = %s" % sel)
                    break
            except Exception:
                continue
        time.sleep(2.5)

        try:
            page.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=45000)
            time.sleep(2.5)
        except Exception:
            pass
        after = header(page)
        print("PROBE3: header after = %r" % after)
        print("PROBE3: header matches district = %s" % any(h.lower() in after.lower() for h in HINTS))
        print("PROBE3: DONE")
        ctx.close()
        browser.close()


if __name__ == "__main__":
    sys.exit(main())
