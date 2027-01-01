import json, os, time
from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
arr = json.loads(raw) if raw else []
cks = []
for c in arr if isinstance(arr, list) else []:
    if isinstance(c, dict) and c.get("name") and c.get("value"):
        cks.append({"name": str(c["name"]), "value": str(c["value"]),
                    "domain": str(c.get("domain") or ".amazon.eg"),
                    "path": str(c.get("path") or "/")})
print("PROBE: cookies", len(cks))

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True, args=["--no-sandbox",
                          "--disable-blink-features=AutomationControlled"])
    ctx = b.new_context(user_agent=UA, viewport={"width": 412, "height": 915}, locale="ar-EG")
    ctx.add_cookies(cks)
    p = ctx.new_page()
    p.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=60000)
    time.sleep(3)
    hdr = p.evaluate("() => { const e = document.querySelector('#glow-ingress-line2'); return e ? e.innerText.trim().slice(0,40) : ''; }")
    print("PROBE: header", hdr)
    link = p.query_selector("#GLUXMobileCityLink")
    for attempt in range(3):
        if link and link.is_visible():
            break
        for op in ("#nav-global-location-popover-link", "#glow-ingress-block",
                   "#nav-global-location-slot a", "#nav-global-location-slot"):
            el = p.query_selector(op)
            if not (el and el.is_visible()):
                continue
            try:
                el.click(timeout=3000)
            except Exception:
                try:
                    el.evaluate("e => e.click()")
                except Exception:
                    continue
            print("PROBE: opener", op)
            for _ in range(20):
                time.sleep(0.5)
                link = p.query_selector("#GLUXMobileCityLink")
                if link and link.is_visible():
                    break
            if link and link.is_visible():
                break
        if link and link.is_visible():
            break
        p.goto("https://www.amazon.eg/?language=ar_AE", wait_until="domcontentloaded", timeout=60000)
        time.sleep(3)
        link = p.query_selector("#GLUXMobileCityLink")
    print("PROBE: citylink", bool(link and link.is_visible()))
    if link and link.is_visible():
        link.click(timeout=5000)
        time.sleep(3)
        box = p.query_selector("#GLUXMobilePrimaryCityList") or p.query_selector("[id*=CityList]")
        print("PROBE: listbox", bool(box))
        if box:
            seen = []
            for el in box.query_selector_all("*"):
                try:
                    t = (el.inner_text() or "").strip()
                except Exception:
                    continue
                if t and len(t) <= 40 and t not in seen:
                    seen.append(t)
            print("PROBE: CITYLIST_COUNT", len(seen))
            print("PROBE: CITYLIST " + json.dumps(seen, ensure_ascii=False))
    ctx.close()
    b.close()
