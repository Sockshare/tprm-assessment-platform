import json
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from compliance import MappingIn
from db import get_conn
from platform_utils import next_ticket_code
from workspace_ext import get_row, record_created, record_deleted, record_updated

router = APIRouter(prefix="/api/core", tags=["platform-core"])

VALID_REQUEST_STATES = {
    "Submitted",
    "In Review",
    "Pending Info",
    "Approved",
    "Rejected",
    "Implemented",
    "Closed",
}


# ---------- Pydantic Schemas ----------

class AssetCreate(BaseModel):
    name: str
    asset_type: str = "Application"
    data_classification: list[str] = Field(default_factory=list)
    criticality_tier: str = "Tier 2"
    owner: str = ""
    environment: str = "Production"
    description: str = ""
    status: str = "Active"
    next_review_date: Optional[date] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class AssetRelationshipCreate(BaseModel):
    parent_asset_id: int
    child_asset_id: int
    relationship_type: str = "depends_on"
    notes: str = ""


class RequestCreate(BaseModel):
    module_key: str = "req"
    title: str
    description: str = ""
    priority: str = "Medium"
    requester: str = ""
    linked_asset_id: Optional[int] = None
    linked_vendor_id: Optional[int] = None
    sla_due_date: Optional[date] = None
    payload: dict[str, Any] = Field(default_factory=dict)
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class RequestStateUpdate(BaseModel):
    state: str
    actor: str = "Analyst"
    details: str = ""


class RequestCommentCreate(BaseModel):
    actor: str = "Analyst"
    details: str


class GlobalNoteCreate(BaseModel):
    title: str
    body: str
    category: str = "General"
    tags: list[str] = Field(default_factory=list)
    entity_type: str = "standalone"
    entity_id: Optional[int] = None
    pinned: bool = False
    risk_rating: str = "Low"
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class IntakeCreate(BaseModel):
    title: str
    requester: str = ""
    scope_type: str = "Internal"  # Internal | External | Hybrid
    touches_company_data: bool = True
    data_classifications: list[str] = Field(default_factory=list)
    uses_ai: bool = False
    summary: str = ""
    linked_asset_id: Optional[int] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


# ---------- Module 2: Local CMDB ----------

@router.get("/cmdb/assets")
def list_assets(
    q: Optional[str] = Query(default=None),
    tier: Optional[str] = Query(default=None),
):
    clauses = []
    params: list[Any] = []
    if q:
        clauses.append("(name ILIKE %s OR asset_code ILIKE %s OR owner ILIKE %s)")
        like = f"%{q}%"
        params.extend([like, like, like])
    if tier:
        clauses.append("criticality_tier = %s")
        params.append(tier)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM assets_cmdb {where} ORDER BY created_at DESC", params)
        assets = cur.fetchall()
        cur.execute("""
            SELECT r.*, p.asset_code AS parent_code, p.name AS parent_name,
                   c.asset_code AS child_code, c.name AS child_name
            FROM asset_relationships r
            JOIN assets_cmdb p ON p.id = r.parent_asset_id
            JOIN assets_cmdb c ON c.id = r.child_asset_id
            ORDER BY r.created_at DESC
        """)
        relationships = cur.fetchall()
    return {"assets": assets, "relationships": relationships}


@router.post("/cmdb/assets")
def create_asset(body: AssetCreate):
    asset_code = next_ticket_code("CMDB")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assets_cmdb
                (asset_code, name, asset_type, data_classification, criticality_tier,
                 owner, environment, description, status, next_review_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                asset_code,
                body.name,
                body.asset_type,
                body.data_classification,
                body.criticality_tier,
                body.owner,
                body.environment,
                body.description,
                body.status,
                body.next_review_date,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "asset", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.post("/cmdb/relationships")
def create_asset_relationship(body: AssetRelationshipCreate):
    if body.parent_asset_id == body.child_asset_id:
        raise HTTPException(status_code=400, detail="An asset cannot depend on itself.")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO asset_relationships (parent_asset_id, child_asset_id, relationship_type, notes)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (parent_asset_id, child_asset_id, relationship_type) DO UPDATE
            SET notes = EXCLUDED.notes
            RETURNING *
            """,
            (body.parent_asset_id, body.child_asset_id, body.relationship_type, body.notes),
        )
        row = cur.fetchone()
        conn.commit()
    return row


# ---------- Module 3: Universal Request Engine ----------

@router.get("/requests")
def list_requests(
    module_key: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
):
    clauses = []
    params: list[Any] = []
    if module_key:
        clauses.append("r.module_key = %s")
        params.append(module_key.lower())
    if state:
        clauses.append("r.state = %s")
        params.append(state)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT r.*, a.asset_code AS linked_asset_code, a.name AS linked_asset_name
            FROM universal_requests r
            LEFT JOIN assets_cmdb a ON a.id = r.linked_asset_id
            {where}
            ORDER BY r.created_at DESC
            """,
            params,
        )
        rows = cur.fetchall()
    return {"requests": rows}


