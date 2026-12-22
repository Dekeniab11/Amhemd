#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The main deals channel: the biggest offers go there as well.

His rule: any offer at 80% or more also goes to the main channel, in addition to
the bot's own channel and his own chat. Anything below 80% is unchanged, so this
module never decides whether an offer is sent - only whether it is copied.
"""
import os
import re

import requests

MAIN_CHANNEL_ID = (os.environ.get("MAIN_CHANNEL_ID") or "-1002861729361").strip()
MIN_DISCOUNT = int((os.environ.get("MAIN_CHANNEL_MIN_DISCOUNT") or "80").strip())
_DISCOUNT = re.compile(r"خصم\s*(\d+)\s*%")


def discount_of(caption):
    m = _DISCOUNT.search(caption or "")
    return int(m.group(1)) if m else None


def maybe_forward(token, caption, photo="", buttons=None):
    """Copy an offer to the main channel when it is at or above the threshold."""
    disc = discount_of(caption)
    if disc is None or disc < MIN_DISCOUNT:
        return False
    if not token or not MAIN_CHANNEL_ID:
        return False
    try:
        if photo:
            r = requests.post(
                "https://api.telegram.org/bot%s/sendPhoto" % token,
                json={"chat_id": MAIN_CHANNEL_ID, "photo": photo,
                      "caption": caption, "parse_mode": "HTML"}, timeout=25)
        else:
            payload = {"chat_id": MAIN_CHANNEL_ID, "text": caption,
                       "parse_mode": "HTML"}
            if buttons:
                payload["reply_markup"] = {"inline_keyboard": buttons}
            r = requests.post("https://api.telegram.org/bot%s/sendMessage" % token,
                              json=payload, timeout=25)
        print("MAIN CHANNEL: %d%% -> %s" % (disc, r.status_code))
        return r.status_code == 200
    except Exception as e:
        print("MAIN CHANNEL: failed with %s" % type(e).__name__)
        return False
