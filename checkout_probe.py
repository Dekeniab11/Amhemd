#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-off probe: can a district be set at checkout, without an account?

Steps: add a cheap in-stock item to the cart, open the cart, click proceed to
checkout, and stop at whatever comes next. If an address form appears, dump what
it asks for (typed field or dropdown, and the dropdown's options). Never places
an order and never enters payment: the click guard below refuses any control
whose text looks like place-order or payment.

Masked text only; this repository is public.
"""
import json
import os
import re
import sys
import time
from urllib.parse import quote_plus

from playwright.sync_api import sync_playwright

DESKTOP_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

SEARCH_TERM = "قلم"
FORBIDDEN = re.compile(
    r"(place your order|place order|buy now|اشتر[ِي]|تقديم الطلب|إتمام الشراء|"
    r"تأكيد الطلب|ادفع|pay now|submit order)", re.I)

FIELDS_JS = """
() => {
  const vis = e => !!(e && (e.offsetWidth || e.offsetHeight || e.getClientRects().length));
  const out = {url: location.href, title: document.title.slice(0, 120), fields: [], selects: [], buttons: [], text: ''};
  out.fields = [...document.querySelectorAll('input,textarea')].filter(vis).slice(0, 30).map(e => ({
    tag: e.tagName, id: e.id || '', name: e.name || '', type: e.type || '',
    ph: (e.placeholder || '').slice(0, 40), label: (e.getAttribute('aria-label') || '').slice(0, 40)
  }));
  out.selects = [...document.querySelectorAll('select')].filter(vis).slice(0, 12).map(s => ({
    id: s.id || '', name: s.name || '', count: s.options.length,
    opts: [...s.options].map(o => (o.text || '').trim()).filter(Boolean).slice(0, 60)
  }));
  out.buttons = [...document.querySelectorAll('button,input[type=submit],a.a-button-text')].filter(vis)
    .slice(0, 40).map(e => (e.innerText || e.value || '').trim().slice(0, 40)).filter(Boolean);
  out.text = (document.body.innerText || '').trim().slice(0, 900);
  return out;
}
"""


def mask(text):
    text = re.sub(r"(?i)mohamed|muhammed|mohammed|kamal|محمد|كمال", " ", text or "")
    text = re.sub(r"\d{6,}", "######", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def load_cookies():
    raw = (os.environ.get("AMAZON_COOKIES") or "").strip()
    if not raw:
        print("CHK: no AMAZON_COOKIES")
        return []
    try:
        arr = json.loads(raw)
    except Exception as e:
        print("CHK: cookies not JSON:", type(e).__name__)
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
    print("CHK: cookies loaded =", len(out))
    return out


def header(page):
    try:
        return mask(page.evaluate(
            "() => { const e = document.querySelector('#glow-ingress-line2') || "
            "document.querySelector('#glow-ingress-block'); return e ? (e.innerText || '') : ''; }"))
    except Exception:
        return "?"


def delivery_line(page):
    try:
        return mask(page.evaluate(
            "() => { const s = ['#mir-layout-DELIVERY_BLOCK','#deliveryBlockMessage',"
            "'#contextualIngressPtLabel','#fulfillerInfoFeature_feature_div']; "
            "for (const q of s) { const e = document.querySelector(q); "
            "if (e && e.innerText && e.innerText.trim()) return e.innerText.trim().slice(0, 200); } return ''; }"))
    except Exception:
        return ""


def safe_click(page, selector_list, label):
    for sel in selector_list:
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible():
                txt = (loc.inner_text() or "") + " " + (loc.get_attribute("value") or "")
                if FORBIDDEN.search(txt):
                    print("CHK: refused to click %s (%s looks like an order control)" % (label, sel))
                    return False
                loc.click(timeout=8000)
                print("CHK: clicked %s via %s" % (label, sel))
                return True
        except Exception as e:
            print("CHK: click %s via %s failed %s" % (label, sel, type(e).__name__))
    print("CHK: no clickable %s" % label)
    return False


def main():
    cookies = load_cookies()
    if not cookies:
        raise SystemExit("no cookies")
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
            print("CHK: header before = %r" % header(page))

            page.goto("https://www.amazon.eg/s?k=" + quote_plus(SEARCH_TERM) + "&language=ar_AE",
                      wait_until="domcontentloaded", timeout=60000)
            time.sleep(3.0)
            href = page.evaluate("""
            () => {
              const links = [...document.querySelectorAll('a[href*="/dp/"]')].map(a => a.href).filter(h => h.indexOf('/dp/') > 0);
              return links.length ? links[0] : '';
            }
            """)
            print("CHK: first result = %s" % (href.split('/dp/')[-1].split('?')[0][:20] if href else "none"))
            if not href:
                print("CHK: no search result, stopping")
                return 0
            page.goto(href.split('?')[0] + "?language=ar_AE", wait_until="domcontentloaded", timeout=60000)
            time.sleep(3.0)
            print("CHK: product title = %s" % mask(page.title())[:80])
            print("CHK: delivery line = %r" % delivery_line(page))

            added = safe_click(page, ["#add-to-cart-button", "input[name='submit.add-to-cart']",
                                      "button[name='submit.add-to-cart']"], "add to cart")
            print("CHK: add to cart = %s" % added)
            time.sleep(4.0)
            print("CHK: cart count = %s" % mask(page.evaluate(
                "() => { const e = document.querySelector('#nav-cart-count'); return e ? e.innerText : ''; }")))

            page.goto("https://www.amazon.eg/gp/cart/view.html?language=ar_AE",
                      wait_until="domcontentloaded", timeout=60000)
            time.sleep(3.0)
            print("CHK: cart items = %s" % mask(page.evaluate(
                "() => { const e = document.querySelector('#activeCartViewForm, #sc-active-cart'); "
                "return e ? (e.innerText || '').slice(0, 160) : ''; }")))
            print("CHK: proceed button = %s" % page.evaluate(
                "() => !!document.querySelector('#sc-buy-box-ptc-button, input[name=\"proceedToRetailCheckout\"]')"))

            safe_click(page, ["#sc-buy-box-ptc-button input", "input[name='proceedToRetailCheckout']",
                              "#sc-buy-box-ptc-button"], "proceed to checkout")
            time.sleep(6.0)

            d = page.evaluate(FIELDS_JS)
            print("CHK: after checkout url = %s" % d.get("url", "")[:140])
            print("CHK: after checkout title = %s" % mask(d.get("title", ""))[:100])
            print("CHK: FIELDS = " + json.dumps(d.get("fields", []), ensure_ascii=False)[:1500])
            print("CHK: SELECTS = " + json.dumps([[s.get("id"), s.get("name"), s.get("count"), [mask(o) for o in s.get("opts", [])][:40]] for s in d.get("selects", [])], ensure_ascii=False)[:1800])
            print("CHK: BUTTONS = " + json.dumps([mask(b) for b in d.get("buttons", [])][:30], ensure_ascii=False)[:800])
            print("CHK: TEXT = " + json.dumps(mask(d.get("text", ""))[:700], ensure_ascii=False))

            # Back to a product page: did the delivery area move?
            page.goto(href.split('?')[0] + "?language=ar_AE", wait_until="domcontentloaded", timeout=60000)
            time.sleep(3.0)
            print("CHK: header after = %r" % header(page))
            print("CHK: delivery line after = %r" % delivery_line(page))

            # Leave the cart as we found it.
            try:
                page.goto("https://www.amazon.eg/gp/cart/view.html?language=ar_AE",
                          wait_until="domcontentloaded", timeout=60000)
                time.sleep(2.0)
                removed = page.evaluate("""
                () => {
                  const b = [...document.querySelectorAll('input[type=submit][value*="Delete"], input[data-action="delete"], span.a-icon-close')];
                  if (!b.length) return 'no delete control';
                  try { b[0].click(); return 'clicked delete'; } catch (e) { return 'delete click failed'; }
                }
                """)
                print("CHK: cart cleanup = %s" % removed)
                time.sleep(2.0)
                print("CHK: cart count after cleanup = %s" % mask(page.evaluate(
                    "() => { const e = document.querySelector('#nav-cart-count'); return e ? e.innerText : ''; }")))
            except Exception as e:
                print("CHK: cart cleanup failed %s" % type(e).__name__)
        except Exception as e:
            print("CHK: failed %s" % type(e).__name__)
        finally:
            ctx.close()
            browser.close()
    print("CHK: DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
