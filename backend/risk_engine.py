"""Keeps risk_register_items in step with every module.

The source record owns what the risk *is* (title, impact, drivers, compliance refs). The analyst owns what is
*done* about it (treatment, owner, controls, exception, mitigation status), and sync never overwrites that.
"""
import json
import logging
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Optional

from fastapi import HTTPException

from activity import log_activity
from compliance import add_mappings, crosswalk_refs, load_mappings, short_name
from db import get_conn
from module_registry import (
    LEVELS, RADAR_DAYS, TYPES, Condition, RecordType, fetch_rows, inherent_from, residual_from, score, _overdue,
)
from platform_utils import next_ticket_code

log = logging.getLogger("risk_engine")
SYNC_ACTOR = "Risk Sync"
SWEEP_SECONDS = 60
_SWEEP_LOCK = 7007008
_last_sweep = 0.0
_sweep_guard = threading.Lock()


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _refs(mappings: Iterable[dict]) -> list[dict]:
    return [{"standard_id": m["standard_id"], "control_ref": m["control_ref"]} for m in mappings]


# ---------- Upsert ----------

def _upsert(
    cur, module: str, record_type: str, record_id: int, code: str, title: str, conditions: list[Condition],
    refs: list[dict], asset_id: Optional[int] = None, vendor_id: Optional[int] = None,
    controls: str = "", effectiveness: str = "None", push_controls: bool = False, exception: Optional[dict] = None,
    source_key: str = "",
) -> Optional[dict]:
    """Create, update, close or reopen the one register row for this source record."""
    cur.execute(
        """
        SELECT * FROM risk_register_items
        WHERE source_module = %s AND source_record_type = %s AND source_record_id = %s FOR UPDATE
        """,
        (module, record_type, record_id),
    )
    existing = cur.fetchone()

    if not conditions:
        if existing and (existing["source_active"] or existing["status"] != "Closed"):
            _close(cur, existing, "Source condition resolved")
        return None

    lead = max(conditions, key=lambda c: LEVELS.index(c.inherent))
    owned = {
        "title": f"{title}: {lead.message}"[:500],
        "source_code": code or "", "source_key": source_key,
        "severity": lead.impact, "likelihood": lead.likelihood, "inherent_risk": lead.inherent,
        "risk_drivers": [{"rule": c.rule, "message": c.message, "rating": c.inherent} for c in conditions],
        "compliance_refs": refs, "linked_asset_id": asset_id, "linked_vendor_id": vendor_id, "source_active": True,
    }

    if existing is None:
        state = {"status": "Open", "treatment": "Mitigate", "exception_expires_on": None, "owner": "Analyst",
                 "compensating_controls": controls or "", "control_effectiveness": effectiveness or "None",
                 "decision_source": "analyst"}
        if exception:
            state.update(exception, decision_source="source")
        row = {**owned, **state}
        row["residual_risk"] = residual_from(row["inherent_risk"], row["compensating_controls"], row["control_effectiveness"])
        row.update(risk_code=next_ticket_code("RISK"), source_module=module, source_record_type=record_type, source_record_id=record_id)
        cols = list(row)
        values = [_json(v) if isinstance(v, list) else v for v in row.values()]
        cur.execute(
            f"""
            INSERT INTO risk_register_items ({', '.join(cols)}, last_synced_at)
            VALUES ({', '.join(['%s'] * len(cols))}, NOW())
            ON CONFLICT (source_module, source_record_type, source_record_id) WHERE source_record_id IS NOT NULL DO NOTHING
            RETURNING *
            """,
            values,
        )
        created = cur.fetchone()
        if created:
            log_activity(cur, "risk", "risk", created["id"], created["risk_code"], "RISK_INGESTED", SYNC_ACTOR,
                         f"From {code}: {lead.message}", None,
                         {"inherent_risk": created["inherent_risk"], "residual_risk": created["residual_risk"], "status": created["status"]})
        return created

    new = dict(owned)
    action = None
    if existing["status"] == "Closed":
        unexpired = existing["treatment"] == "Accept" and not _overdue(existing["exception_expires_on"])
        new.update(status="Accepted" if unexpired else "Open", closed_at=None)
        action = "RISK_REOPENED"
    if exception:
        new.update(exception, decision_source="source")
    elif existing["decision_source"] == "source":
        # The source module withdrew an exception it had granted, so its acceptance no longer stands.
        new.update(status="Open", treatment="Mitigate", exception_expires_on=None, compensating_controls="",
                   control_effectiveness="None", decision_source="analyst")
        action = "EXCEPTION_WITHDRAWN"
    if push_controls:
        new.update(compensating_controls=controls or "", control_effectiveness=effectiveness or "None")
    merged = {**existing, **new}
    new["residual_risk"] = residual_from(merged["inherent_risk"], merged["compensating_controls"], merged["control_effectiveness"])

    changed = {k: v for k, v in new.items() if _json(existing.get(k)) != _json(v)}
    if not changed:
        return existing
    updated = _write(cur, existing["id"], changed)
    tracked = [k for k in changed if k in ("status", "treatment", "inherent_risk", "residual_risk", "exception_expires_on",
                                           "compensating_controls", "control_effectiveness")]
    if action or tracked:
        log_activity(cur, "risk", "risk", existing["id"], existing["risk_code"], action or "RISK_UPDATED_FROM_SOURCE", SYNC_ACTOR,
                     f"From {code}: {lead.message}", {k: existing[k] for k in tracked}, {k: updated[k] for k in tracked})
    return updated


