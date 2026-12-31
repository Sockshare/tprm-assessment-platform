"""Shared workspace API: one implementation of dashboards, record detail, tagging, evidence and history for all modules."""
import hashlib
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field as PField

from activity import log_activity
from compliance import PRIMARY_STANDARDS, MappingIn, add_mappings, load_mappings, resolve, short_name, standard_from_label
from db import get_conn
from engine import load_standards_catalog
from module_registry import EFFECTIVENESS, LEVELS, TYPES, RecordType, fetch_rows, module_types, score
from platform_utils import BASE_DIR, VAULT_DIR, ingest_binary_document, next_ticket_code
from risk_engine import _json, _refs, radar, sweep_safely, sync_risk_from_module, update_risk

router = APIRouter(prefix="/api/workspace", tags=["workspace"])

MAX_EVIDENCE_BYTES = 50 * 1024 * 1024
CONTROL_FIELDS = ("compensating_controls", "control_effectiveness")


# ---------- Write hooks used by every module's own endpoints ----------

def get_row(cur, record_type: str, record_id: int) -> dict:
    rows = fetch_rows(cur, _type(record_type), record_id)
    if not rows:
        raise HTTPException(status_code=404, detail=f"{TYPES[record_type].label} not found")
    return rows[0]


def _editable(rt: RecordType, row: dict) -> dict:
    names = [f.name for f in rt.fields] + list(CONTROL_FIELDS) + ([rt.status_col] if rt.status_col else [])
    return {n: row.get(n) for n in names}


def record_created(cur, record_type: str, record_id: int, mappings: Optional[list[MappingIn]] = None, actor: str = "Analyst") -> None:
    """Tag, log and risk-sync a new record inside the caller's transaction."""
    rt, row = TYPES[record_type], get_row(cur, record_type, record_id)
    pairs = [resolve(m.standard_id, m.control_ref) for m in mappings or []]
    if rt.label_frameworks:
        labels = row[rt.label_frameworks] or []
        tagged = {std for std, _ in pairs}
        for label in [labels] if isinstance(labels, str) else labels:
            std = standard_from_label(label)
            if std and std not in tagged:
                pairs.append((std, ""))
    if record_type == "evidence_request":
        parent = get_row(cur, "audit", row["audit_id"])
        try:
            pairs.append(resolve(parent["framework"], row["control_ref"]))
        except HTTPException:
            pass  # the auditor's own reference, not a library control
    add_mappings(cur, rt.module, rt.key, record_id, pairs, "analyst", actor)
    log_activity(cur, rt.module, rt.key, record_id, row["_code"], "CREATED", actor, row["_title"], None, _editable(rt, row))
    _resync(cur, rt, record_id)


def record_updated(cur, record_type: str, record_id: int, before: dict, actor: str = "Analyst", action: str = "UPDATED") -> None:
    rt, row = TYPES[record_type], get_row(cur, record_type, record_id)
    old, new = _editable(rt, before), _editable(rt, row)
    diff = [k for k in new if _json(old.get(k)) != _json(new[k])]
    if diff:
        log_activity(cur, rt.module, rt.key, record_id, row["_code"], action, actor, "",
                     {k: old.get(k) for k in diff}, {k: new[k] for k in diff})
    _resync(cur, rt, record_id, push_controls=bool(set(diff) & set(CONTROL_FIELDS)))


def record_deleted(cur, record_type: str, record_id: int, before: dict, actor: str = "Analyst") -> None:
    """Call after the DELETE. Evidence rows and tags go; the vaulted file and the history stay."""
    rt = TYPES[record_type]
    cur.execute("DELETE FROM compliance_mappings WHERE record_type = %s AND record_id = %s", (record_type, record_id))
    cur.execute("DELETE FROM module_evidence WHERE record_type = %s AND record_id = %s", (record_type, record_id))
    log_activity(cur, rt.module, rt.key, record_id, before["_code"], "DELETED", actor, before["_title"], _editable(rt, before), None)
    _resync(cur, rt, record_id)


