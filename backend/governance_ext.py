from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from db import get_conn
from platform_utils import next_ticket_code

router = APIRouter(prefix="/api/gov", tags=["governance"])

VALID_RISK_STATUSES = {"Open", "In Mitigation", "Accepted", "Closed"}
VALID_POLICY_STATUSES = {"Draft", "In Review", "Published", "Retired"}
VALID_CONTROL_STATUSES = {"Untested", "Pass", "Partial", "Fail"}
VALID_AUDIT_STATUSES = {"Planning", "Fieldwork", "Evidence Review", "Completed", "Archived"}
VALID_EVIDENCE_STATUSES = {"Open", "Collected", "Verified", "Waived"}
VALID_FAILOVER_STATUSES = {"Pending Test", "Passed", "Failed", "Partial"}
VALID_INCIDENT_STATUSES = {"Investigating", "Contained", "Eradicated", "Recovered", "Closed"}
VALID_AI_STATUSES = {"In Review", "Approved", "Restricted", "Rejected", "Retired"}


# ---------- Pydantic Schemas ----------

class RiskCreate(BaseModel):
    title: str
    source_module: str = "risk"
    severity: str = "Medium"
    likelihood: str = "Medium"
    treatment: str = "Mitigate"
    compensating_controls: str = ""
    exception_expires_on: Optional[date] = None
    owner: str = "Analyst"
    linked_asset_id: Optional[int] = None
    linked_vendor_id: Optional[int] = None


class RiskUpdate(BaseModel):
    status: Optional[str] = None
    treatment: Optional[str] = None
    compensating_controls: Optional[str] = None
    exception_expires_on: Optional[date] = None


class PolicyCreate(BaseModel):
    title: str
    version: str = "1.0"
    category: str = "Security Policy"
    owner: str = "GRC"
    next_review_date: Optional[date] = None
    summary: str = ""


class ControlCreate(BaseModel):
    control_title: str
    policy_id: Optional[int] = None
    soc2_ref: str = ""
    nist_800_53_ref: str = ""
    iso_27001_ref: str = ""
    cmmc_ref: str = ""


class AuditCreate(BaseModel):
    title: str
    audit_type: str = "External"
    framework: str = "SOC 2"
    auditor: str = ""
    start_date: Optional[date] = None
    target_end_date: Optional[date] = None
    notes: str = ""


class AuditEvidenceCreate(BaseModel):
    control_ref: str
    request_title: str
    owner: str = "Analyst"
    due_date: Optional[date] = None
    evidence_notes: str = ""


class BcdrCreate(BaseModel):
    system_name: str
    bia_tier: str = "Tier 1"
    rto_hours: int = 4
    rpo_hours: int = 1
    last_dr_test_date: Optional[date] = None
    next_dr_test_date: Optional[date] = None
    failover_status: str = "Pending Test"
    linked_asset_id: Optional[int] = None
    notes: str = ""


class BcdrUpdate(BaseModel):
    failover_status: Optional[str] = None
    last_dr_test_date: Optional[date] = None
    next_dr_test_date: Optional[date] = None


class IncidentCreate(BaseModel):
    title: str
    incident_type: str = "Internal"
    severity: str = "Medium"
    containment_summary: str = ""
    linked_asset_id: Optional[int] = None
    linked_vendor_id: Optional[int] = None


class AiModelCreate(BaseModel):
    model_name: str
    provider: str = "Local (Ollama)"
    hosting_mode: str = "Air-Gapped Local"
    allowed_data_classes: list[str] = Field(default_factory=list)
    guardrails_summary: str = ""
    owner: str = "Analyst"


class StatusPatch(BaseModel):
    status: str


# ---------- Module 12: Unified Risk Register & Exceptions (RISK) ----------

@router.get("/risks")
def list_risks(
    status: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
):
    clauses = []
    params: list[Any] = []
    if status:
        clauses.append("status = %s")
        params.append(status)
    if severity:
        clauses.append("severity = %s")
        params.append(severity)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM risk_register_items {where} ORDER BY created_at DESC", params)
        rows = cur.fetchall()
    return {"risks": rows}