def _write(cur, risk_id: int, changes: dict) -> dict:
    sets = ", ".join(f"{k} = %s" for k in changes)
    values = [_json(v) if isinstance(v, list) else v for v in changes.values()]
    cur.execute(
        f"UPDATE risk_register_items SET {sets}, last_synced_at = NOW(), updated_at = NOW() WHERE id = %s RETURNING *",
        [*values, risk_id],
    )
    return cur.fetchone()


def _close(cur, risk: dict, reason: str) -> None:
    _write(cur, risk["id"], {"status": "Closed", "source_active": False, "closed_at": datetime.now().astimezone()})
    log_activity(cur, "risk", "risk", risk["id"], risk["risk_code"], "RISK_AUTO_CLOSED", SYNC_ACTOR,
                 f"{reason} ({risk['source_code']})", {"status": risk["status"]}, {"status": "Closed"})


# ---------- Per-record sync ----------

def sync_risk_from_module(cur, record_type: str, record_id: int, push_controls: bool = False) -> Optional[dict]:
    """Bring the register in line with one source record. Idempotent, and runs in the caller's transaction."""
    rt = TYPES[record_type]
    rows = fetch_rows(cur, rt, record_id)
    if not rows:
        return _close_missing(cur, rt, record_id)
    return _sync_row(cur, rt, rows[0], push_controls=push_controls)


def _sync_row(cur, rt: RecordType, row: dict, mappings: Optional[list[dict]] = None, push_controls: bool = False) -> Optional[dict]:
    conditions = rt.conditions(row, date.today())
    if conditions:
        added = add_mappings(cur, rt.module, rt.key, row["id"], [ref for c in conditions for ref in c.refs], "rule", SYNC_ACTOR)
        if mappings is None or added:
            mappings = load_mappings(cur, rt.key, row["id"]).get((rt.key, row["id"]), [])
    return _upsert(
        cur, rt.module, rt.key, row["id"], row["_code"], row["_title"], conditions, _refs(mappings or []),
        row.get("linked_asset_id"), row.get(rt.vendor_col) if rt.vendor_col else None,
        row["compensating_controls"], row["control_effectiveness"], push_controls,
    )


def _close_missing(cur, rt: RecordType, record_id: int) -> None:
    cur.execute(
        """
        SELECT * FROM risk_register_items
        WHERE source_module = %s AND source_record_type = %s AND source_record_id = %s AND (status <> 'Closed' OR source_active)
        """,
        (rt.module, rt.key, record_id),
    )
    for risk in cur.fetchall():
        _close(cur, risk, "Source record deleted")


# ---------- TPRA ----------

# Both assessment paths record a Gap when Ollama is unreachable. That is missing data, not a finding.
_EVAL_FAILED = "(f.ai_location LIKE 'Evaluation Error%%' AND f.overridden_at IS NULL)"

_LATEST = f"""
    SELECT DISTINCT ON (a.vendor_id) a.id, a.vendor_id
    FROM assessments a
    WHERE a.residual_risk <> 'Pending'
      AND EXISTS (SELECT 1 FROM findings f WHERE f.assessment_id = a.id AND NOT {_EVAL_FAILED})
    ORDER BY a.vendor_id, a.created_at DESC, a.id DESC
"""