def _resync(cur, rt: RecordType, record_id: int, push_controls: bool = False) -> None:
    if rt.key == "risk":
        refs = _refs(load_mappings(cur, "risk", record_id).get(("risk", record_id), []))
        cur.execute("UPDATE risk_register_items SET compliance_refs = %s WHERE id = %s AND source_record_id IS NULL", (_json(refs), record_id))
        return
    sync_risk_from_module(cur, rt.key, record_id, push_controls)
    if rt.parent:
        cur.execute(f"SELECT {rt.parent[1]} AS pid FROM {rt.table} WHERE id = %s", (record_id,))
        parent = cur.fetchone()
        if parent:
            sync_risk_from_module(cur, rt.parent[0], parent["pid"])


# ---------- Helpers ----------

def _type(record_type: str) -> RecordType:
    rt = TYPES.get(record_type)
    if not rt:
        raise HTTPException(status_code=404, detail=f"Unknown record type: {record_type}")
    return rt


def _module(module_key: str, children: bool = False) -> list[RecordType]:
    types = module_types(module_key.lower(), children)
    if not types:
        raise HTTPException(status_code=404, detail=f"No workspace for module: {module_key}")
    return types


def _linked_risks(cur, record_type: Optional[str] = None, record_id: Optional[int] = None) -> dict[tuple[str, int], dict]:
    cur.execute(
        """
        SELECT id, risk_code, status, treatment, inherent_risk, residual_risk, source_record_type, source_record_id, exception_expires_on
        FROM risk_register_items
        WHERE source_record_id IS NOT NULL AND (%s::text IS NULL OR source_record_type = %s) AND (%s::int IS NULL OR source_record_id = %s)
        """,
        (record_type, record_type, record_id, record_id),
    )
    return {(r["source_record_type"], r["source_record_id"]): r for r in cur.fetchall()}


def _evidence_counts(cur, record_type: str) -> dict[int, int]:
    cur.execute("SELECT record_id, COUNT(*) AS n FROM module_evidence WHERE record_type = %s GROUP BY record_id", (record_type,))
    return {r["record_id"]: r["n"] for r in cur.fetchall()}


def _view(rt: RecordType, row: dict, mappings: list[dict], evidence: int, risk: Optional[dict]) -> dict:
    rating = score(rt, row)
    due = rt.due(row)
    refs = mappings
    if rt.key == "risk" and row["source_record_id"] is not None:
        refs = [{"id": None, "standard_id": r["standard_id"], "standard_name": short_name(r["standard_id"]),
                 "control_ref": r["control_ref"], "origin": "source", "crosswalk": []} for r in row["compliance_refs"]]
    data = {k: v for k, v in row.items() if not k.startswith("_") and k != "extracted_text"}
    return {
        "module": rt.module, "record_type": rt.key, "id": row["id"], "code": row["_code"], "title": row["_title"],
        "status": row.get(rt.status_col) if rt.status_col else None, "is_open": not rt.is_closed(row),
        "inherent_risk": rating["inherent_risk"], "residual_risk": rating["residual_risk"],
        "risk_drivers": row["risk_drivers"] if rt.key == "risk" else
        [{"rule": c.rule, "message": c.message, "rating": c.inherent} for c in rating["conditions"]],
        "due_date": due, "days_left": (due - date.today()).days if due else None, "due_label": rt.due_label,
        "mappings": refs, "evidence_count": evidence, "linked_risk": risk, "data": data,
    }


def _views(cur, rt: RecordType, rows: list[dict]) -> list[dict]:
    mappings, evidence, risks = load_mappings(cur, rt.key), _evidence_counts(cur, rt.key), _linked_risks(cur, rt.key)
    return [_view(rt, r, mappings.get((rt.key, r["id"]), []), evidence.get(r["id"], 0), risks.get((rt.key, r["id"]))) for r in rows]


# ---------- Reference data ----------

@router.get("/frameworks")
def list_frameworks():
    catalog = load_standards_catalog()
    order = PRIMARY_STANDARDS + [s for s in catalog if s not in PRIMARY_STANDARDS]
    return {"frameworks": [
        {"standard_id": s, "name": short_name(s), "full_name": catalog[s]["name"], "control_count": len(catalog[s]["controls"]),
         "primary": s in PRIMARY_STANDARDS} for s in order if s in catalog]}


