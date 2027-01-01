#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-off probe 2: what the site offers one level below a governorate.

The governorate list in the mobile sheet is the only selector set_area.py can
reach. This probe picks a governorate there and dumps whatever the sheet shows
next (district/area list, select options, dialog text), so we learn whether
districts like سموحة / الهرم / ٦ أكتوبر are selectable at all, and in what
spelling. It changes no address: nothing is confirmed, nothing is submitted.

Prints masked, truncated text only; this repository is public.
"""
import json
import os
import re
import time

from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")

TARGETS = [
    ("alexandria", ["alexandria", "الإسكندرية", "الاسكندرية"]),
    ("giza", ["giza", "الجيزة", "الجيزه"]),
    ("cairo", ["cairo", "القاهرة", "القاهره"]),
]

DUMP_JS = """
() => {
  const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
  const out = {header: '', dialogs: [], selects: [], lists: []};
  const h = document.querySelector('#glow-ingress-line2') || document.querySelector('#glow-ingress-block');
  out.header = h ? (h.innerText || '').trim().slice(0, 80) : '';
  out.dialogs = [...document.querySelectorAll('[role=dialog]')].filter(vis)
    .map(d => (d.innerText || '').trim().slice(0, 1200));
  out.selects = [...document.querySelectorAll('select')].filter(vis).map(s => ({
    id: s.id || '', name: s.name || '',
    opts: [...s.options].map(o => (o.text || '').trim()).filter(Boolean).slice(0, 120)
  }));
  out.lists = [...document.querySelectorAll('ul,ol,[role=listbox]')].filter(vis).map(e => ({
    id: e.id || '', cls: String(e.className || '').slice(0, 40),
    items: [...e.querySelectorAll('li,[role=option]')]
      .map(x => (x.innerText || '').trim()).filter(Boolean).slice(0, 120)
  })).filter(l => l.items.length);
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
        print("PROBE2: no AMAZON_COOKIES")
        return []
    try:
        arr = json.loads(raw)
    except Exception as e:
        print("PROBE2: cookies not JSON:", type(e).__name__)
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
    print("PROBE2: cookies loaded =", len(out))
    return out


def open_city_list(page):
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
                for _ in range(20):
                    time.sleep(0.5)
                    link = page.query_selector("#GLUXMobileCityLink")
                    if link and link.is_visible():
                        break
                if link and link.is_visible():
                    break
            except Exception:
                continue
        if link and link.is_visible():
            break
    if not (link and link.is_visible()):
        print("PROBE2: no city link")
        return False
    link.click(timeout=5000)
    time.sleep(2.5)
    return bool(page.query_selector("#GLUXMobilePrimaryCityList"))


def city_entries(page):
    box = page.query_selector("#GLUXMobilePrimaryCityList")
    if not box:
        return []
    seen = []
    for el in box.query_selector_all("*"):
        try:
            t = mask(el.inner_text())
        except Exception:
            continue
        if t and len(t) <= 40 and t not in [s for s, _ in seen]:
            seen.append((t, el))
    return seen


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
        print("PROBE2: header before = %r" % mask(page.evaluate(
            "() => { const e = document.querySelector('#glow-ingress-line2') || "
            "document.querySelector('#glow-ingress-block'); return e ? e.innerText : ''; }")))

        if open_city_list(page):
            entries = city_entries(page)
            print("PROBE2: CITYLIST_COUNT =", len(entries))
            print("PROBE2: CITYLIST = " + json.dumps([t for t, _ in entries], ensure_ascii=False))

        for name, hints in TARGETS:
            try:
                page.goto("https://www.amazon.eg/?language=ar_AE",
                          wait_until="domcontentloaded", timeout=45000)
                time.sleep(2.0)
                if not open_city_list(page):
                    print("PROBE2: %s -> could not open city list" % name)
                    continue
                entries = city_entries(page)
                hit = None
                for hint in hints:
                    for t, el in entries:
                        if hint.lower() in t.lower():
                            hit = (t, el)
                            break
                    if hit:
                        break
                if not hit:
                    print("PROBE2: %s -> governorate entry not found" % name)
                    continue
                label, el = hit
                print("PROBE2: %s -> clicking governorate %r" % (name, label))
                try:
                    el.click(timeout=5000)
                except Exception:
                    el.evaluate("e => { let n = e; while (n && ['A','BUTTON','LI'].indexOf(n.tagName) < 0) n = n.parentElement; (n || e).click(); }")
                time.sleep(3.5)
                dump = page.evaluate(DUMP_JS)
                clean = {
                    "header": mask(dump.get("header")),
                    "dialogs": [mask(d) for d in dump.get("dialogs", [])][:3],
                    "selects": [{"id": s["id"], "name": s["name"],
                                 "opts": [mask(o) for o in s["opts"]]} for s in dump.get("selects", [])][:4],
                    "lists": [{"id": l["id"], "items": [mask(i) for i in l["items"]]}
                              for l in dump.get("lists", [])][:4],
                }
                print("PROBE2: %s -> DUMP = %s" % (name, json.dumps(clean, ensure_ascii=False)[:2600]))
            except Exception as e:
                print("PROBE2: %s -> failed %s" % (name, type(e).__name__))
        print("PROBE2: DONE")
        ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