@router.post("/risks")
def create_risk(body: RiskCreate):
    code = next_ticket_code("RISK")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO risk_register_items
                (risk_code, title, source_module, severity, likelihood, treatment,
                 compensating_controls, exception_expires_on, status, owner,
                 linked_asset_id, linked_vendor_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Open', %s, %s, %s)
            RETURNING *
            """,
            (
                code,
                body.title,
                body.source_module,
                body.severity,
                body.likelihood,
                body.treatment,
                body.compensating_controls,
                body.exception_expires_on,
                body.owner,
                body.linked_asset_id,
                body.linked_vendor_id,
            ),
        )
        row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/risks/{risk_id}")
def update_risk(risk_id: int, body: RiskUpdate):
    updates = []
    params: list[Any] = []
    if body.status is not None:
        if body.status not in VALID_RISK_STATUSES:
            raise HTTPException(status_code=400, detail=f"Invalid risk status: {body.status}")
        updates.append("status = %s")
        params.append(body.status)
    if body.treatment is not None:
        updates.append("treatment = %s")
        params.append(body.treatment)
    if body.compensating_controls is not None:
        updates.append("compensating_controls = %s")
        params.append(body.compensating_controls)
    if body.exception_expires_on is not None:
        updates.append("exception_expires_on = %s")
        params.append(body.exception_expires_on)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided to update.")

    updates.append("updated_at = NOW()")
    params.append(risk_id)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"UPDATE risk_register_items SET {', '.join(updates)} WHERE id = %s RETURNING *",
            params,
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Risk item not found")
        conn.commit()
    return row


# ---------- Module 13: Policy, Standards & Control Crosswalk (POL) ----------

@router.get("/policies")
def list_policies_and_controls():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM policy_documents ORDER BY created_at DESC")
        policies = cur.fetchall()
        cur.execute("SELECT * FROM control_crosswalk ORDER BY created_at DESC")
        controls = cur.fetchall()
    return {"policies": policies, "controls": controls}


@router.post("/policies")
def create_policy(body: PolicyCreate):
    code = next_ticket_code("POL")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO policy_documents
                (policy_code, title, version, category, owner, status, next_review_date, summary)
            VALUES (%s, %s, %s, %s, %s, 'Draft', %s, %s)
            RETURNING *
            """,
            (
                code,
                body.title,
                body.version,
                body.category,
                body.owner,
                body.next_review_date,
                body.summary,
            ),
        )
        row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/policies/{policy_id}/status")
def update_policy_status(policy_id: int, body: StatusPatch):
    if body.status not in VALID_POLICY_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid policy status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE policy_documents SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, policy_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Policy not found")
        conn.commit()
    return row


@router.post("/controls")
def create_control(body: ControlCreate):
    code = next_ticket_code("CTRL")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO control_crosswalk
                (control_code, control_title, policy_id, soc2_ref, nist_800_53_ref,
                 iso_27001_ref, cmmc_ref, test_status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'Untested')
            RETURNING *
            """,
            (
                code,
                body.control_title,
                body.policy_id,
                body.soc2_ref,
                body.nist_800_53_ref,
                body.iso_27001_ref,
                body.cmmc_ref,
            ),
        )
        row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/controls/{control_id}/status")
def update_control_status(control_id: int, body: StatusPatch):
    if body.status not in VALID_CONTROL_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid control test status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE control_crosswalk SET test_status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, control_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Control crosswalk entry not found")
        conn.commit()
    return row


# ---------- Module 14: Audit & Evidence Management (AUD) ----------

@router.get("/audits")
def list_audits():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT a.*,
                   (SELECT COUNT(*) FROM audit_evidence_requests e WHERE e.audit_id = a.id) AS evidence_total,
                   (SELECT COUNT(*) FROM audit_evidence_requests e
                    WHERE e.audit_id = a.id AND e.status = 'Open') AS evidence_open
            FROM audit_engagements a
            ORDER BY a.created_at DESC
            """
        )
        rows = cur.fetchall()
    return {"audits": rows}


