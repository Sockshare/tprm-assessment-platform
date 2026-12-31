import hashlib
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from activity import log_activity
from compliance import MappingIn
from db import get_conn
from platform_utils import next_ticket_code
from workspace_ext import get_row, record_created, record_deleted, record_updated

router = APIRouter(prefix="/api/contracts", tags=["contracts"])

BASE_DIR = Path(__file__).resolve().parent.parent
CONT_VAULT_DIR = BASE_DIR / "evidence_vault" / "cont"

VALID_CONTRACT_STATUSES = {
    "Draft",
    "In Review",
    "Redlining",
    "Pending Legal",
    "Executed",
    "Archived",
}

VALID_SIGNOFF_STATES = {
    "Pending",
    "In Legal Review",
    "Approved",
    "Rejected",
    "Waived",
}

VALID_REDLINE_STATUSES = {
    "Open",
    "Proposed",
    "Vendor Accepted",
    "Fallback Accepted",
    "Escalated",
    "Resolved",
}


# ---------- Pydantic Schemas ----------

class ContractCreate(BaseModel):
    vendor_id: Optional[int] = None
    vendor_name: str
    doc_type: str = "DPA"  # MSA | DPA | InfoSec Exhibit | BAA | NDA
    title: str
    effective_date: Optional[date] = None
    renewal_date: Optional[date] = None
    linked_request_id: Optional[int] = None
    linked_asset_id: Optional[int] = None
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class ContractStatusUpdate(BaseModel):
    status: Optional[str] = None
    legal_signoff: Optional[str] = None


class RedlineCreate(BaseModel):
    clause_category: str
    risk_level: str = "Medium"  # Critical | High | Medium | Low
    vendor_language: str
    fallback_clause: str = ""
    analyst_notes: str = ""
    compliance_mappings: list[MappingIn] = Field(default_factory=list)


class RedlineUpdate(BaseModel):
    status: Optional[str] = None
    risk_level: Optional[str] = None
    fallback_clause: Optional[str] = None
    analyst_notes: Optional[str] = None


# ---------- Helpers ----------

def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "contract.bin").strip("_")
    return cleaned or "contract.bin"


