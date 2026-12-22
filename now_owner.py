#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Hold the one browser session the whole round shares.

Every scan group used to launch its own browser from the same cookie jar, so a
round put three identical token sets on one Amazon account at once and whichever
browser refreshed the rotating token invalidated the copies the other two held.
That is what put Alexandria on the sign-in wall mid-round.

Here one persistent browser owns the session. It opens a CDP port, the three
group processes attach to it (NOW_CDP_URL) and open their own pages inside it,
and the workflow stops it once the groups are done. One context, one session,
still three scans at the same time.
"""
import os
import sys
import time

from playwright.sync_api import sync_playwright

from amazon_now_bot import parse_playwright_cookies

UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")
DONE_FILE = "/tmp/now_groups_done"


def main():
    profile = (os.environ.get("NOW_PROFILE_DIR") or "").strip()
    if not profile:
        print("OWNER: NOW_PROFILE_DIR is not set")
        return 2
    port = (os.environ.get("NOW_CDP_PORT") or "9222").strip()
    cookies = parse_playwright_cookies((os.environ.get("AMAZON_COOKIES") or "").strip())
    os.makedirs(profile, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile,
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox",
                  f"--remote-debugging-port={port}"],
            user_agent=UA,
            locale="ar-EG",
            viewport={"width": 412, "height": 915},
            extra_http_headers={"Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8"},
        )
        try:
            have = [c for c in ctx.cookies() if "amazon.eg" in str(c.get("domain", ""))]
        except Exception:
            have = []
        if have:
            print(f"PROFILE: {len(have)} amazon.eg cookies already stored, jar not applied")
        elif cookies:
            ctx.add_cookies(cookies)
            print(f"PROFILE: profile was empty, seeded {len(cookies)} cookies from the jar")
        else:
            print("PROFILE: profile is empty and no jar was available")
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        print(f"OWNER: shared browser on port {port} with profile {profile}")
        deadline = time.time() + float(os.environ.get("NOW_OWNER_SECONDS") or "1500")
        while time.time() < deadline:
            if os.path.exists(DONE_FILE):
                break
            time.sleep(3)
        print("OWNER: groups finished, closing the shared browser")
        ctx.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