@router.get("/controls")
def search_controls(standard_id: str, q: str = "", limit: int = Query(default=30, le=100)):
    std, _ = resolve(standard_id)
    needle = q.strip().lower()
    hits = [c for c in load_standards_catalog()[std]["controls"] if needle in f"{c['control_id']} {c['title']}".lower()]
    hits.sort(key=lambda c: not c["control_id"].lower().startswith(needle))
    return {"controls": [{"control_id": c["control_id"], "title": c["title"]} for c in hits[:limit]]}


@router.get("/options")
def form_options():
    """Choices for the asset, vendor and policy pickers."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, asset_code || ' ' || name AS label FROM assets_cmdb WHERE status <> 'Retired' ORDER BY name")
        assets = cur.fetchall()
        cur.execute("SELECT id, name AS label FROM vendors ORDER BY name")
        vendors = cur.fetchall()
        cur.execute("SELECT id, policy_code || ' ' || title AS label FROM policy_documents ORDER BY title")
        policies = cur.fetchall()
    return {"asset": assets, "vendor": vendors, "policy": policies}


@router.get("/{module_key}/schema")
def get_schema(module_key: str):
    return {"types": [
        {
            "key": t.key, "label": t.label, "statuses": t.statuses, "status_field": t.status_col, "create_path": t.create_path,
            "parent": t.parent[0] if t.parent else None, "columns": [{"key": k, "label": lb} for k, lb in t.columns],
            "fields": [f.as_json() for f in t.fields], "due_label": t.due_label,
        } for t in _module(module_key, children=True)],
        "levels": LEVELS[::-1], "effectiveness": EFFECTIVENESS}


# ---------- Dashboards and lists ----------

@router.get("/{module_key}/summary")
def get_summary(module_key: str):
    sweep_safely()
    types, today = _module(module_key), date.today()
    kpis = Counter()
    residual, inherent, statuses, frameworks = Counter(), Counter(), Counter(), Counter()
    signals = []
    with get_conn() as conn, conn.cursor() as cur:
        for rt in types:
            rows = fetch_rows(cur, rt)
            for v in _views(cur, rt, rows):
                kpis["total"] += 1
                kpis["mapped"] += bool(v["mappings"])
                statuses[v["status"] or "Active"] += 1
                for std in {m["standard_id"] for m in v["mappings"]}:
                    frameworks[std] += 1
                if v["is_open"]:
                    kpis["open"] += 1
                    kpis["high_critical"] += v["residual_risk"] in ("High", "Critical")
                    residual[v["residual_risk"]] += 1
                    inherent[v["inherent_risk"]] += 1
            signals += [{"label": lb, "value": sum(bool(test(r, today)) for r in rows)} for lb, test in rt.signals]
        deadlines = [d for d in radar(cur) if d["module"] == module_key.lower()]
        cur.execute("SELECT COUNT(*) AS n FROM module_evidence WHERE module_key = %s", (module_key.lower(),))
        evidence = cur.fetchone()["n"]
    return {
        "module": module_key.lower(),
        "kpis": {
            "total": kpis["total"], "open": kpis["open"], "high_critical": kpis["high_critical"],
            "overdue": sum(d["days_left"] < 0 for d in deadlines), "due_90d": sum(d["days_left"] >= 0 for d in deadlines),
            "coverage_pct": round(100 * kpis["mapped"] / kpis["total"]) if kpis["total"] else None,
            "mapped": kpis["mapped"], "evidence_files": evidence,
        },
        "signals": signals,
        "by_residual": {lv: residual[lv] for lv in LEVELS[::-1]}, "by_inherent": {lv: inherent[lv] for lv in LEVELS[::-1]},
        "by_status": dict(statuses),
        "by_framework": [{"standard_id": s, "name": short_name(s), "count": n} for s, n in frameworks.most_common()],
        "deadlines": deadlines[:12],
    }


@router.get("/{module_key}/records")
def list_records(
    module_key: str, record_type: Optional[str] = None, parent_id: Optional[int] = None, q: str = "",
    status: str = "", risk: str = "", framework: str = "", source_module: str = "",
):
    types = _module(module_key, children=True)
    types = [t for t in types if t.key == record_type] if record_type else [t for t in types if not t.parent]
    if not types:
        raise HTTPException(status_code=404, detail=f"{module_key} has no record type '{record_type}'")
    needle, out = q.strip().lower(), []
    with get_conn() as conn, conn.cursor() as cur:
        for rt in types:
            for v in _views(cur, rt, fetch_rows(cur, rt, parent_id=parent_id)):
                if status and v["status"] != status:
                    continue
                if risk and v["residual_risk"] != risk:
                    continue
                if framework and all(m["standard_id"] != framework for m in v["mappings"]):
                    continue
                if source_module and v["data"].get("source_module") != source_module:
                    continue
                text = [v["code"], v["title"], *(str(x) for x in v["data"].values() if isinstance(x, (str, list)))]
                if needle and needle not in " ".join(text + [m["control_ref"] for m in v["mappings"]]).lower():
                    continue
                out.append(v)
    out.sort(key=lambda v: (not v["is_open"], -LEVELS.index(v["residual_risk"]), v["due_date"] or date.max, -v["id"]))
    return {"total": len(out), "records": out}


# ---------- Record detail ----------

@router.get("/records/{record_type}/{record_id}")
def get_record(record_type: str, record_id: int):
    rt = _type(record_type)
    with get_conn() as conn, conn.cursor() as cur:
        row = get_row(cur, record_type, record_id)
        cur.execute("SELECT * FROM module_evidence WHERE record_type = %s AND record_id = %s ORDER BY uploaded_at DESC", (record_type, record_id))
        evidence = cur.fetchall()
        view = _view(rt, row, load_mappings(cur, record_type, record_id).get((record_type, record_id), []), len(evidence),
                     _linked_risks(cur, record_type, record_id).get((record_type, record_id)))
        cur.execute("SELECT * FROM global_notes WHERE entity_type = %s AND entity_id = %s ORDER BY pinned DESC, created_at DESC", (record_type, record_id))
        notes = cur.fetchall()
        cur.execute(
            "SELECT id, actor, action, details, before_state, after_state, sha256_hash, created_at FROM platform_activity_log "
            "WHERE record_type = %s AND record_id = %s ORDER BY id DESC LIMIT 100", (record_type, record_id))
        activity = cur.fetchall()
        extra: dict[str, Any] = {}
        if record_type == "request":
            cur.execute("SELECT * FROM request_activity_log WHERE request_id = %s ORDER BY id DESC", (record_id,))
            extra["request_log"] = cur.fetchall()
        if record_type == "asset":
            cur.execute(
                """
                SELECT r.id, r.relationship_type, r.notes, r.parent_asset_id = %(id)s AS outgoing, o.id AS asset_id,
                       o.asset_code, o.name, o.criticality_tier
                FROM asset_relationships r
                JOIN assets_cmdb o ON o.id = CASE WHEN r.parent_asset_id = %(id)s THEN r.child_asset_id ELSE r.parent_asset_id END
                WHERE %(id)s IN (r.parent_asset_id, r.child_asset_id) ORDER BY r.id DESC
                """, {"id": record_id})
            extra["relationships"] = cur.fetchall()
            used_by = []
            for other in TYPES.values():
                if other.has_asset:
                    cur.execute(f"{other.select()} WHERE t.linked_asset_id = %s ORDER BY t.id DESC LIMIT 25", (record_id,))
                    used_by += [{"module": other.module, "record_type": other.key, "id": r["id"], "code": r["_code"],
                                 "title": r["_title"], "residual_risk": score(other, r)["residual_risk"]} for r in cur.fetchall()]
            extra["used_by"] = used_by
        if rt.vendor_col and row.get(rt.vendor_col):
            cur.execute("SELECT id, name, inherent_risk_tier FROM vendors WHERE id = %s", (row[rt.vendor_col],))
            extra["vendor"] = cur.fetchone()
    return {**view, "evidence": evidence, "notes": notes, "activity": activity, **extra}


class RecordPatch(BaseModel):
    changes: dict[str, Any]
    actor: str = "Analyst"


def _coerce(f_kind: str, name: str, value: Any, options: Optional[list], required: bool) -> Any:
    if f_kind in ("date", "int", "number", "asset", "vendor", "policy") and value in ("", None):
        if required or name in ("rto_hours", "rpo_hours"):
            raise HTTPException(status_code=400, detail=f"{name} is required")
        return None
    try:
        if f_kind == "date":
            return date.fromisoformat(str(value)[:10])
        if f_kind == "number":
            number = Decimal(str(value))
            if not number.is_finite() or number < 0:
                raise ValueError
            return number
        if f_kind in ("int", "asset", "vendor", "policy"):
            number = int(value)
            if number < 0:
                raise ValueError
            return number
    except (ValueError, InvalidOperation):
        raise HTTPException(status_code=400, detail=f"Invalid value for {name}: {value}")
    if f_kind == "bool":
        if not isinstance(value, bool):
            raise HTTPException(status_code=400, detail=f"{name} must be true or false")
        return value
    if f_kind in ("multi", "tags"):
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise HTTPException(status_code=400, detail=f"{name} must be a list of text values")
        return [x.strip() for x in value if x.strip()]
    text = str(value if value is not None else "").strip()
    if required and not text:
        raise HTTPException(status_code=400, detail=f"{name} is required")
    if options and text not in options:
        raise HTTPException(status_code=400, detail=f"Invalid {name} '{text}'. Allowed: {options}")
    return text


@router.patch("/records/{record_type}/{record_id}")
def patch_record(record_type: str, record_id: int, body: RecordPatch):
    rt = _type(record_type)
    allowed = {f.name: (f.kind, f.options, f.required) for f in rt.fields if f.edit}
    allowed["compensating_controls"] = ("textarea", None, False)
    allowed["control_effectiveness"] = ("select", EFFECTIVENESS, False)
    if rt.status_col:
        allowed[rt.status_col] = ("select", rt.statuses, False)
    unknown = set(body.changes) - set(allowed)
    if unknown or not body.changes:
        raise HTTPException(status_code=400, detail=f"Cannot edit: {', '.join(sorted(unknown)) or 'nothing supplied'}")
    changes = {}
    for name, value in body.changes.items():
        kind, options, required = allowed[name]
        changes[name] = _coerce(kind, name, value, options, required)

    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, record_type, record_id)
        if rt.key == "risk":
            update_risk(cur, record_id, changes, body.actor)
        else:
            if rt.key == "firewall":
                from internal_ops_ext import _evaluate_firewall_rule
                merged = {**before, **changes}
                changes["rule_check_status"] = _evaluate_firewall_rule(merged["source_cidr"], merged["dest_cidr"], merged["port"])
            sets = ", ".join(f"{k} = %s" for k in changes)
            cur.execute(f"UPDATE {rt.table} SET {sets}, updated_at = NOW() WHERE id = %s", [*changes.values(), record_id])
            if rt.key == "request" and changes.get("state", before["state"]) != before["state"]:
                cur.execute(
                    "INSERT INTO request_activity_log (request_id, actor, action, details) VALUES (%s, %s, 'STATE_CHANGE', %s)",
                    (record_id, body.actor, f"{before['state']} -> {changes['state']}"))
            record_updated(cur, record_type, record_id, before, body.actor)
        conn.commit()
    return get_record(record_type, record_id)


class CommentIn(BaseModel):
    details: str = PField(min_length=1)
    actor: str = "Analyst"


@router.post("/records/{record_type}/{record_id}/comments")
def add_comment(record_type: str, record_id: int, body: CommentIn):
    with get_conn() as conn, conn.cursor() as cur:
        row = get_row(cur, record_type, record_id)
        log_activity(cur, TYPES[record_type].module, record_type, record_id, row["_code"], "COMMENT", body.actor, body.details.strip())
        conn.commit()
    return get_record(record_type, record_id)


class LinkedNoteIn(BaseModel):
    title: str = PField(min_length=1)
    body: str = PField(min_length=1)
    category: str = "General"


@router.post("/records/{record_type}/{record_id}/notes")
def add_linked_note(record_type: str, record_id: int, body: LinkedNoteIn):
    code = next_ticket_code("NOTE")
    with get_conn() as conn, conn.cursor() as cur:
        row = get_row(cur, record_type, record_id)
        cur.execute(
            "INSERT INTO global_notes (note_code, title, body, category, entity_type, entity_id) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (code, body.title.strip(), body.body.strip(), body.category, record_type, record_id))
        record_created(cur, "note", cur.fetchone()["id"])
        log_activity(cur, TYPES[record_type].module, record_type, record_id, row["_code"], "NOTE_LINKED", details=f"{code}: {body.title.strip()}")
        conn.commit()
    return get_record(record_type, record_id)


# ---------- Compliance mappings ----------

@router.post("/records/{record_type}/{record_id}/mappings")
def add_mapping(record_type: str, record_id: int, body: MappingIn):
    rt, pair = _type(record_type), resolve(body.standard_id, body.control_ref)
    with get_conn() as conn, conn.cursor() as cur:
        row = get_row(cur, record_type, record_id)
        if record_type == "risk" and row["source_record_id"] is not None:
            raise HTTPException(status_code=409, detail=f"Framework tags come from {row['source_code']}. Tag the source record instead.")
        if add_mappings(cur, rt.module, record_type, record_id, [pair]):
            log_activity(cur, rt.module, record_type, record_id, row["_code"], "COMPLIANCE_MAPPED", details=f"{short_name(pair[0])} {pair[1]}".strip())
            _resync(cur, rt, record_id)
        conn.commit()
    return get_record(record_type, record_id)


@router.delete("/records/{record_type}/{record_id}/mappings/{mapping_id}")
def remove_mapping(record_type: str, record_id: int, mapping_id: int):
    rt = _type(record_type)
    with get_conn() as conn, conn.cursor() as cur:
        row = get_row(cur, record_type, record_id)
        cur.execute("DELETE FROM compliance_mappings WHERE id = %s AND record_type = %s AND record_id = %s RETURNING *", (mapping_id, record_type, record_id))
        gone = cur.fetchone()
        if not gone:
            raise HTTPException(status_code=404, detail="Mapping not found")
        log_activity(cur, rt.module, record_type, record_id, row["_code"], "COMPLIANCE_UNMAPPED",
                     details=f"{short_name(gone['standard_id'])} {gone['control_ref']}".strip())
        _resync(cur, rt, record_id)
        conn.commit()
    return get_record(record_type, record_id)


# ---------- Evidence ----------

def _attach(cur, rt: RecordType, record_id: int, code: str, name: str, path: str, sha: str, size: int,
            category: str, description: str, expires: Optional[date], origin: str) -> dict:
    cur.execute(
        """
        INSERT INTO module_evidence (module_key, record_type, record_id, original_filename, stored_path, sha256_hash,
                                     file_size_bytes, category, description, expiration_date, origin)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (record_type, record_id, sha256_hash) DO NOTHING RETURNING *
        """,
        (rt.module, rt.key, record_id, name, path, sha, size, category or "General Evidence", description, expires, origin))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=409, detail="This exact file (same SHA-256) is already attached to the record.")
    log_activity(cur, rt.module, rt.key, record_id, code, "EVIDENCE_ATTACHED", details=f"{name} (SHA-256 {sha})")
    return row


@router.post("/records/{record_type}/{record_id}/evidence")
async def upload_evidence(
    record_type: str, record_id: int, file: UploadFile = File(...), category: str = Form("General Evidence"),
    description: str = Form(""), expiration_date: str = Form(""),
):
    rt = _type(record_type)
    raw = await file.read(MAX_EVIDENCE_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw) > MAX_EVIDENCE_BYTES:
        raise HTTPException(status_code=413, detail="Evidence files are limited to 50 MB.")
    expires = _coerce("date", "expiration_date", expiration_date, None, False)
    with get_conn() as conn, conn.cursor() as cur:
        row = get_row(cur, record_type, record_id)
        name = (file.filename or "artifact.bin")[-150:]
        doc = ingest_binary_document(rt.module, name, raw)
        _attach(cur, rt, record_id, row["_code"], name, doc["stored_path"], doc["sha256_hash"], doc["file_size_bytes"],
                category, description.strip(), expires, "upload")
        conn.commit()
    return get_record(record_type, record_id)


_LIBRARY_SQL = """
    SELECT 'module' AS source, id, original_filename, stored_path, sha256_hash, file_size_bytes, UPPER(module_key) AS origin_label FROM module_evidence
    UNION ALL
    SELECT 'tpra', id, original_filename, stored_path, sha256_hash, file_size_bytes, 'TPRA' FROM evidence_vault_files