def tpra_open_findings(cur, vendor_id: Optional[int] = None, severities: Iterable[str] = LEVELS) -> list[dict]:
    """Gap/Partial findings from each vendor's latest completed assessment."""
    cur.execute(
        f"""
        SELECT f.*, l.vendor_id, v.name AS vendor_name, v.lifecycle_status
        FROM findings f
        JOIN ({_LATEST}) l ON l.id = f.assessment_id
        JOIN vendors v ON v.id = l.vendor_id
        WHERE f.final_verdict IN ('Gap', 'Partial') AND NOT {_EVAL_FAILED}
          AND f.severity = ANY(%s) AND v.lifecycle_status <> 'Retired'
          AND (%s::int IS NULL OR v.id = %s)
        ORDER BY f.id
        """,
        (list(severities), vendor_id, vendor_id),
    )
    return cur.fetchall()


def sync_tpra(cur, vendor_id: Optional[int] = None) -> None:
    findings = tpra_open_findings(cur, vendor_id, ("High", "Critical"))
    active = {f["id"] for f in findings}
    cur.execute(
        """
        SELECT * FROM risk_register_items
        WHERE source_module = 'tpra' AND source_record_type = 'finding' AND (%s::int IS NULL OR linked_vendor_id = %s)
        ORDER BY id
        """,
        (vendor_id, vendor_id),
    )
    known = cur.fetchall()
    tracked = {r["source_record_id"] for r in known}
    # A reassessment creates new finding ids. Carry the existing risk, and its analyst decisions, over to the new finding.
    stale: dict[str, list[dict]] = {}
    for r in known:
        if r["source_record_id"] not in active:
            stale.setdefault(r["source_key"], []).append(r)
    moved = set()
    for f in findings:
        key = f"{f['vendor_id']}|{f['standard_id']}|{f['control_id']}"
        if f["id"] not in tracked and stale.get(key):
            risk = stale[key].pop()
            cur.execute("UPDATE risk_register_items SET source_record_id = %s WHERE id = %s", (f["id"], risk["id"]))
            moved.add(risk["id"])
        exception = None
        if f["exception_approved"] and not _overdue(f["exception_expires_at"]):
            exception = {"status": "Accepted", "treatment": "Accept", "owner": f["exception_owner"] or "Analyst",
                         "exception_expires_on": f["exception_expires_at"], "compensating_controls": f["compensating_control"] or ""}
        _upsert(
            cur, "tpra", "finding", f["id"], f"TPRA-F-{f['id']:04d}", f["vendor_name"],
            [Condition("TPRA_FINDING", f"{f['final_verdict']} on {short_name(f['standard_id'])} {f['control_id']} {f['control_title']}", f["severity"])],
            [{"standard_id": f["standard_id"], "control_ref": f["control_id"]}], vendor_id=f["vendor_id"],
            exception=exception, source_key=key,
        )
    for r in known:
        if r["source_record_id"] not in active and r["id"] not in moved and (r["source_active"] or r["status"] != "Closed"):
            _close(cur, r, "Finding resolved or superseded")

    cur.execute("SELECT * FROM vendors WHERE (%s::int IS NULL OR id = %s)", (vendor_id, vendor_id))
    vendors = cur.fetchall()
    for v in vendors:
        conditions = []
        if v["lifecycle_status"] != "Retired" and _overdue(v["next_review_date"]):
            impact = "High" if "Tier 1" in v["inherent_risk_tier"] else ("Medium" if "Tier 2" in v["inherent_risk_tier"] else "Low")
            conditions = [Condition("TPRA_REVIEW_OVERDUE", f"Vendor review is {(date.today() - v['next_review_date']).days} days overdue", impact)]
        _upsert(cur, "tpra", "vendor", v["id"], f"TPRA-V-{v['id']:04d}", v["name"], conditions, [], vendor_id=v["id"])
    cur.execute(
        """
        SELECT * FROM risk_register_items r
        WHERE source_module = 'tpra' AND source_record_type = 'vendor' AND (status <> 'Closed' OR source_active)
          AND NOT EXISTS (SELECT 1 FROM vendors v WHERE v.id = r.source_record_id)
        """
    )
    for r in cur.fetchall():
        _close(cur, r, "Vendor deleted")


def sync_tpra_safely(vendor_id: Optional[int] = None) -> None:
    """Hook for TPRA endpoints, called after they commit. A register problem must never fail a TPRA action."""
    try:
        with get_conn() as conn, conn.cursor() as cur:
            sync_tpra(cur, vendor_id)
            conn.commit()
    except Exception:
        log.exception("TPRA risk sync failed; the next sweep will retry")


# ---------- Sweep: conditions that change with the calendar ----------

