"""Execute one legacy Carrefour scan/report with the central local state store."""
import os
import sys
import time

from storage import get_store
import carrefour_radar as radar

STORE = get_store()
NAMESPACE = os.environ.get("RADAR_STATE_NAMESPACE", "carrefour")


def load_state():
    return STORE.get_namespace(NAMESPACE)


def save_state(state):
    cutoff = time.time() - radar.CACHE_TTL_DAYS * 86400
    cleaned = {k: v for k, v in state.items()
               if isinstance(v, dict) and float(v.get("ts", 0) or 0) > cutoff}
    STORE.replace_namespace(NAMESPACE, cleaned)


radar.load_state = load_state
radar.save_state = save_state

_original_send_item = radar.send_item

def send_item_with_checkpoint(item, state, round_id, sent_here, send_stats):
    before = len(send_stats.get("sent", []))
    _original_send_item(item, state, round_id, sent_here, send_stats)
    sent = send_stats.get("sent", [])
    if len(sent) > before:
        rec = sent[-1]
        pid = str(rec.get("id") or item.get("id"))
        state[pid] = {"discount": rec.get("discount"), "price": rec.get("price"), "ts": time.time()}
        save_state(state)

radar.send_item = send_item_with_checkpoint

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "scan"
    if mode == "report":
        radar.report_main()
    else:
        radar.scan_main()