@router.post("/audits")
def create_audit(body: AuditCreate):
    code = next_ticket_code("AUD")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit_engagements
                (audit_code, title, audit_type, framework, auditor, start_date, target_end_date, status, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'Planning', %s)
            RETURNING *
            """,
            (
                code,
                body.title,
                body.audit_type,
                body.framework,
                body.auditor,
                body.start_date,
                body.target_end_date,
                body.notes,
            ),
        )
        row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/audits/{audit_id}/status")
def update_audit_status(audit_id: int, body: StatusPatch):
    if body.status not in VALID_AUDIT_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid audit status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE audit_engagements SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, audit_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Audit engagement not found")
        conn.commit()
    return row


@router.get("/audits/{audit_id}/evidence")
def list_audit_evidence(audit_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM audit_evidence_requests WHERE audit_id = %s ORDER BY created_at DESC",
            (audit_id,),
        )
        rows = cur.fetchall()
    return {"evidence_requests": rows}


@router.post("/audits/{audit_id}/evidence")
def create_audit_evidence(audit_id: int, body: AuditEvidenceCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM audit_engagements WHERE id = %s", (audit_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Audit engagement not found")
        cur.execute(
            """
            INSERT INTO audit_evidence_requests
                (audit_id, control_ref, request_title, owner, due_date, status, evidence_notes)
            VALUES (%s, %s, %s, %s, %s, 'Open', %s)
            RETURNING *
            """,
            (
                audit_id,
                body.control_ref,
                body.request_title,
                body.owner,
                body.due_date,
                body.evidence_notes,
            ),
        )
        row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/audits/evidence/{req_id}/status")
def update_audit_evidence_status(req_id: int, body: StatusPatch):
    if body.status not in VALID_EVIDENCE_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid evidence status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE audit_evidence_requests SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, req_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Evidence request not found")
        conn.commit()
    return row


# ---------- Module 15: Business Continuity & Disaster Recovery (BCDR) ----------

@router.get("/bcdr")
def list_bcdr_plans():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM bcdr_plans ORDER BY created_at DESC")
        rows = cur.fetchall()
    return {"plans": rows}


@router.post("/bcdr")
def create_bcdr_plan(body: BcdrCreate):
    code = next_ticket_code("BCDR")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO bcdr_plans
                (bcdr_code, system_name, bia_tier, rto_hours, rpo_hours,
                 last_dr_test_date, next_dr_test_date, failover_status, linked_asset_id, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                code,
                body.system_name,
                body.bia_tier,
                body.rto_hours,
                body.rpo_hours,
                body.last_dr_test_date,
                body.next_dr_test_date,
                body.failover_status,
                body.linked_asset_id,
                body.notes,
            ),
        )
        row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/bcdr/{plan_id}")
def update_bcdr_plan(plan_id: int, body: BcdrUpdate):
    updates = []
    params: list[Any] = []
    if body.failover_status is not None:
        if body.failover_status not in VALID_FAILOVER_STATUSES:
            raise HTTPException(status_code=400, detail=f"Invalid failover_status: {body.failover_status}")
        updates.append("failover_status = %s")
        params.append(body.failover_status)
    if body.last_dr_test_date is not None:
        updates.append("last_dr_test_date = %s")
        params.append(body.last_dr_test_date)
    if body.next_dr_test_date is not None:
        updates.append("next_dr_test_date = %s")
        params.append(body.next_dr_test_date)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided to update.")

    updates.append("updated_at = NOW()")
    params.append(plan_id)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"UPDATE bcdr_plans SET {', '.join(updates)} WHERE id = %s RETURNING *",
            params,
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="BCDR plan not found")
        conn.commit()
    return row


# ---------- Module 16: Security Incidents & AI Governance (INC/AI) ----------

@router.get("/incidents")
def list_incidents():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM security_incidents ORDER BY created_at DESC")
        rows = cur.fetchall()
    return {"incidents": rows}


@router.post("/incidents")
def create_incident(body: IncidentCreate):
    code = next_ticket_code("INC")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO security_incidents
                (incident_code, title, incident_type, severity, status,
                 containment_summary, linked_asset_id, linked_vendor_id)
            VALUES (%s, %s, %s, %s, 'Investigating', %s, %s, %s)
            RETURNING *
            """,
            (
                code,
                body.title,
                body.incident_type,
                body.severity,
                body.containment_summary,
                body.linked_asset_id,
                body.linked_vendor_id,
            ),
        )
        row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/incidents/{incident_id}/status")
def update_incident_status(incident_id: int, body: StatusPatch):
    if body.status not in VALID_INCIDENT_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid incident status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE security_incidents SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, incident_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Incident not found")
        conn.commit()
    return row


@router.get("/ai-registry")
def list_ai_models():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM ai_model_registry ORDER BY created_at DESC")
        rows = cur.fetchall()
    return {"models": rows}


@router.post("/ai-registry")
def create_ai_model(body: AiModelCreate):
    code = next_ticket_code("AI")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ai_model_registry
                (ai_code, model_name, provider, hosting_mode, allowed_data_classes,
                 guardrails_summary, approval_status, owner)
            VALUES (%s, %s, %s, %s, %s, %s, 'In Review', %s)
            RETURNING *
            """,
            (
                code,
                body.model_name,
                body.provider,
                body.hosting_mode,
                body.allowed_data_classes,
                body.guardrails_summary,
                body.owner,
            ),
        )
        row = cur.fetchone()
        conn.commit()
    return row


@router.patch("/ai-registry/{ai_id}/status")
def update_ai_model_status(ai_id: int, body: StatusPatch):
    if body.status not in VALID_AI_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid AI approval status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE ai_model_registry SET approval_status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, ai_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="AI model registry entry not found")
        conn.commit()
    return row