def _extract_basic_text(raw: bytes, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in (".txt", ".md", ".csv", ".json"):
        return raw.decode("utf-8", errors="ignore")[:50000]
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
            import io

            reader = PdfReader(io.BytesIO(raw))
            return "\n".join((p.extract_text() or "") for p in reader.pages)[:50000]
        except Exception:
            return ""
    if ext == ".docx":
        try:
            import docx
            import io

            doc = docx.Document(io.BytesIO(raw))
            return "\n".join(p.text for p in doc.paragraphs)[:50000]
        except Exception:
            return ""
    return ""


# ---------- Contract Review Endpoints ----------

@router.get("")
def list_contracts(
    q: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    legal_signoff: Optional[str] = Query(default=None),
):
    clauses = []
    params: list[Any] = []
    if q:
        clauses.append("(c.title ILIKE %s OR c.vendor_name ILIKE %s OR c.contract_code ILIKE %s)")
        like = f"%{q}%"
        params.extend([like, like, like])
    if status:
        clauses.append("c.status = %s")
        params.append(status)
    if legal_signoff:
        clauses.append("c.legal_signoff = %s")
        params.append(legal_signoff)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT c.*,
                   (SELECT COUNT(*) FROM contract_redlines r WHERE r.contract_id = c.id) AS redline_count,
                   (SELECT COUNT(*) FROM contract_redlines r
                    WHERE r.contract_id = c.id AND r.status NOT IN ('Vendor Accepted', 'Fallback Accepted', 'Resolved')
                   ) AS open_redline_count
            FROM contract_reviews c
            {where}
            ORDER BY c.updated_at DESC
            """,
            params,
        )
        rows = cur.fetchall()
    return {"contracts": rows}


@router.post("")
def create_contract(body: ContractCreate):
    contract_code = next_ticket_code("CONT")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO contract_reviews
                (contract_code, vendor_id, vendor_name, doc_type, title,
                 status, legal_signoff, effective_date, renewal_date, linked_request_id, linked_asset_id)
            VALUES (%s, %s, %s, %s, %s, 'In Review', 'Pending', %s, %s, %s, %s)
            RETURNING *
            """,
            (
                contract_code,
                body.vendor_id,
                body.vendor_name,
                body.doc_type,
                body.title,
                body.effective_date,
                body.renewal_date,
                body.linked_request_id,
                body.linked_asset_id,
            ),
        )
        row = cur.fetchone()
        record_created(cur, "contract", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/{contract_id}")
def update_contract_status(contract_id: int, body: ContractStatusUpdate):
    updates = []
    params: list[Any] = []
    if body.status is not None:
        if body.status not in VALID_CONTRACT_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status '{body.status}'. Allowed: {sorted(VALID_CONTRACT_STATUSES)}",
            )
        updates.append("status = %s")
        params.append(body.status)

    if body.legal_signoff is not None:
        if body.legal_signoff not in VALID_SIGNOFF_STATES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid legal_signoff '{body.legal_signoff}'. Allowed: {sorted(VALID_SIGNOFF_STATES)}",
            )
        updates.append("legal_signoff = %s")
        params.append(body.legal_signoff)

    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided to update.")

    updates.append("updated_at = NOW()")
    params.append(contract_id)

    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "contract", contract_id)
        cur.execute(
            f"UPDATE contract_reviews SET {', '.join(updates)} WHERE id = %s RETURNING *",
            params,
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Contract review not found")
        record_updated(cur, "contract", contract_id, before)
        conn.commit()
    return row


@router.post("/{contract_id}/upload")
async def upload_contract_document(
    contract_id: int, file: UploadFile = File(...), description: str = Form(""), expiration_date: str = Form(""),
):
    try:
        expires = date.fromisoformat(expiration_date) if expiration_date else None
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid expiration_date: {expiration_date}")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    sha256_hash = hashlib.sha256(raw).hexdigest()
    year_dir = CONT_VAULT_DIR / str(datetime.now().year)
    year_dir.mkdir(parents=True, exist_ok=True)

    safe_name = _safe_filename(file.filename or "contract.bin")
    stored_file = year_dir / f"{contract_id}_{sha256_hash[:12]}_{safe_name}"
    stored_file.write_bytes(raw)
    rel_path = str(stored_file.relative_to(BASE_DIR))
    extracted = _extract_basic_text(raw, safe_name)

    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "contract", contract_id)
        cur.execute(
            """
            UPDATE contract_reviews
            SET original_filename = %s,
                stored_path = %s,
                sha256_hash = %s,
                extracted_text = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING *
            """,
            (file.filename or safe_name, rel_path, sha256_hash, extracted, contract_id),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Contract review not found")
        # Also list the source document as evidence, so it shares hash verification and history with every other file.
        cur.execute(
            """
            INSERT INTO module_evidence (module_key, record_type, record_id, original_filename, stored_path, sha256_hash,
                                         file_size_bytes, category, description, expiration_date)
            VALUES ('cont', 'contract', %s, %s, %s, %s, %s, 'Contract Source', %s, %s)
            ON CONFLICT (record_type, record_id, sha256_hash) DO NOTHING
            """,
            (contract_id, file.filename or safe_name, rel_path, sha256_hash, len(raw), description.strip(), expires),
        )
        log_activity(cur, "cont", "contract", contract_id, row["contract_code"], "DOCUMENT_VAULTED",
                     details=f"{file.filename or safe_name} (SHA-256 {sha256_hash})")
        record_updated(cur, "contract", contract_id, before)
        conn.commit()
    return row


# ---------- Clause Redline Endpoints ----------

@router.get("/{contract_id}/redlines")
def list_redlines(contract_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM contract_redlines WHERE contract_id = %s ORDER BY created_at DESC",
            (contract_id,),
        )
        rows = cur.fetchall()
    return {"redlines": rows}


@router.post("/{contract_id}/redlines")
def create_redline(contract_id: int, body: RedlineCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM contract_reviews WHERE id = %s", (contract_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Contract review not found")
        cur.execute(
            """
            INSERT INTO contract_redlines
                (contract_id, clause_category, risk_level, vendor_language,
                 fallback_clause, status, analyst_notes)
            VALUES (%s, %s, %s, %s, %s, 'Open', %s)
            RETURNING *
            """,
            (
                contract_id,
                body.clause_category,
                body.risk_level,
                body.vendor_language,
                body.fallback_clause,
                body.analyst_notes,
            ),
        )
        row = cur.fetchone()
        cur.execute("UPDATE contract_reviews SET updated_at = NOW() WHERE id = %s", (contract_id,))
        record_created(cur, "redline", row["id"], body.compliance_mappings)
        conn.commit()
    return row


@router.patch("/redlines/{redline_id}")
def update_redline(redline_id: int, body: RedlineUpdate):
    updates = []
    params: list[Any] = []
    if body.status is not None:
        if body.status not in VALID_REDLINE_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid redline status '{body.status}'. Allowed: {sorted(VALID_REDLINE_STATUSES)}",
            )
        updates.append("status = %s")
        params.append(body.status)
    if body.risk_level is not None:
        updates.append("risk_level = %s")
        params.append(body.risk_level)
    if body.fallback_clause is not None:
        updates.append("fallback_clause = %s")
        params.append(body.fallback_clause)
    if body.analyst_notes is not None:
        updates.append("analyst_notes = %s")
        params.append(body.analyst_notes)

    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided to update.")

    updates.append("updated_at = NOW()")
    params.append(redline_id)

    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "redline", redline_id)
        cur.execute(
            f"UPDATE contract_redlines SET {', '.join(updates)} WHERE id = %s RETURNING *",
            params,
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Redline not found")
        record_updated(cur, "redline", redline_id, before)
        conn.commit()
    return row


@router.delete("/redlines/{redline_id}")
def delete_redline(redline_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        before = get_row(cur, "redline", redline_id)
        cur.execute("DELETE FROM contract_redlines WHERE id = %s RETURNING id", (redline_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Redline not found")
        record_deleted(cur, "redline", redline_id, before)
        conn.commit()
    return {"deleted": redline_id}
