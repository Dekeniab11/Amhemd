"""Read-only Telegram check: can each bot see and post to its chat?

Prints only booleans, chat type and member status - never a title, a token or
a chat id beyond the ones passed in.
"""
import json
import os
import sys
import urllib.parse
import urllib.request


def api(token, method, **params):
    url = "https://api.telegram.org/bot%s/%s?%s" % (token, method, urllib.parse.urlencode(params))
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # network error
        return {"ok": False, "description": type(exc).__name__}


def check(label, token, chat_id):
    print("== %s" % label)
    if not token:
        print("  no token configured")
        return
    me = api(token, "getMe")
    if not me.get("ok"):
        print("  getMe failed: %s" % me.get("description"))
        return
    bot_id = (me.get("result") or {}).get("id")
    print("  bot is valid (getMe ok)")
    chat = api(token, "getChat", chat_id=chat_id)
    if not chat.get("ok"):
        print("  getChat failed: code=%s description=%s" % (chat.get("error_code"), chat.get("description")))
        return
    result = chat.get("result") or {}
    print("  getChat ok: type=%s" % result.get("type"))
    member = api(token, "getChatMember", chat_id=chat_id, user_id=bot_id)
    if not member.get("ok"):
        print("  getChatMember failed: code=%s description=%s"
              % (member.get("error_code"), member.get("description")))
        return
    info = member.get("result") or {}
    print("  bot membership status=%s" % info.get("status"))
    rights = {k: info.get(k) for k in
              ("can_send_messages", "can_post_messages", "can_edit_messages",
               "can_delete_messages", "is_anonymous")
              if k in info}
    print("  rights=%s" % rights)


if __name__ == "__main__":
    check("amazon-now channel", os.environ.get("NOW_TELEGRAM_TOKEN", "").strip(),
          os.environ.get("NOW_CHANNEL_ID", "").strip())
    check("carrefour channel", os.environ.get("CARREFOUR_TELEGRAM_TOKEN", "").strip(),
          os.environ.get("CARREFOUR_CHANNEL_ID", "").strip())
    sys.exit(0)