def sweep(cur) -> dict:
    """Re-evaluate every source record and expire lapsed exceptions."""
    for rt in TYPES.values():
        if rt.key == "risk":
            continue
        rows = fetch_rows(cur, rt)
        mappings = load_mappings(cur, rt.key)
        for row in rows:
            _sync_row(cur, rt, row, mappings.get((rt.key, row["id"]), []))
        cur.execute(
            """
            SELECT source_record_id FROM risk_register_items
            WHERE source_module = %s AND source_record_type = %s AND (status <> 'Closed' OR source_active)
            """,
            (rt.module, rt.key),
        )
        present = {row["id"] for row in rows}
        for r in cur.fetchall():
            if r["source_record_id"] not in present:
                _close_missing(cur, rt, r["source_record_id"])
    sync_tpra(cur)

    cur.execute("SELECT * FROM risk_register_items WHERE status = 'Accepted' AND exception_expires_on < CURRENT_DATE")
    for risk in cur.fetchall():
        _write(cur, risk["id"], {"status": "Open", "treatment": "Mitigate"})
        log_activity(cur, "risk", "risk", risk["id"], risk["risk_code"], "EXCEPTION_EXPIRED", SYNC_ACTOR,
                     f"Exception expired on {risk['exception_expires_on']}", {"status": "Accepted", "treatment": risk["treatment"]},
                     {"status": "Open", "treatment": "Mitigate"})
    cur.execute("SELECT COUNT(*) FILTER (WHERE source_active) AS linked, COUNT(*) AS total FROM risk_register_items")
    return dict(cur.fetchone())


def run_sweep(force: bool = False) -> Optional[dict]:
    """Sweep at most once a minute unless forced. Returns None when it was skipped."""
    global _last_sweep
    with _sweep_guard:
        if not force and time.monotonic() - _last_sweep < SWEEP_SECONDS and _last_sweep:
            return None
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (_SWEEP_LOCK,))
            result = sweep(cur)
            conn.commit()
        _last_sweep = time.monotonic()
        return result


def sweep_safely() -> None:
    try:
        run_sweep()
    except Exception:
        log.exception("Risk sweep failed")


# ---------- Analyst edits to the register ----------

def update_risk(cur, risk_id: int, changes: dict, actor: str = "Analyst") -> dict:
    cur.execute("SELECT * FROM risk_register_items WHERE id = %s FOR UPDATE", (risk_id,))
    before = cur.fetchone()
    if not before:
        raise HTTPException(status_code=404, detail="Risk item not found")
    changes = {k: v for k, v in changes.items() if _json(before.get(k)) != _json(v)}
    linked = before["source_record_id"] is not None

    if linked and set(changes) & {"title", "severity", "likelihood", "linked_asset_id", "linked_vendor_id"}:
        raise HTTPException(status_code=409, detail=f"These fields come from {before['source_code']}. Edit the source record instead.")
    if linked and before["source_active"] and changes.get("status") == "Closed":
        raise HTTPException(
            status_code=409,
            detail=f"{before['source_code']} still meets the risk condition. Resolve it there, or accept the risk with an expiry date.",
        )
    if changes.get("status") == "Accepted" and "treatment" not in changes:
        changes["treatment"] = "Accept"
    elif changes.get("treatment") == "Accept" and "status" not in changes and before["status"] != "Closed":
        changes["status"] = "Accepted"
    elif "treatment" in changes and changes["treatment"] != "Accept" and "status" not in changes and before["status"] == "Accepted":
        changes["status"] = "Open"
    after = {**before, **changes}
    if after["status"] == "Accepted" and _overdue(after["exception_expires_on"]):
        raise HTTPException(status_code=400, detail="An accepted risk needs an exception expiry date that has not passed.")
    if "status" in changes:
        changes["closed_at"] = datetime.now().astimezone() if changes["status"] == "Closed" else None
    changes["inherent_risk"] = before["inherent_risk"] if linked else inherent_from(after["severity"], after["likelihood"])
    changes["residual_risk"] = residual_from(changes["inherent_risk"], after["compensating_controls"], after["control_effectiveness"])
    if set(changes) & {"status", "treatment", "compensating_controls", "control_effectiveness", "exception_expires_on"}:
        changes["decision_source"] = "analyst"

    row = _write(cur, risk_id, changes)
    diff = [k for k in changes if k not in ("decision_source", "closed_at") and _json(before.get(k)) != _json(row.get(k))]
    if diff:
        log_activity(cur, "risk", "risk", risk_id, row["risk_code"], "UPDATED", actor, "", {k: before[k] for k in diff}, {k: row[k] for k in diff})
    # Controls describe the source record too, so both places always show the same residual rating.
    source = TYPES.get(before["source_record_type"])
    if linked and source and set(diff) & {"compensating_controls", "control_effectiveness"}:
        cur.execute(
            f"UPDATE {source.table} SET compensating_controls = %s, control_effectiveness = %s, updated_at = NOW() WHERE id = %s",
            (row["compensating_controls"], row["control_effectiveness"], before["source_record_id"]),
        )
        log_activity(cur, source.module, source.key, before["source_record_id"], before["source_code"], "CONTROLS_UPDATED", actor,
                     f"Updated from {row['risk_code']}", None,
                     {"compensating_controls": row["compensating_controls"], "control_effectiveness": row["control_effectiveness"]})
    return row


