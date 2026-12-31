from datetime import date, timedelta
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

import risk_engine
from compliance import MappingIn, short_name
from db import get_conn
from module_registry import EFFECTIVENESS, LEVELS, RADAR_DAYS, inherent_from, residual_from
from platform_utils import next_ticket_code
from workspace_ext import get_row, record_created, record_updated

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
    description: str = ""
    control_effectiveness: str = "None"
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class RiskUpdate(BaseModel):
    status: Optional[str] = None
    treatment: Optional[str] = None
    compensating_controls: Optional[str] = None
    exception_expires_on: Optional[date] = None
    control_effectiveness: Optional[str] = None
    owner: Optional[str] = None


class PolicyCreate(BaseModel):
    title: str
    version: str = "1.0"
    category: str = "Security Policy"
    owner: str = "GRC"
    next_review_date: Optional[date] = None
    summary: str = ""
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class ControlCreate(BaseModel):
    control_title: str
    policy_id: Optional[int] = None
    soc2_ref: str = ""
    nist_800_53_ref: str = ""
    iso_27001_ref: str = ""
    cmmc_ref: str = ""
    pci_dss_ref: str = ""
    gdpr_ref: str = ""
    ccpa_ref: str = ""
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class AuditCreate(BaseModel):
    title: str
    audit_type: str = "External"
    framework: str = "SOC 2"
    auditor: str = ""
    start_date: Optional[date] = None
    target_end_date: Optional[date] = None
    notes: str = ""
    linked_asset_id: Optional[int] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class AuditEvidenceCreate(BaseModel):
    control_ref: str
    request_title: str
    owner: str = "Analyst"
    due_date: Optional[date] = None
    evidence_notes: str = ""
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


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
    rto_actual_hours: Optional[float] = Field(default=None, ge=0)
    rpo_actual_hours: Optional[float] = Field(default=None, ge=0)
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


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
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class AiModelCreate(BaseModel):
    model_name: str
    provider: str = "Local (Ollama)"
    hosting_mode: str = "Air-Gapped Local"
    allowed_data_classes: list[str] = Field(default_factory=list)
    guardrails_summary: str = ""
    owner: str = "Analyst"
    in_use: bool = True
    linked_asset_id: Optional[int] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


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
    inherent = inherent_from(body.severity, body.likelihood)
    code = next_ticket_code("RISK")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO risk_register_items
                (risk_code, title, source_module, severity, likelihood, treatment,
                 compensating_controls, exception_expires_on, status, owner,
                 linked_asset_id, linked_vendor_id, description, control_effectiveness, inherent_risk, residual_risk)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Open', %s, %s, %s, %s, %s, %s, %s)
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
                body.description,
                body.control_effectiveness,
                inherent,
                residual_from(inherent, body.compensating_controls, body.control_effectiveness),
            ),
        )
        row = cur.fetchone()
        record_created(cur, "risk", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/risks/{risk_id}")
def update_risk(risk_id: int, body: RiskUpdate):
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No fields provided to update.")
    if body.status is not None and body.status not in VALID_RISK_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid risk status: {body.status}")
    if body.control_effectiveness is not None and body.control_effectiveness not in EFFECTIVENESS:
        raise HTTPException(status_code=400, detail=f"Invalid control_effectiveness: {body.control_effectiveness}")
    with get_conn() as conn, conn.cursor() as cur:
        row = risk_engine.update_risk(cur, risk_id, changes)
        conn.commit()
    return row


@router.post("/risks/sync")
def sync_all_risks():
    """Re-evaluate every module now instead of waiting for the next automatic sweep."""
    return risk_engine.run_sweep(force=True)


@router.get("/risks/dashboard")
def risk_dashboard():
    """Executive view of the register. Severity counts use residual risk; the heatmap plots impact by likelihood."""
    risk_engine.sweep_safely()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM risk_register_items")
        rows = cur.fetchall()
    today, cutoff = date.today(), date.today() + timedelta(days=RADAR_DAYS)
    live = [r for r in rows if r["status"] in risk_engine.OPEN_STATUSES]
    accepted = [r for r in rows if r["status"] == "Accepted"]
    levels = LEVELS[::-1]
    modules, frameworks = {}, {}
    for r in live:
        modules.setdefault(r["source_module"], dict.fromkeys(levels, 0))[r["residual_risk"]] += 1
        for std in {ref["standard_id"] for ref in r["compliance_refs"]}:
            frameworks.setdefault(std, dict.fromkeys(levels, 0))[r["residual_risk"]] += 1
    expiring = sorted((r for r in rows if r["status"] != "Closed" and r["exception_expires_on"] and r["exception_expires_on"] <= cutoff),
                      key=lambda r: r["exception_expires_on"])
    return {
        "total": len(rows), "open": len(live), "accepted": len(accepted), "closed": len(rows) - len(live) - len(accepted),
        "auto_ingested": sum(r["source_record_id"] is not None and r["status"] != "Closed" for r in rows),
        "by_residual": {lv: sum(r["residual_risk"] == lv for r in live) for lv in levels},
        "by_inherent": {lv: sum(r["inherent_risk"] == lv for r in live) for lv in levels},
        "heatmap": [{"likelihood": lk, "impact": lv, "inherent": inherent_from(lv, lk),
                     "count": sum(r["likelihood"] == lk and r["severity"] == lv for r in live)}
                    for lk in ("High", "Medium", "Low") for lv in levels],
        "by_module": sorted(({"module": m, "total": sum(c.values()), **c} for m, c in modules.items()), key=lambda x: -x["total"]),
        "by_framework": sorted(({"standard_id": s, "name": short_name(s), "total": sum(c.values()), **c} for s, c in frameworks.items()),
                               key=lambda x: -x["total"]),
        "by_treatment": {t: sum(r["treatment"] == t for r in live + accepted) for t in ("Mitigate", "Accept", "Transfer", "Avoid")},
        "expiring_exceptions": [{
            "id": r["id"], "risk_code": r["risk_code"], "title": r["title"], "residual_risk": r["residual_risk"], "owner": r["owner"],
            "exception_expires_on": r["exception_expires_on"], "days_left": (r["exception_expires_on"] - today).days} for r in expiring],
        "accepted_without_expiry": sum(r["exception_expires_on"] is None for r in accepted),
    }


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
        record_created(cur, "policy", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/policies/{policy_id}/status")
def update_policy_status(policy_id: int, body: StatusPatch):
    if body.status not in VALID_POLICY_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid policy status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "policy", policy_id)
        cur.execute(
            "UPDATE policy_documents SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, policy_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Policy not found")
        record_updated(cur, "policy", policy_id, before)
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
                 iso_27001_ref, cmmc_ref, test_status, pci_dss_ref, gdpr_ref, ccpa_ref)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'Untested', %s, %s, %s)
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
                body.pci_dss_ref,
                body.gdpr_ref,
                body.ccpa_ref,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "control", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/controls/{control_id}/status")