"""


@router.get("/evidence/library")
def evidence_library(q: str = ""):
    """Files already in the vault that another record can reference without a second upload."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"SELECT DISTINCT ON (sha256_hash) source, id, original_filename, sha256_hash, file_size_bytes, origin_label FROM ({_LIBRARY_SQL}) x "
            "WHERE original_filename ILIKE %s ORDER BY sha256_hash, source, id LIMIT 100", (f"%{q}%",))
        return {"files": cur.fetchall()}


class EvidenceRef(BaseModel):
    source: str
    file_id: int
    description: str = ""


@router.post("/records/{record_type}/{record_id}/evidence/reference")
def reference_evidence(record_type: str, record_id: int, body: EvidenceRef):
    rt = _type(record_type)
    with get_conn() as conn, conn.cursor() as cur:
        row = get_row(cur, record_type, record_id)
        cur.execute(f"SELECT * FROM ({_LIBRARY_SQL}) x WHERE source = %s AND id = %s", (body.source, body.file_id))
        src = cur.fetchone()
        if not src:
            raise HTTPException(status_code=404, detail="Vaulted file not found")
        _attach(cur, rt, record_id, row["_code"], src["original_filename"], src["stored_path"], src["sha256_hash"], src["file_size_bytes"],
                "Referenced Evidence", body.description, None, "reference")
        conn.commit()
    return get_record(record_type, record_id)


