"""Append-only, hash-chained activity ledger shared by every module (table: platform_activity_log)."""
import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional

GENESIS = "GENESIS"
_CHAIN_LOCK = 7007007


def _plain(value: Any) -> Any:
    """Reduce to what JSONB returns, so a stored row re-hashes to the same digest."""
    return None if value is None else json.loads(json.dumps(value, default=str))


def _digest(prev_hash: str, row: dict) -> str:
    created = row["created_at"].astimezone(timezone.utc).isoformat(timespec="microseconds")
    payload = [
        prev_hash, row["module_key"], row["record_type"], row["record_id"], row["record_code"], row["actor"],
        row["action"], row["details"], row["before_state"], row["after_state"], created,
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def log_activity(
    cur, module_key: str, record_type: str, record_id: int, record_code: str, action: str,
    actor: str = "Analyst", details: str = "", before: Optional[dict] = None, after: Optional[dict] = None,
) -> None:
    """Append one entry inside the caller's transaction. The lock serialises writers so the chain cannot fork."""
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (_CHAIN_LOCK,))
    cur.execute("SELECT sha256_hash FROM platform_activity_log ORDER BY id DESC LIMIT 1")
    last = cur.fetchone()
    prev_hash = last["sha256_hash"] if last else GENESIS
    row = {
        "module_key": module_key, "record_type": record_type, "record_id": record_id,
        "record_code": record_code or "", "actor": actor or "Analyst", "action": action, "details": details or "",
        "before_state": _plain(before), "after_state": _plain(after), "created_at": datetime.now(timezone.utc),
    }
    cur.execute(
        """
        INSERT INTO platform_activity_log
            (module_key, record_type, record_id, record_code, actor, action, details,
             before_state, after_state, created_at, prev_hash, sha256_hash)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s)
        """,
        (
            row["module_key"], row["record_type"], row["record_id"], row["record_code"], row["actor"], row["action"],
            row["details"],
            None if row["before_state"] is None else json.dumps(row["before_state"]),
            None if row["after_state"] is None else json.dumps(row["after_state"]),
            row["created_at"], prev_hash, _digest(prev_hash, row),
        ),
    )


def verify_activity_chain(cur) -> dict:
    """Recompute every digest. One altered row breaks the chain for the whole ledger."""
    cur.execute("SELECT * FROM platform_activity_log ORDER BY id")
    prev_hash, broken, by_module = GENESIS, [], {}
    for row in cur.fetchall():
        by_module[row["module_key"]] = by_module.get(row["module_key"], 0) + 1
        if row["prev_hash"] != prev_hash or row["sha256_hash"] != _digest(row["prev_hash"], row):
            broken.append(row["id"])
        prev_hash = row["sha256_hash"]
    total = sum(by_module.values())
    return {
        "status": "BROKEN" if broken else ("VERIFIED" if total else "NO_ENTRIES"),
        "entries": total, "broken_ids": broken[:20], "by_module": by_module, "head_hash": prev_hash,
    }
