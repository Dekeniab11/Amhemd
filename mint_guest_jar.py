#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mint a fresh guest amazon.eg jar on a runner and store it in the private repo.

The radar no longer depends on the owner's signed-in session: guest sessions see
the storefront, keep sending offers, and never need him to export cookies. This
mints one from a clean browser and puts it where the workflows can read it, the
same way the Cairo and Giza jars were made.

The jar itself is never printed: it goes straight into the private store.
"""
import base64
import json
import os
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
HOME = "https://www.amazon.eg/?language=ar_AE"
TOKEN = os.environ.get("SUBS_TOKEN", "").strip()
REPO = (os.environ.get("SUBS_REPO") or "Dekeniab11/radar-subscribers").strip()
PATH = (os.environ.get("JAR_PATH") or "jars/alexandria.json").strip()


def gh(method, path, body=None):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}", method=method,
                                 data=json.dumps(body).encode() if body else None)
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Accept", "application/vnd.github+json")
    raw = urllib.request.urlopen(req).read().decode()
    return json.loads(raw) if raw.strip() else {}


def main():
    if not TOKEN:
        print("MINT: no SUBS_TOKEN")
        return 2
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True,
                              args=["--disable-blink-features=AutomationControlled", "--no-sandbox"])
        ctx = b.new_context(user_agent=UA, locale="ar-EG", viewport={"width": 412, "height": 915},
                            extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
        page = ctx.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        page.goto(HOME, wait_until="domcontentloaded", timeout=60000)
        time.sleep(3)
        try:
            page.mouse.wheel(0, 600)
            time.sleep(1.5)
        except Exception:
            pass
        cookies = ctx.cookies()
        b.close()
    jar = [{"name": c["name"], "value": c["value"], "domain": c["domain"], "path": c["path"],
            "secure": bool(c.get("secure", True)), "httpOnly": bool(c.get("httpOnly", False)),
            "sameSite": c.get("sameSite") or "Lax"}
           for c in cookies if "amazon.eg" in str(c.get("domain", ""))]
    if not jar:
        print("MINT: the browser produced no amazon.eg cookies")
        return 1
    body = json.dumps(jar, ensure_ascii=False).encode()
    try:
        sha = gh("GET", f"contents/{PATH}")["sha"]
    except Exception:
        sha = None
    payload = {"message": "jar: fresh guest amazon.eg session minted on the runner",
               "content": base64.b64encode(body).decode(), "branch": "main"}
    if sha:
        payload["sha"] = sha
    gh("PUT", f"contents/{PATH}", payload)
    print(f"MINT: {len(jar)} amazon.eg cookies stored in {REPO}/{PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
