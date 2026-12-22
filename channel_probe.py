#!/usr/bin/env python3
"""Prove a bot can post to the main deals channel, and say why if it cannot."""
import json
import os
import sys

import requests

CHANNEL = os.environ.get("MAIN_CHANNEL_ID", "-1002861729361")
BOTS = {
    "now": ("NOW_TELEGRAM_TOKEN", "أمازون ناو"),
    "carrefour": ("CARREFOUR_TELEGRAM_TOKEN", "كارفور"),
}


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else ""
    if which not in BOTS:
        print("PROBE: unknown bot %r" % which)
        return 2
    env, title = BOTS[which]
    token = (os.environ.get(env) or "").strip()
    if not token:
        print("PROBE %s: no token in %s" % (which, env))
        return 3
    text = ("اختبار قناة العروض الكبيرة — بوت %s. "
            "لو وصلتك الرسالة دي يبقى البوت قادر ينشر هنا." % title)
    try:
        r = requests.post("https://api.telegram.org/bot%s/sendMessage" % token,
                          json={"chat_id": CHANNEL, "text": text}, timeout=25)
        data = {}
        try:
            data = r.json()
        except Exception:
            pass
        print("PROBE %s: status=%s ok=%s description=%s"
              % (which, r.status_code, data.get("ok"), (data.get("description") or "")[:120]))
        return 0 if (r.status_code == 200 and data.get("ok")) else 4
    except Exception as e:
        print("PROBE %s: failed with %s" % (which, type(e).__name__))
        return 5


if __name__ == "__main__":
    sys.exit(main())
