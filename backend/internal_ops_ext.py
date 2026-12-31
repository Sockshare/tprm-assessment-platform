import ipaddress
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from compliance import MappingIn
from db import get_conn
from platform_utils import next_ticket_code
from workspace_ext import get_row, record_created, record_updated

router = APIRouter(prefix="/api/ops", tags=["internal-ops"])

VALID_OPS_STATUSES = {
    "Submitted",
    "In Review",
    "Pending Info",
    "Approved",
    "Rejected",
    "Implemented",
    "Closed",
}

VALID_CAB_STATES = {"Pending", "Approved", "Rejected", "Emergency Waived"}
SENSITIVE_PORTS = {"22", "23", "3389", "5432", "3306", "1433", "27017", "6379"}


# ---------- Pydantic Schemas ----------

class AppReviewCreate(BaseModel):
    title: str
    linked_asset_id: Optional[int] = None
    review_type: str = "Architecture Review"
    frameworks: list[str] = Field(default_factory=list)
    data_flow_documented: bool = False
    risk_rating: str = "Medium"
    reviewer: str = "Analyst"
    summary: str = ""
    linked_request_id: Optional[int] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class PrivacyCreate(BaseModel):
    title: str
    assessment_type: str = "DPIA"
    regulations: list[str] = Field(default_factory=list)
    data_subjects: str = ""
    legal_basis: str = ""
    cross_border_transfer: bool = False
    risk_level: str = "Medium"
    linked_asset_id: Optional[int] = None
    linked_request_id: Optional[int] = None
    notes: str = ""
    transfer_mechanism: str = ""
    transfer_approved: bool = False
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class ChangeCreate(BaseModel):
    title: str
    change_type: str = "Normal"
    blast_radius: str = "Low"
    maintenance_window: str = ""
    rollback_plan: str = ""
    requester: str = "Analyst"
    linked_asset_id: Optional[int] = None
    linked_request_id: Optional[int] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class ChangeUpdate(BaseModel):
    status: Optional[str] = None
    cab_approval: Optional[str] = None


class FirewallCreate(BaseModel):
    title: str
    source_cidr: str
    dest_cidr: str
    port: str
    protocol: str = "TCP"
    direction: str = "Outbound"
    expires_on: Optional[date] = None
    justification: str = ""
    linked_asset_id: Optional[int] = None
    linked_request_id: Optional[int] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class IamCreate(BaseModel):
    target_user: str
    target_system: str
    access_level: str = "Standard"
    justification: str = ""
    recert_due_date: Optional[date] = None
    approver: str = ""
    linked_asset_id: Optional[int] = None
    linked_request_id: Optional[int] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class StatusPatch(BaseModel):
    status: str


# ---------- Helpers ----------

def _is_any_network(cidr: str) -> bool:
    """True for "any", and for IPv4/IPv6 ranges so broad they amount to the whole internet (/0 and /1)."""
    text = cidr.strip().lower()
    if text in ("any", "*", "all"):
        return True
    try:
        return any(ipaddress.ip_network(part.strip(), strict=False).prefixlen <= 1 for part in text.split(",") if part.strip())
    except ValueError:
        return False


def _hits_sensitive_port(port: str) -> bool:
    text = port.strip().lower()
    if text in ("any", "*", "all", ""):
        return True
    for part in text.split(","):
        low, _, high = part.strip().partition("-")
        try:
            start = int(low)
            end = int(high) if high.strip() else start
        except ValueError:
            continue
        if any(start <= int(p) <= end for p in SENSITIVE_PORTS):
            return True
    return False


def _evaluate_firewall_rule(source_cidr: str, dest_cidr: str, port: str) -> str:
    if _is_any_network(source_cidr) or _is_any_network(dest_cidr):
        return "Flagged - High Risk (NIST SC-7)" if _hits_sensitive_port(port) else "Needs Review (Wide CIDR)"
    return "Passed (Baseline Check)"


