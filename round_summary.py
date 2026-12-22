"""One Amazon Now round summary, sent to the owner chats.

Ported from the dispatcher the radars ran under while they were a web service:
the three scan groups each write their own state file, and this job reads them
afterwards and sends a single message per area. Nothing here sends an offer -
the scan groups already did that the moment each offer was found.
"""
import json
import os
import sys

import requests

AREA_LABELS = {"alex": "الإسكندرية", "cairo": "القاهرة", "giza": "الجيزة"}
AREA_DIRS = {"alex": ".", "cairo": "addr2", "giza": "addr3"}
GROUPS = ("a", "b", "c")


def load_stats(area, group, run_id):
    path = os.path.join(AREA_DIRS[area], "sent_now_%s.json" % group)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    block = data.get("__LAST_STATS__") or {}
    if not block:
        return {}
    if run_id and str(block.get("run_id") or "") != str(run_id):
        return {}
    return block


def main():
    area = (sys.argv[1] if len(sys.argv) > 1 else "alex").strip().lower()
    if area not in AREA_LABELS:
        print("unknown area %r" % area)
        return 1
    run_id = (os.environ.get("RADAR_JOB_ID") or "").strip()
    stats = [s for s in (load_stats(area, g, run_id) for g in GROUPS) if s]
    if not stats:
        print("no round statistics for %s - no summary sent" % area)
        return 0
    checked = sum(int(x.get("items") or 0) for x in stats)
    sent = sum(int(x.get("sent") or 0) for x in stats)
    max_discount = max([int(x.get("max_disc") or 0) for x in stats] or [0])
    healthy = all(bool(x.get("session_healthy", True)) for x in stats)
    summary = ("🏁 انتهت جولة Amazon Now:\n"
               "• المنطقة: %s\n"
               "• المنتجات المفحوصة: %d\n• العروض المُرسلة: %d\n"
               "• أعلى خصم: %d%%\n• حالة الجلسة: %s"
               % (AREA_LABELS[area], checked, sent, max_discount,
                  "سليمة ✅" if healthy else "تحذير ⚠️"))
    token = (os.environ.get("NOW_TELEGRAM_TOKEN") or "").strip()
    owners = (os.environ.get("NOW_CHAT_ID") or "").strip()
    delivered = 0
    for chat_id in [x.strip() for x in owners.split(",") if x.strip()]:
        if chat_id.startswith("-100"):
            continue
        try:
            response = requests.post(
                "https://api.telegram.org/bot%s/sendMessage" % token,
                json={"chat_id": chat_id, "text": summary,
                      "disable_web_page_preview": True}, timeout=20)
            if response.status_code == 200 and (response.json() or {}).get("ok"):
                delivered += 1
        except Exception as exc:
            print("summary send failed for %s: %s" % (chat_id, exc))
    print("summary for %s: checked=%d sent=%d top=%d%% delivered=%d/%d"
          % (area, checked, sent, max_discount, delivered,
             len([x for x in owners.split(",") if x.strip()])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
