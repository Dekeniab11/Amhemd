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
    area = (os.environ.get("MINT_AREA") or "alexandria").strip()
    port = (os.environ.get("MINT_CDP_PORT") or "9223").strip()
    with sync_playwright() as p:
        # A jar minted from a clean browser carries whatever address Amazon picks
        # for the runner's IP, and the round's guard then refuses to scan. So the
        # browser stays open on a CDP port, set_area.py points it at the area we
        # want, and only then are the cookies exported.
        b = p.chromium.launch(headless=True,
                              args=["--disable-blink-features=AutomationControlled", "--no-sandbox",
                                    f"--remote-debugging-port={port}"])
        ctx = b.new_context(user_agent=UA, locale="ar-EG", viewport={"width": 412, "height": 915},
                            extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"})
        page = ctx.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        page.goto(HOME, wait_until="domcontentloaded", timeout=60000)
        time.sleep(3)
        env = dict(os.environ)
        env["NOW_CDP_URL"] = f"http://127.0.0.1:{port}"
        # set_area only parses a jar for a standalone run; attached over CDP the
        # session lives in the browser, so hand it an empty list to parse.
        env["AMAZON_COOKIES"] = env.get("AMAZON_COOKIES") or "[]"
        import subprocess
        rc = subprocess.call([sys.executable, "set_area.py", "--area", area], env=env)
        print(f"MINT: set_area for {area} finished with {rc}")
        time.sleep(2)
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
