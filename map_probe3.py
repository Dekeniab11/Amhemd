#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-off probe 5: what the desktop location panel offers after a city is picked.

The desktop panel exposes SELECT#GLUXCityList. This probe picks Alexandria,
Cairo and Giza in turn (fresh context each), and after each pick dumps every
select with all its options, every GLUX element, every iframe and anything
map-shaped. Read-only: nothing is confirmed and no address is submitted.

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

CITIES = ["Alexandria", "Cairo", "Giza"]
DISTRICTS = ["سموحة", "سموحه", "سيدي بشر", "لوران", "الهرم", "أكتوبر", "اكتوبر",
             "السيدة زينب", "الشيخ زايد", "Smouha", "Haram", "Zayed", "Zeinab"]

DUMP_JS = """
() => {
  const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
  const out = {header: '', selects: [], glux: [], mapish: [], iframes: [], text: ''};
  const h = document.querySelector('#glow-ingress-line2');
  out.header = h ? (h.innerText || '').trim().slice(0, 60) : '';
  out.selects = [...document.querySelectorAll('select')].filter(vis).map(s => ({
    id: s.id || '', name: s.name || '', value: s.value || '',
    count: s.options.length,
    opts: [...s.options].map(o => (o.text || '').trim()).filter(Boolean).slice(0, 200)
  }));
  out.glux = [...document.querySelectorAll('[id^=GLUX],[id*=GLUX],[id^=glow]')].filter(vis).slice(0, 60)
    .map(e => e.tagName + '#' + (e.id || '-') + ' :: ' + (e.innerText || '').trim().slice(0, 40).replace(/\\n/g, ' '));
  out.mapish = [...document.querySelectorAll('*')]
    .filter(e => vis(e) && (/map/i.test(e.id || '') || /map/i.test(String(e.className || ''))))
    .slice(0, 20).map(e => e.tagName + '#' + (e.id || '-') + '.' + String(e.className || '').slice(0, 30));
  out.iframes = [...document.querySelectorAll('iframe')].map(f => (f.src || '(no src)').slice(0, 160));
  const panel = document.querySelector('#GLUXSpecifyLocationDiv') || document.querySelector('#GLUXAddressBlock');
  out.text = panel ? (panel.innerText || '').trim().slice(0, 1000) : '';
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
        print("PROBE5: no AMAZON_COOKIES")
        return []
    try:
        arr = json.loads(raw)
    except Exception as e:
        print("PROBE5: cookies not JSON:", type(e).__name__)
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
    print("PROBE5: cookies loaded =", len(out))
    return out


def dump(page, tag):
    try:
        d = page.evaluate(DUMP_JS)
    except Exception as e:
        print("PROBE5: %s dump failed %s" % (tag, type(e).__name__))
        return {}
    print("PROBE5: %s header = %r" % (tag, mask(d.get("header"))))
    for s in d.get("selects", []):
        print("PROBE5: %s SELECT#%s name=%s value=%r count=%s opts=%s" % (
            tag, s["id"], s["name"], mask(s["value"]), s["count"],
            json.dumps([mask(o) for o in s["opts"]], ensure_ascii=False)[:1800]))
    print("PROBE5: %s GLUX = %s" % (tag, json.dumps([mask(x) for x in d.get("glux", [])], ensure_ascii=False)[:1200]))
    print("PROBE5: %s MAPISH = %s" % (tag, json.dumps(d.get("mapish", []), ensure_ascii=False)[:600]))
    print("PROBE5: %s IFRAMES = %s" % (tag, json.dumps(d.get("iframes", []), ensure_ascii=False)[:800]))
    print("PROBE5: %s TEXT = %s" % (tag, json.dumps(mask(d.get("text", ""))[:900], ensure_ascii=False)))
    return d


def pick_city(page, city):
    res = page.evaluate("""
    ([city]) => {
      const sels = [...document.querySelectorAll('select')].filter(s => /GLUXCityList/.test(s.id || ''));
      if (!sels.length) return 'no city select';
      const s = sels[0];
      let target = null;
      for (const o of s.options) {
        if ((o.text || '').trim().toLowerCase() === city.toLowerCase()) { target = o; break; }
      }
      if (!target) {
        for (const o of s.options) {
          if ((o.text || '').trim().toLowerCase().indexOf(city.toLowerCase()) >= 0) { target = o; break; }
        }
      }
      if (!target) return 'no option for ' + city + ' among ' + s.options.length;
      const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
      setter.call(s, target.value);
      s.dispatchEvent(new Event('input', {bubbles: true}));
      s.dispatchEvent(new Event('change', {bubbles: true}));
      return 'picked ' + (target.text || '').trim() + ' value=' + target.value;
    }
    """, [city])
    return res


def run_city(pw, city, cookies):
    print("PROBE5: ===== %s =====" % city)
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
        el = page.query_selector("#nav-global-location-popover-link")
        if el and el.is_visible():
            try:
                el.click(timeout=4000)
            except Exception:
                el.evaluate("e => e.click()")
        time.sleep(3.0)
        dump(page, city + "-panel")
        print("PROBE5: %s pick = %s" % (city, mask(pick_city(page, city))))
        time.sleep(4.0)
        d = dump(page, city + "-after")
        # Does any option anywhere name one of the districts?
        joined = json.dumps(d, ensure_ascii=False)
        hits = [x for x in DISTRICTS if x in joined]
        print("PROBE5: %s DISTRICT_HITS = %s" % (city, json.dumps(hits, ensure_ascii=False)))
    except Exception as e:
        print("PROBE5: %s failed %s" % (city, type(e).__name__))
    finally:
        ctx.close()
        browser.close()


def main():
    cookies = load_cookies()
    if not cookies:
        raise SystemExit("no cookies")
    with sync_playwright() as pw:
        for city in CITIES:
            run_city(pw, city, cookies)
    print("PROBE5: DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