# ---------- Module 7: Internal App & Data Security Reviews (APP) ----------

@router.get("/app-reviews")
def list_app_reviews(status: Optional[str] = Query(default=None)):
    clauses = ["status = %s"] if status else []
    params = [status] if status else []
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT r.*, a.asset_code AS linked_asset_code, a.name AS linked_asset_name
            FROM app_security_reviews r
            LEFT JOIN assets_cmdb a ON a.id = r.linked_asset_id
            {where}
            ORDER BY r.created_at DESC
            """,
            params,
        )
        rows = cur.fetchall()
    return {"reviews": rows}


@router.post("/app-reviews")
def create_app_review(body: AppReviewCreate):
    code = next_ticket_code("APP")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO app_security_reviews
                (review_code, title, linked_asset_id, review_type, frameworks,
                 data_flow_documented, risk_rating, status, reviewer, summary, linked_request_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'Submitted', %s, %s, %s)
            RETURNING *
            """,
            (
                code,
                body.title,
                body.linked_asset_id,
                body.review_type,
                body.frameworks,
                body.data_flow_documented,
                body.risk_rating,
                body.reviewer,
                body.summary,
                body.linked_request_id,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "app_review", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/app-reviews/{review_id}/status")
def update_app_review_status(review_id: int, body: StatusPatch):
    if body.status not in VALID_OPS_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "app_review", review_id)
        cur.execute(
            "UPDATE app_security_reviews SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, review_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="App security review not found")
        record_updated(cur, "app_review", review_id, before)
        conn.commit()
    return row


# ---------- Module 8: Privacy & Data Protection (PRIV) ----------

@router.get("/privacy")
def list_privacy_assessments(status: Optional[str] = Query(default=None)):
    clauses = ["status = %s"] if status else []
    params = [status] if status else []
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM privacy_assessments {where} ORDER BY created_at DESC", params)
        rows = cur.fetchall()
    return {"assessments": rows}


@router.post("/privacy")
def create_privacy_assessment(body: PrivacyCreate):
    code = next_ticket_code("PRIV")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO privacy_assessments
                (privacy_code, title, assessment_type, regulations, data_subjects,
                 legal_basis, cross_border_transfer, risk_level, status,
                 linked_asset_id, linked_request_id, notes, transfer_mechanism, transfer_approved)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Submitted', %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                code,
                body.title,
                body.assessment_type,
                body.regulations,
                body.data_subjects,
                body.legal_basis,
                body.cross_border_transfer,
                body.risk_level,
                body.linked_asset_id,
                body.linked_request_id,
                body.notes,
                body.transfer_mechanism,
                body.transfer_approved,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "privacy", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/privacy/{assessment_id}/status")
def update_privacy_status(assessment_id: int, body: StatusPatch):
    if body.status not in VALID_OPS_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "privacy", assessment_id)
        cur.execute(
            "UPDATE privacy_assessments SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, assessment_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Privacy assessment not found")
        record_updated(cur, "privacy", assessment_id, before)
        conn.commit()
    return row


# ---------- Module 9: Change Management (CHG) ----------

@router.get("/changes")
def list_changes(status: Optional[str] = Query(default=None)):
    clauses = ["status = %s"] if status else []
    params = [status] if status else []
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM change_requests {where} ORDER BY created_at DESC", params)
        rows = cur.fetchall()
    return {"changes": rows}


