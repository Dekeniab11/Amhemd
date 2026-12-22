"""Local, GitHub-free round claim helper used by Carrefour."""
import time
from storage import get_store


def claim_item(bot, round_id, item_key, ttl_hours=6):
    store = get_store()
    key = f"{round_id}:{item_key}"
    ok, _ = store.claim_once(f"{bot}:round-claims", key, {"claimed_at": time.time()}, int(ttl_hours * 3600))
    return ok