def _evidence_file(cur, evidence_id: int):
    cur.execute("SELECT * FROM module_evidence WHERE id = %s", (evidence_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Evidence not found")
    path = (BASE_DIR / row["stored_path"]).resolve()
    if not path.is_relative_to(VAULT_DIR.resolve()):
        raise HTTPException(status_code=400, detail="Evidence path is outside the vault")
    return row, path


@router.get("/evidence/{evidence_id}/download")
def download_evidence(evidence_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        row, path = _evidence_file(cur, evidence_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Evidence file is missing from the vault")
    return FileResponse(path, filename=row["original_filename"])


@router.post("/evidence/{evidence_id}/verify")
def verify_evidence(evidence_id: int):
    """Re-hash the file on disk and compare it with the hash recorded at upload."""
    with get_conn() as conn, conn.cursor() as cur:
        row, path = _evidence_file(cur, evidence_id)
        actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        status = "MISSING" if actual is None else ("VERIFIED" if actual == row["sha256_hash"] else "TAMPERED")
        code = get_row(cur, row["record_type"], row["record_id"])["_code"]
        log_activity(cur, row["module_key"], row["record_type"], row["record_id"], code, "EVIDENCE_VERIFIED", details=f"{row['original_filename']}: {status}")
        conn.commit()
    return {"status": status, "recorded_hash": row["sha256_hash"], "actual_hash": actual}


@router.delete("/evidence/{evidence_id}")
def detach_evidence(evidence_id: int):
    """Remove the link only. The vaulted file is kept, because other records may reference it."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM module_evidence WHERE id = %s RETURNING *", (evidence_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Evidence not found")
        code = get_row(cur, row["record_type"], row["record_id"])["_code"]
        log_activity(cur, row["module_key"], row["record_type"], row["record_id"], code, "EVIDENCE_DETACHED",
                     details=f"{row['original_filename']} (SHA-256 {row['sha256_hash']})")
        conn.commit()
    return {"detached": evidence_id}