@router.post("/changes")
def create_change(body: ChangeCreate):
    code = next_ticket_code("CHG")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO change_requests
                (change_code, title, change_type, blast_radius, maintenance_window,
                 rollback_plan, cab_approval, status, requester, linked_asset_id, linked_request_id)
            VALUES (%s, %s, %s, %s, %s, %s, 'Pending', 'Submitted', %s, %s, %s)
            RETURNING *
            """,
            (
                code,
                body.title,
                body.change_type,
                body.blast_radius,
                body.maintenance_window,
                body.rollback_plan,
                body.requester,
                body.linked_asset_id,
                body.linked_request_id,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "change", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/changes/{change_id}")
def update_change(change_id: int, body: ChangeUpdate):
    updates = []
    params: list[Any] = []
    if body.status is not None:
        if body.status not in VALID_OPS_STATUSES:
            raise HTTPException(status_code=400, detail=f"Invalid status: {body.status}")
        updates.append("status = %s")
        params.append(body.status)
    if body.cab_approval is not None:
        if body.cab_approval not in VALID_CAB_STATES:
            raise HTTPException(status_code=400, detail=f"Invalid cab_approval: {body.cab_approval}")
        updates.append("cab_approval = %s")
        params.append(body.cab_approval)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided to update.")

    updates.append("updated_at = NOW()")
    params.append(change_id)
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "change", change_id)
        cur.execute(
            f"UPDATE change_requests SET {', '.join(updates)} WHERE id = %s RETURNING *",
            params,
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Change request not found")
        record_updated(cur, "change", change_id, before)
        conn.commit()
    return row


# ---------- Module 10: Network & Firewall Requests (FW) ----------

@router.get("/firewall")
def list_firewall_requests(status: Optional[str] = Query(default=None)):
    clauses = ["status = %s"] if status else []
    params = [status] if status else []
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM firewall_requests {where} ORDER BY created_at DESC", params)
        rows = cur.fetchall()
    return {"firewall_requests": rows}


@router.post("/firewall")
def create_firewall_request(body: FirewallCreate):
    code = next_ticket_code("FW")
    rule_check = _evaluate_firewall_rule(body.source_cidr, body.dest_cidr, body.port)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO firewall_requests
                (fw_code, title, source_cidr, dest_cidr, port, protocol, direction,
                 rule_check_status, expires_on, status, justification,
                 linked_asset_id, linked_request_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Submitted', %s, %s, %s)
            RETURNING *
            """,
            (
                code,
                body.title,
                body.source_cidr,
                body.dest_cidr,
                body.port,
                body.protocol,
                body.direction,
                rule_check,
                body.expires_on,
                body.justification,
                body.linked_asset_id,
                body.linked_request_id,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "firewall", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/firewall/{fw_id}/status")
def update_firewall_status(fw_id: int, body: StatusPatch):
    if body.status not in VALID_OPS_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "firewall", fw_id)
        cur.execute(
            "UPDATE firewall_requests SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, fw_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Firewall request not found")
        record_updated(cur, "firewall", fw_id, before)
        conn.commit()
    return row


# ---------- Module 11: User Access & Identity (IAM) ----------

@router.get("/iam")
def list_iam_requests(status: Optional[str] = Query(default=None)):
    clauses = ["status = %s"] if status else []
    params = [status] if status else []
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT * FROM iam_access_requests {where} ORDER BY created_at DESC", params)
        rows = cur.fetchall()
    return {"iam_requests": rows}


@router.post("/iam")
def create_iam_request(body: IamCreate):
    code = next_ticket_code("IAM")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO iam_access_requests
                (iam_code, target_user, target_system, access_level, justification,
                 recert_due_date, status, approver, linked_asset_id, linked_request_id)
            VALUES (%s, %s, %s, %s, %s, %s, 'Submitted', %s, %s, %s)
            RETURNING *
            """,
            (
                code,
                body.target_user,
                body.target_system,
                body.access_level,
                body.justification,
                body.recert_due_date,
                body.approver,
                body.linked_asset_id,
                body.linked_request_id,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "iam", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/iam/{iam_id}/status")
def update_iam_status(iam_id: int, body: StatusPatch):
    if body.status not in VALID_OPS_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status: {body.status}")
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "iam", iam_id)
        cur.execute(
            "UPDATE iam_access_requests SET status = %s, updated_at = NOW() WHERE id = %s RETURNING *",
            (body.status, iam_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="IAM access request not found")
        record_updated(cur, "iam", iam_id, before)
        conn.commit()
    return row
