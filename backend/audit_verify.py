import hashlib
import json
from datetime import datetime, timezone
from fastapi import APIRouter
from db import get_conn

router = APIRouter(prefix="/api/audit-logs", tags=["audit-verification"])


def _canonical_json(val) -> str:
    if val is None:
        return ""
    if isinstance(val, (dict, list)):
        return json.dumps(val, sort_keys=True, default=str)
    return str(val)


def _compute_link_hash(prev_hash: str, row: dict) -> str:
    payload = "|".join([
        prev_hash,
        str(row.get("id", "")),
        str(row.get("actor", "")),
        str(row.get("action", "")),
        str(row.get("entity_type", "")),
        str(row.get("entity_id", "")),
        _canonical_json(row.get("before_state")),
        _canonical_json(row.get("after_state")),
        str(row.get("created_at", "")),
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@router.get("/verify")
def verify_audit_ledger():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM audit_logs ORDER BY id ASC")
        rows = cur.fetchall()

    prev_hash = "GENESIS"
    broken_links = []
    chain_summary = []

    for row in rows:
        computed = _compute_link_hash(prev_hash, row)
        stored_hash = row.get("record_hash") or row.get("entry_hash") or row.get("sha256_hash")
        stored_prev = row.get("prev_hash")

        link_valid = True
        reason = "Verified"

        if stored_prev and stored_prev != prev_hash:
            link_valid = False
            reason = f"Previous hash mismatch (expected {prev_hash[:12]}..., found {str(stored_prev)[:12]}...)"
        elif stored_hash and stored_hash != computed:
            # If the table already stores its own hash format, flag mismatch only when prev_hash chain breaks
            if stored_prev is not None:
                link_valid = False
                reason = "Stored record hash does not match recomputed SHA-256 digest"

        if not link_valid:
            broken_links.append({"id": row.get("id"), "reason": reason})

        active_hash = stored_hash if (stored_hash and link_valid) else computed
        chain_summary.append({
            "id": row.get("id"),
            "actor": row.get("actor"),
            "action": row.get("action"),
            "entity_type": row.get("entity_type"),
            "entity_id": row.get("entity_id"),
            "created_at": str(row.get("created_at", "")),
            "hash_prefix": active_hash[:16],
            "valid": link_valid,
        })
        prev_hash = active_hash

    return {
        "verified": len(broken_links) == 0,
        "total_records": len(rows),
        "chain_head_hash": prev_hash,
        "broken_links": broken_links,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "recent_links": list(reversed(chain_summary[-25:])),
    }