# ---------- Rollups shared by the RISK and Admin dashboards ----------

OPEN_STATUSES = ("Open", "In Mitigation")


def compliance_gaps(cur) -> list[dict]:
    """A gap is a framework reference on an open risk, on a control that tested Fail/Partial, or on an open TPRA finding."""
    gaps: dict[tuple, dict] = {}

    def add(module: str, rtype: str, rid: int, std: str, ref: str, reason: str) -> None:
        gaps.setdefault((module, rtype, rid, std, ref), {"module": module, "standard_id": std, "control_ref": ref, "reason": reason})

    cur.execute("SELECT * FROM risk_register_items WHERE status = ANY(%s)", (list(OPEN_STATUSES),))
    for r in cur.fetchall():
        if r["source_module"] == "tpra" and r["source_record_type"] == "finding":
            continue  # counted from the findings below, which also cover Medium and Low
        rtype, rid = (r["source_record_type"], r["source_record_id"]) if r["source_record_id"] else ("risk", r["id"])
        for ref in r["compliance_refs"]:
            add(r["source_module"], rtype, rid, ref["standard_id"], ref["control_ref"], "Open risk")
    for f in tpra_open_findings(cur):
        if not f["exception_approved"] or _overdue(f["exception_expires_at"]):
            add("tpra", "finding", f["id"], f["standard_id"], f["control_id"], f"{f['final_verdict']} finding")
    for (rtype, rid), items in load_mappings(cur).items():
        for m in items:
            if any(x["test_status"] in ("Fail", "Partial") for x in m["crosswalk"]):
                add(TYPES[rtype].module, rtype, rid, m["standard_id"], m["control_ref"], "Mapped control failed testing")
    cur.execute("SELECT * FROM control_crosswalk WHERE test_status IN ('Fail', 'Partial')")
    for c in cur.fetchall():
        for std, ref in crosswalk_refs(c):
            add("pol", "control", c["id"], std, ref, f"Control tested {c['test_status']}")
    return list(gaps.values())


def radar(cur) -> list[dict]:
    """Every deadline that is overdue or due within 90 days, across all modules."""
    today, cutoff = date.today(), date.today() + timedelta(days=RADAR_DAYS)
    items = []

    def add(module: str, rtype: str, rid: int, code: str, title: str, label: str, due: Optional[date]) -> None:
        if due and due <= cutoff:
            items.append({"module": module, "record_type": rtype, "record_id": rid, "code": code, "title": title,
                          "label": label, "due_date": due, "days_left": (due - today).days})

    for rt in TYPES.values():
        if rt.due_col:
            for row in fetch_rows(cur, rt):
                add(rt.module, rt.key, row["id"], row["_code"], row["_title"], rt.due_label, rt.due(row))
    for f in tpra_open_findings(cur):
        if not f["exception_approved"]:
            add("tpra", "vendor", f["vendor_id"], f"TPRA-F-{f['id']:04d}", f"{f['vendor_name']}: {f['control_id']} {f['control_title']}", "Remediation SLA", f["target_fix_date"])
    cur.execute("SELECT * FROM vendors WHERE lifecycle_status <> 'Retired' AND next_review_date <= %s", (cutoff,))
    for v in cur.fetchall():
        add("tpra", "vendor", v["id"], f"TPRA-V-{v['id']:04d}", v["name"], "Vendor review", v["next_review_date"])
    cur.execute("SELECT * FROM evidence_vault_files WHERE expiration_date <= %s", (cutoff,))
    for e in cur.fetchall():
        add("tpra", "vendor", e["vendor_id"], "Vault file", e["original_filename"], "Evidence expiry", e["expiration_date"])
    cur.execute("SELECT * FROM module_evidence WHERE expiration_date <= %s", (cutoff,))
    for e in cur.fetchall():
        add(e["module_key"], e["record_type"], e["record_id"], "Vault file", e["original_filename"], "Evidence expiry", e["expiration_date"])
    return sorted(items, key=lambda i: i["due_date"])