@router.post("/requests")
def create_request(body: RequestCreate):
    mod = body.module_key.lower().strip() or "req"
    ticket_code = next_ticket_code(mod.upper())
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO universal_requests
                (ticket_code, module_key, title, description, state, priority,
                 requester, linked_asset_id, linked_vendor_id, sla_due_date, payload)
            VALUES (%s, %s, %s, %s, 'Submitted', %s, %s, %s, %s, %s, %s::jsonb)
            RETURNING *
            """,
            (
                ticket_code,
                mod,
                body.title,
                body.description,
                body.priority,
                body.requester,
                body.linked_asset_id,
                body.linked_vendor_id,
                body.sla_due_date,
                json.dumps(body.payload),
            ),
        )
        req_row = cur.fetchone()
        cur.execute(
            """
            INSERT INTO request_activity_log (request_id, actor, action, details)
            VALUES (%s, %s, 'CREATED', %s)
            """,
            (req_row["id"], body.requester or "Analyst", f"Created {ticket_code} in module {mod.upper()}"),
        )
        record_created(cur, "request", req_row["id"], body.compliance_mappings)
        conn.commit()
    return req_row


@router.patch("/requests/{request_id}/state")
def update_request_state(request_id: int, body: RequestStateUpdate):
    if body.state not in VALID_REQUEST_STATES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid state '{body.state}'. Allowed: {sorted(VALID_REQUEST_STATES)}",
        )
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "request", request_id)
        cur.execute("SELECT id, state, ticket_code FROM universal_requests WHERE id = %s", (request_id,))
        existing = cur.fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Request not found")

        cur.execute(
            """
            UPDATE universal_requests
            SET state = %s, updated_at = NOW()
            WHERE id = %s
            RETURNING *
            """,
            (body.state, request_id),
        )
        updated = cur.fetchone()
        cur.execute(
            """
            INSERT INTO request_activity_log (request_id, actor, action, details)
            VALUES (%s, %s, 'STATE_CHANGE', %s)
            """,
            (
                request_id,
                body.actor,
                f"{existing['state']} -> {body.state}" + (f": {body.details}" if body.details else ""),
            ),
        )
        record_updated(cur, "request", request_id, before, body.actor)
        conn.commit()
    return updated


@router.get("/requests/{request_id}/activity")
def get_request_activity(request_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM request_activity_log WHERE request_id = %s ORDER BY created_at DESC",
            (request_id,),
        )
        logs = cur.fetchall()
    return {"activity": logs}


@router.post("/requests/{request_id}/activity")
def add_request_comment(request_id: int, body: RequestCommentCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM universal_requests WHERE id = %s", (request_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Request not found")
        cur.execute(
            """
            INSERT INTO request_activity_log (request_id, actor, action, details)
            VALUES (%s, %s, 'COMMENT', %s)
            RETURNING *
            """,
            (request_id, body.actor, body.details),
        )
        row = cur.fetchone()
        conn.commit()
    return row


# ---------- Module 4: Global Analyst Notes ----------

@router.get("/notes")
def list_notes(
    q: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    entity_type: Optional[str] = Query(default=None),
):
    clauses = []
    params: list[Any] = []
    if q:
        clauses.append("(title ILIKE %s OR body ILIKE %s OR note_code ILIKE %s)")
        like = f"%{q}%"
        params.extend([like, like, like])
    if category:
        clauses.append("category = %s")
        params.append(category)
    if entity_type:
        clauses.append("entity_type = %s")
        params.append(entity_type)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"SELECT * FROM global_notes {where} ORDER BY pinned DESC, updated_at DESC",
            params,
        )
        rows = cur.fetchall()
    return {"notes": rows}


@router.post("/notes")
def create_note(body: GlobalNoteCreate):
    note_code = next_ticket_code("NOTE")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO global_notes
                (note_code, title, body, category, tags, entity_type, entity_id, pinned, risk_rating)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                note_code,
                body.title,
                body.body,
                body.category,
                body.tags,
                body.entity_type,
                body.entity_id,
                body.pinned,
                body.risk_rating,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "note", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/notes/{note_id}/pin")
def toggle_note_pin(note_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "note", note_id)
        cur.execute(
            "UPDATE global_notes SET pinned = NOT pinned, updated_at = NOW() WHERE id = %s RETURNING *",
            (note_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Note not found")
        record_updated(cur, "note", note_id, before)
        conn.commit()
    return row


@router.delete("/notes/{note_id}")
def delete_note(note_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "note", note_id)
        cur.execute("DELETE FROM global_notes WHERE id = %s RETURNING id", (note_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Note not found")
        record_deleted(cur, "note", note_id, before)
        conn.commit()
    return {"deleted": note_id}


# ---------- Module 1: Security Intake & Triage Gate ----------

def _evaluate_intake_routes(body: IntakeCreate) -> list[str]:
    routes: list[str] = []
    scope = body.scope_type.lower()
    if scope in ("external", "hybrid"):
        routes.append("tpra")
        routes.append("cont")
    if scope in ("internal", "hybrid") and body.touches_company_data:
        routes.append("app")

    classes_upper = {c.upper() for c in body.data_classifications}
    if classes_upper.intersection({"PII", "PHI", "PCI", "CUI"}):
        routes.append("priv")
    if body.uses_ai:
        routes.append("inc_ai")
    if not routes:
        routes.append("req")
    return list(dict.fromkeys(routes))


@router.get("/intake")
def list_intakes():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM intake_triage_records ORDER BY created_at DESC")
        rows = cur.fetchall()
    return {"intakes": rows}


@router.post("/intake")
def create_intake(body: IntakeCreate):
    intake_code = next_ticket_code("INTK")
    routed_modules = _evaluate_intake_routes(body)
    spawned_tickets: list[str] = []

    with get_conn() as conn, conn.cursor() as cur:
        for mod_key in routed_modules:
            t_code = next_ticket_code(mod_key.upper())
            spawned_tickets.append(t_code)
            cur.execute(
                """
                INSERT INTO universal_requests
                    (ticket_code, module_key, title, description, state, priority, requester, payload)
                VALUES (%s, %s, %s, %s, 'Submitted', 'Medium', %s, %s::jsonb)
                RETURNING id
                """,
                (
                    t_code,
                    mod_key,
                    f"[Intake {intake_code}] {body.title}",
                    body.summary,
                    body.requester,
                    json.dumps(
                        {
                            "source_intake": intake_code,
                            "scope_type": body.scope_type,
                            "data_classifications": body.data_classifications,
                            "uses_ai": body.uses_ai,
                        }
                    ),
                ),
            )
            req_id = cur.fetchone()["id"]
            cur.execute(
                """
                INSERT INTO request_activity_log (request_id, actor, action, details)
                VALUES (%s, %s, 'AUTO_ROUTED', %s)
                """,
                (req_id, "Intake Gate", f"Spawned automatically from {intake_code}"),
            )
            record_created(cur, "request", req_id, actor="Intake Gate")

        cur.execute(
            """
            INSERT INTO intake_triage_records
                (intake_code, title, requester, scope_type, touches_company_data,
                 data_classifications, uses_ai, summary, routed_modules, spawned_tickets, status, linked_asset_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'Triaged', %s)
            RETURNING *
            """,
            (
                intake_code,
                body.title,
                body.requester,
                body.scope_type,
                body.touches_company_data,
                body.data_classifications,
                body.uses_ai,
                body.summary,
                routed_modules,
                spawned_tickets,
                body.linked_asset_id,
            ),
        )
        intake_row = cur.fetchone()
        record_created(cur, "intake", intake_row["id"], body.compliance_mappings)
        conn.commit()
    return intake_row