def update_control_status(control_id: int, body: StatusPatch):
    if body.status not in VALID_CONTROL_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid control test status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "control", control_id)
        cur.execute(
            "UPDATE control_crosswalk SET test_status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, control_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Control crosswalk entry not found")
        record_updated(cur, "control", control_id, before)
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
                (audit_code, title, audit_type, framework, auditor, start_date, target_end_date, status, notes, linked_asset_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'Planning', %s, %s)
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
                body.linked_asset_id,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "audit", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/audits/{audit_id}/status")
def update_audit_status(audit_id: int, body: StatusPatch):
    if body.status not in VALID_AUDIT_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid audit status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "audit", audit_id)
        cur.execute(
            "UPDATE audit_engagements SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, audit_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Audit engagement not found")
        record_updated(cur, "audit", audit_id, before)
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
        record_created(cur, "evidence_request", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/audits/evidence/{req_id}/status")
def update_audit_evidence_status(req_id: int, body: StatusPatch):
    if body.status not in VALID_EVIDENCE_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid evidence status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "evidence_request", req_id)
        cur.execute(
            "UPDATE audit_evidence_requests SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, req_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Evidence request not found")
        record_updated(cur, "evidence_request", req_id, before)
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
                 last_dr_test_date, next_dr_test_date, failover_status, linked_asset_id, notes, rto_actual_hours, rpo_actual_hours)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                body.rto_actual_hours,
                body.rpo_actual_hours,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "bcdr", row["id"], body.compliance_mappings)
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
        before = get_row(cur, "bcdr", plan_id)
        cur.execute(
            f"UPDATE bcdr_plans SET {', '.join(updates)} WHERE id = %s RETURNING *",
            params,
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="BCDR plan not found")
        record_updated(cur, "bcdr", plan_id, before)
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
        record_created(cur, "incident", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/incidents/{incident_id}/status")
def update_incident_status(incident_id: int, body: StatusPatch):
    if body.status not in VALID_INCIDENT_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid incident status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "incident", incident_id)
        cur.execute(
            "UPDATE security_incidents SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, incident_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Incident not found")
        record_updated(cur, "incident", incident_id, before)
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
                 guardrails_summary, approval_status, owner, in_use, linked_asset_id)
            VALUES (%s, %s, %s, %s, %s, %s, 'In Review', %s, %s, %s)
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
                body.in_use,
                body.linked_asset_id,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "ai_model", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/ai-registry/{ai_id}/status")
def update_ai_model_status(ai_id: int, body: StatusPatch):
    if body.status not in VALID_AI_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid AI approval status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "ai_model", ai_id)
        cur.execute(
            "UPDATE ai_model_registry SET approval_status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, ai_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="AI model registry entry not found")
        record_updated(cur, "ai_model", ai_id, before)
        conn.commit()
    return row
