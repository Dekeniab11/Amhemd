"""Small JSON-backed state adapter for radar product IDs.

The interface is intentionally storage-agnostic so a durable backend can replace
LocalJSONStore without changing scraper logic. Local JSON is ephemeral on Render
Free and is for local/test runs only until a durable backend is approved.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows local tests
    fcntl = None

_LOCK = threading.RLock()


class LocalJSONStore:
    """One atomic JSON object keyed by ``namespace:product_id``."""

    def __init__(self, path: str | None = None):
        self.path = Path(path or os.environ.get("RADAR_STATE_PATH", "./data/radar-state.json"))
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")

    def _read_unlocked(self) -> dict[str, Any]:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"version": 1, "items": {}}
        if not isinstance(value, dict) or value.get("version") != 1 or not isinstance(value.get("items"), dict):
            raise RuntimeError("radar state file has an unsupported or corrupt format")
        return value

    def _write_unlocked(self, value: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=self.path.name + ".", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(value, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        finally:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass

    def _transaction(self, fn):
        with _LOCK:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.lock_path, "a+", encoding="utf-8") as lock:
                if fcntl:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
                try:
                    value = self._read_unlocked()
                    result, changed = fn(value)
                    if changed:
                        self._write_unlocked(value)
                    return result
                finally:
                    if fcntl:
                        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _key(namespace: str, product_id: str) -> str:
        if not namespace or not product_id:
            raise ValueError("namespace and product_id are required")
        return f"{namespace}:{product_id}"

    def get(self, namespace: str, product_id: str, default=None):
        key = self._key(namespace, product_id)
        return self._transaction(lambda doc: (doc["items"].get(key, default), False))

    def set(self, namespace: str, product_id: str, value: Any) -> None:
        key = self._key(namespace, product_id)
        self._transaction(lambda doc: (None, doc["items"].__setitem__(key, value) is None))

    def get_namespace(self, namespace: str) -> dict[str, Any]:
        prefix = namespace + ":"
        return self._transaction(lambda doc: ({k[len(prefix):]: v for k, v in doc["items"].items() if k.startswith(prefix)}, False))

    def replace_namespace(self, namespace: str, mapping: dict[str, Any]) -> None:
        prefix = namespace + ":"
        def change(doc):
            items = doc["items"]
            for key in [k for k in items if k.startswith(prefix)]:
                del items[key]
            for product_id, value in mapping.items():
                items[self._key(namespace, str(product_id))] = value
            return None, True
        self._transaction(change)

    def claim_once(self, namespace: str, product_id: str, record: dict[str, Any], ttl_seconds: int = 1800) -> tuple[bool, dict[str, Any]]:
        key = self._key(namespace, product_id)
        now = time.time()
        def change(doc):
            items = doc["items"]
            prefix = namespace + ":"
            pruned = False
            for old_key in [k for k, value in items.items()
                            if k.startswith(prefix) and value.get("status") == "pending"
                            and now - float(value.get("claimed_at", 0) or 0) >= ttl_seconds]:
                del items[old_key]
                pruned = True
            old = items.get(key)
            if old and old.get("status") == "sent":
                return (False, old), pruned
            if old and old.get("status") == "pending" and now - float(old.get("claimed_at", 0)) < ttl_seconds:
                return (False, old), pruned
            fresh = dict(record, status="pending", claimed_at=now)
            items[key] = fresh
            return (True, fresh), True
        return self._transaction(change)

    def update_claim(self, namespace: str, product_id: str, updates: dict[str, Any]) -> bool:
        key = self._key(namespace, product_id)
        def change(doc):
            old = doc["items"].get(key)
            if not old:
                return False, False
            old = dict(old)
            old.update(updates)
            doc["items"][key] = old
            return True, True
        return self._transaction(change)

    def delete(self, namespace: str, product_id: str) -> bool:
        key = self._key(namespace, product_id)
        def change(doc):
            existed = key in doc["items"]
            doc["items"].pop(key, None)
            return existed, existed
        return self._transaction(change)


_STORE = LocalJSONStore()

def get_store() -> LocalJSONStore:
    return _STORE
