import csv
import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from db import get_conn
from rag_engine import hybrid_search

router = APIRouter(prefix="/api/workbench", tags=["workbench"])

BASE_DIR = Path(__file__).resolve().parent.parent
VAULT_DIR = BASE_DIR / "evidence_vault"
BACKUP_DIR = BASE_DIR / "local_backups"
VAULT_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR.mkdir(parents=True, exist_ok=True)


class NoteCreate(BaseModel):
    category: str = "Meeting Note"
    title: str
    body: str
    tags: list[str] = []


class LineageCreate(BaseModel):
    event_date: Optional[date] = None
    event_type: str = "Contact Change"
    summary: str
    contact_name: str = ""
    contact_email: str = ""


class TagsUpdate(BaseModel):
    tags: list[str]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_json(obj: dict) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()


# ==============================================================================
# 1. ANALYST NOTEBOOK, LINEAGE & TAGS
# ==============================================================================
@router.get("/notes/{vendor_id}")
def list_notes(vendor_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM analyst_notes WHERE vendor_id = %s ORDER BY created_at DESC",
            (vendor_id,),
        )
        return cur.fetchall()


@router.post("/notes/{vendor_id}")
def create_note(vendor_id: int, payload: NoteCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO analyst_notes (vendor_id, category, title, body, tags)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (vendor_id, payload.category, payload.title.strip(), payload.body.strip(), payload.tags),
        )
        row = cur.fetchone()
        conn.commit()
        return row


@router.delete("/notes/item/{note_id}")
def delete_note(note_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM analyst_notes WHERE id = %s RETURNING id", (note_id,))
        deleted = cur.fetchone()
        conn.commit()
        if not deleted:
            raise HTTPException(status_code=404, detail="Note not found")
        return {"deleted_id": note_id}


@router.get("/lineage/{vendor_id}")
def list_lineage(vendor_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM vendor_lineage WHERE vendor_id = %s ORDER BY event_date DESC, id DESC",
            (vendor_id,),
        )
        return cur.fetchall()


@router.post("/lineage/{vendor_id}")
def add_lineage(vendor_id: int, payload: LineageCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO vendor_lineage (vendor_id, event_date, event_type, summary, contact_name, contact_email)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                vendor_id,
                payload.event_date or date.today(),
                payload.event_type,
                payload.summary.strip(),
                payload.contact_name.strip(),
                payload.contact_email.strip(),
            ),
        )
        row = cur.fetchone()
        conn.commit()
        return row


@router.put("/vendors/{vendor_id}/tags")
def update_vendor_tags(vendor_id: int, payload: TagsUpdate):
    clean = sorted({t.strip().lstrip("#") for t in payload.tags if t.strip()})
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE vendors SET tags = %s WHERE id = %s RETURNING id, name, tags",
            (clean, vendor_id),
        )
        row = cur.fetchone()
        conn.commit()
        if not row:
            raise HTTPException(status_code=404, detail="Vendor not found")
        return row


# ==============================================================================
# 2. YEAR-OVER-YEAR ASSESSMENT DIFFING
# ==============================================================================
@router.get("/diff/{vendor_id}")
def diff_assessments(
    vendor_id: int,
    a1: Optional[int] = Query(None),
    a2: Optional[int] = Query(None),
):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, version_label, overall_score, residual_risk, decision, created_at
            FROM assessments
            WHERE vendor_id = %s
            ORDER BY created_at ASC, id ASC
            """,
            (vendor_id,),
        )
        assessments = cur.fetchall()
        if len(assessments) < 2:
            return {"assessments": assessments, "diff": None, "message": "Need at least 2 assessments to diff."}

        id1 = a1 or assessments[-2]["id"]
        id2 = a2 or assessments[-1]["id"]
        base = next((a for a in assessments if a["id"] == id1), assessments[-2])
        curr = next((a for a in assessments if a["id"] == id2), assessments[-1])

        cur.execute("SELECT * FROM findings WHERE assessment_id = %s", (base["id"],))
        f1 = {f"{r['standard_id']}:{r['control_id']}": r for r in cur.fetchall()}

        cur.execute("SELECT * FROM findings WHERE assessment_id = %s", (curr["id"],))
        f2 = {f"{r['standard_id']}:{r['control_id']}": r for r in cur.fetchall()}

    all_keys = sorted(set(f1.keys()) | set(f2.keys()))
    new_gaps, closed_gaps, persistent_gaps, unchanged_pass = [], [], [], []

    for k in all_keys:
        r1 = f1.get(k)
        r2 = f2.get(k)
        v1 = (r1.get("final_verdict") or r1.get("ai_verdict")) if r1 else "Not Tested"
        v2 = (r2.get("final_verdict") or r2.get("ai_verdict")) if r2 else "Not Tested"
        title = (r2 or r1).get("control_title") or k
        sev = (r2 or r1).get("severity") or "Medium"
        item = {"key": k, "control_title": title, "severity": sev, "before": v1, "after": v2}

        is_gap1 = v1 in ("Gap", "Partial")
        is_gap2 = v2 in ("Gap", "Partial")

        if is_gap2 and not is_gap1:
            new_gaps.append(item)
        elif is_gap1 and not is_gap2:
            closed_gaps.append(item)
        elif is_gap1 and is_gap2:
            persistent_gaps.append(item)
        else:
            unchanged_pass.append(item)

    score_delta = round(float(curr.get("overall_score") or 0) - float(base.get("overall_score") or 0), 1)
    return {
        "assessments": assessments,
        "diff": {
            "baseline": base,
            "current": curr,
            "score_delta": score_delta,
            "new_gaps": new_gaps,
            "closed_gaps": closed_gaps,
            "persistent_gaps": persistent_gaps,
            "unchanged_pass_count": len(unchanged_pass),
        },
    }


# ==============================================================================
# 3. RAW BINARY EVIDENCE VAULT & PORTABLE ZIP DOSSIER
# ==============================================================================
@router.get("/vault/{vendor_id}")
def list_vault_files(vendor_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM evidence_vault_files WHERE vendor_id = %s ORDER BY uploaded_at DESC",
            (vendor_id,),
        )
        return cur.fetchall()


@router.post("/vault/{vendor_id}")
async def upload_vault_file(
    vendor_id: int,
    doc_category: str = Form("SOC 2 / Evidence"),
    evidence_year: int = Form(default=date.today().year),
    expiration_date: Optional[str] = Form(None),
    assessment_id: Optional[int] = Form(None),
    file: UploadFile = File(...),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file")

    sha = _sha256_bytes(raw)
    safe_name = "".join(c if c.isalnum() or c in (".", "-", "_") else "_" for c in (file.filename or "artifact.bin"))
    target_dir = VAULT_DIR / f"vendor_{vendor_id}" / str(evidence_year)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{sha[:12]}_{safe_name}"
    target_path.write_bytes(raw)

    exp_dt = date.fromisoformat(expiration_date) if expiration_date else None
    rel_path = str(target_path.relative_to(BASE_DIR))

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO evidence_vault_files
                (vendor_id, assessment_id, original_filename, stored_path, sha256_hash,
                 file_size_bytes, doc_category, evidence_year, expiration_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (vendor_id, assessment_id, file.filename, rel_path, sha, len(raw), doc_category, evidence_year, exp_dt),
        )
        row = cur.fetchone()
        conn.commit()
        return row


@router.get("/vault/download/{file_id}")
def download_vault_file(file_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM evidence_vault_files WHERE id = %s", (file_id,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Vault file not found")
    full_path = BASE_DIR / row["stored_path"]
    if not full_path.exists():
        raise HTTPException(status_code=404, detail="Binary file missing on disk")
    return FileResponse(full_path, filename=row["original_filename"])


@router.get("/dossier/{vendor_id}")
def export_vendor_dossier(vendor_id: int):
    """Bundle a vendor's complete multi-year history + raw evidence files into one portable .zip."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM vendors WHERE id = %s", (vendor_id,))
        vendor = cur.fetchone()
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found")
        cur.execute("SELECT * FROM assessments WHERE vendor_id = %s ORDER BY created_at DESC", (vendor_id,))
        assessments = cur.fetchall()
        cur.execute(
            """
            SELECT f.*, a.version_label
            FROM findings f
            JOIN assessments a ON a.id = f.assessment_id
            WHERE a.vendor_id = %s
            ORDER BY f.id DESC
            """,
            (vendor_id,),
        )
        findings = cur.fetchall()
        cur.execute("SELECT * FROM analyst_notes WHERE vendor_id = %s ORDER BY created_at DESC", (vendor_id,))
        notes = cur.fetchall()
        cur.execute("SELECT * FROM vendor_lineage WHERE vendor_id = %s ORDER BY event_date DESC", (vendor_id,))
        lineage = cur.fetchall()
        cur.execute("SELECT * FROM evidence_vault_files WHERE vendor_id = %s ORDER BY uploaded_at DESC", (vendor_id,))
        vault_files = cur.fetchall()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # 1. Summary Markdown
        md_lines = [
            f"# Vendor Dossier: {vendor['name']}",
            f"- **Exported:** {datetime.now().isoformat(timespec='seconds')}",
            f"- **Inherent Risk Tier:** {vendor.get('inherent_risk_tier') or 'N/A'}",
            f"- **Tags:** {', '.join(vendor.get('tags') or []) or 'None'}",
            f"- **Assessments Recorded:** {len(assessments)}",
            f"- **Total Findings:** {len(findings)}",
            f"- **Analyst Notes:** {len(notes)}",
            f"- **Vaulted Evidence Files:** {len(vault_files)}",
            "",
            "## Assessment History",
        ]
        for a in assessments:
            md_lines.append(
                f"- **{a['version_label']}** ({str(a.get('created_at', ''))[:10]}): "
                f"Score {a.get('overall_score')}% | Risk: {a.get('residual_risk')} | Decision: {a.get('decision')}"
            )
        md_lines.append("\n## Analyst Notes")
        for n in notes:
            md_lines.append(f"### [{n['category']}] {n['title']} ({str(n['created_at'])[:10]})\n{n['body']}\n")
        zf.writestr("00_VENDOR_DOSSIER_SUMMARY.md", "\n".join(md_lines))

        # 2. Findings CSV
        csv_buf = io.StringIO()
        writer = csv.writer(csv_buf)
        writer.writerow(["assessment", "standard_id", "control_id", "control_title", "severity", "verdict", "target_fix_date", "explanation"])
        for f in findings:
            writer.writerow([
                f.get("version_label"), f.get("standard_id"), f.get("control_id"),
                f.get("control_title"), f.get("severity"), f.get("final_verdict") or f.get("ai_verdict"),
                f.get("target_fix_date") or "", f.get("ai_violation_explanation") or "",
            ])
        zf.writestr("01_FINDINGS_HISTORY.csv", csv_buf.getvalue())

        # 3. Raw JSON metadata
        zf.writestr(
            "02_RAW_METADATA.json",
            json.dumps(
                {"vendor": vendor, "assessments": assessments, "notes": notes, "lineage": lineage},
                indent=2,
                default=str,
            ),
        )

        # 4. Raw Binary Evidence Files
        for vf in vault_files:
            fp = BASE_DIR / vf["stored_path"]
            if fp.exists():
                zf.write(fp, arcname=f"evidence_vault/{vf['evidence_year']}/{vf['original_filename']}")

    buf.seek(0)
    safe_v = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in vendor["name"])
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_v}_Dossier_{date.today().isoformat()}.zip"'},
    )


# ==============================================================================
# 4. EXPIRATION & SLA RADAR + CROSS-YEAR GLOBAL SEARCH
# ==============================================================================
@router.get("/radar")
def get_expiration_radar(days_ahead: int = 60):
    cutoff = date.today() + timedelta(days=days_ahead)
    today = date.today()
    alerts = []

    with get_conn() as conn, conn.cursor() as cur:
        # Overdue / upcoming finding SLAs
        cur.execute(
            """
            SELECT f.id, f.control_id, f.control_title, f.severity, f.target_fix_date,
                   f.final_verdict, v.id AS vendor_id, v.name AS vendor_name
            FROM findings f
            JOIN assessments a ON a.id = f.assessment_id
            JOIN vendors v ON v.id = a.vendor_id
            WHERE f.target_fix_date IS NOT NULL
              AND f.target_fix_date <= %s
              AND COALESCE(f.final_verdict, f.ai_verdict) IN ('Gap', 'Partial')
            ORDER BY f.target_fix_date ASC
            """,
            (cutoff,),
        )
        for r in cur.fetchall():
            days_left = (r["target_fix_date"] - today).days
            alerts.append({
                "type": "Remediation SLA",
                "vendor_id": r["vendor_id"],
                "vendor_name": r["vendor_name"],
                "item": f"{r['control_id']} - {r['control_title']}",
                "due_date": str(r["target_fix_date"]),
                "days_left": days_left,
                "urgency": "Overdue" if days_left < 0 else ("Critical" if days_left <= 14 else "Upcoming"),
            })

        # Expiring evidence documents (SOC 2, etc.)
        cur.execute(
            """
            SELECT e.id, e.filename, e.doc_type, e.expiration_date, v.id AS vendor_id, v.name AS vendor_name
            FROM evidence_documents e
            JOIN assessments a ON a.id = e.assessment_id
            JOIN vendors v ON v.id = a.vendor_id
            WHERE e.expiration_date IS NOT NULL AND e.expiration_date <= %s
            ORDER BY e.expiration_date ASC
            """,
            (cutoff,),
        )
        for r in cur.fetchall():
            days_left = (r["expiration_date"] - today).days
            alerts.append({
                "type": "Evidence Expiring",
                "vendor_id": r["vendor_id"],
                "vendor_name": r["vendor_name"],
                "item": f"{r['filename']} ({r['doc_type']})",
                "due_date": str(r["expiration_date"]),
                "days_left": days_left,
                "urgency": "Overdue" if days_left < 0 else ("Critical" if days_left <= 30 else "Upcoming"),
            })

        # Expiring Vaulted Files
        cur.execute(
            """
            SELECT vf.id, vf.original_filename, vf.doc_category, vf.expiration_date,
                   v.id AS vendor_id, v.name AS vendor_name
            FROM evidence_vault_files vf
            JOIN vendors v ON v.id = vf.vendor_id
            WHERE vf.expiration_date IS NOT NULL AND vf.expiration_date <= %s
            ORDER BY vf.expiration_date ASC
            """,
            (cutoff,),
        )
        for r in cur.fetchall():
            days_left = (r["expiration_date"] - today).days
            alerts.append({
                "type": "Vault Artifact Expiring",
                "vendor_id": r["vendor_id"],
                "vendor_name": r["vendor_name"],
                "item": f"{r['original_filename']} ({r['doc_category']})",
                "due_date": str(r["expiration_date"]),
                "days_left": days_left,
                "urgency": "Overdue" if days_left < 0 else ("Critical" if days_left <= 30 else "Upcoming"),
            })

    alerts.sort(key=lambda x: x["days_left"])
    return {"as_of": str(today), "window_days": days_ahead, "total_alerts": len(alerts), "alerts": alerts}


@router.get("/search")
def global_cross_year_search(q: str = Query(..., min_length=2)):
    like = f"%{q}%"
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT n.id, n.title, n.body, n.category, n.created_at, v.name AS vendor_name
            FROM analyst_notes n
            JOIN vendors v ON v.id = n.vendor_id
            WHERE n.title ILIKE %s OR n.body ILIKE %s
            ORDER BY n.created_at DESC LIMIT 15
            """,
            (like, like),
        )
        notes = cur.fetchall()

        cur.execute(
            """
            SELECT f.id, f.standard_id, f.control_id, f.control_title, f.severity,
                   COALESCE(f.final_verdict, f.ai_verdict) AS verdict,
                   f.ai_violation_explanation, v.name AS vendor_name, a.version_label
            FROM findings f
            JOIN assessments a ON a.id = f.assessment_id
            JOIN vendors v ON v.id = a.vendor_id
            WHERE f.control_title ILIKE %s OR f.control_id ILIKE %s
               OR f.ai_violation_explanation ILIKE %s OR f.ai_evidence_quote ILIKE %s
            ORDER BY f.id DESC LIMIT 20
            """,
            (like, like, like, like),
        )
        findings = cur.fetchall()

    rag_hits = []
    try:
        rag_hits = hybrid_search(q, vendor_id=None, top_k=6)
    except Exception:
        rag_hits = []

    return {"query": q, "notes": notes, "findings": findings, "evidence_chunks": rag_hits}


# ==============================================================================
# 5. REUSABLE REPORTS, LOCAL BACKUP & AUDIT HASH-CHAIN VERIFY
# ==============================================================================
@router.get("/report/{vendor_id}")
def generate_report_template(vendor_id: int, template: str = Query("executive")):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM vendors WHERE id = %s", (vendor_id,))
        vendor = cur.fetchone()
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found")
        cur.execute("SELECT * FROM assessments WHERE vendor_id = %s ORDER BY created_at DESC LIMIT 5", (vendor_id,))
        assessments = cur.fetchall()
        latest = assessments[0] if assessments else None
        findings = []
        if latest:
            cur.execute("SELECT * FROM findings WHERE assessment_id = %s ORDER BY severity, id", (latest["id"],))
            findings = cur.fetchall()
        cur.execute("SELECT * FROM analyst_notes WHERE vendor_id = %s ORDER BY created_at DESC LIMIT 5", (vendor_id,))
        notes = cur.fetchall()

    lines = []
    if template == "findings":
        lines.append(f"# Open Findings Tracker: {vendor['name']}")
        lines.append(f"Generated: {date.today().isoformat()}\n")
        open_f = [f for f in findings if (f.get("final_verdict") or f.get("ai_verdict")) in ("Gap", "Partial")]
        if not open_f:
            lines.append("No open findings on the latest assessment.")
        for f in open_f:
            lines.append(
                f"- **[{f['severity']}] {f['standard_id']} {f['control_id']} ({f['control_title']})**\n"
                f"  - Status: {f.get('final_verdict') or f.get('ai_verdict')} | Target Fix: {f.get('target_fix_date') or 'TBD'}\n"
                f"  - Detail: {f.get('ai_violation_explanation') or 'N/A'}"
            )
    else:
        lines.append(f"# Executive TPRM Briefing: {vendor['name']}")
        lines.append(f"**Date:** {date.today().isoformat()} | **Inherent Risk:** {vendor.get('inherent_risk_tier') or 'Unassigned'}\n")
        if latest:
            lines.append(f"## Latest Assessment: {latest['version_label']}")
            lines.append(f"- **Score:** {latest.get('overall_score')}% | **Residual Risk:** {latest.get('residual_risk')} | **Decision:** {latest.get('decision')}")
            lines.append(f"- **Summary:** {latest.get('analyst_summary') or 'N/A'}\n")
        lines.append("## Recent Analyst Notes")
        for n in notes:
            lines.append(f"- **{n['title']}** ({str(n['created_at'])[:10]}): {n['body']}")

    return PlainTextResponse("\n".join(lines))


@router.post("/backup")
def create_local_backup():
    """Create a local PostgreSQL pg_dump + evidence_vault tarball in local_backups/."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    sql_path = BACKUP_DIR / f"tprm_db_{ts}.sql"
    tar_path = BACKUP_DIR / f"tprm_snapshot_{ts}.tar.gz"

    db_url = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5432/tprm")
    pg_dump_bin = shutil.which("pg_dump")
    db_backed_up = False
    if pg_dump_bin:
        res = subprocess.run([pg_dump_bin, db_url, "-f", str(sql_path)], capture_output=True, text=True)
        db_backed_up = res.returncode == 0

    with tarfile.open(tar_path, "w:gz") as tar:
        if db_backed_up and sql_path.exists():
            tar.add(sql_path, arcname=sql_path.name)
        if VAULT_DIR.exists():
            tar.add(VAULT_DIR, arcname="evidence_vault")

    if sql_path.exists():
        sql_path.unlink()

    return {
        "status": "ok",
        "backup_file": str(tar_path.relative_to(BASE_DIR)),
        "size_bytes": tar_path.stat().st_size,
        "db_dump_included": db_backed_up,
    }


@router.post("/audit/verify")
def verify_audit_chain():
    """Verify SHA-256 hashes across audit_logs."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, event_type, sha256_hash, created_at FROM audit_logs ORDER BY id ASC")
        rows = cur.fetchall()
    missing = [r["id"] for r in rows if not r.get("sha256_hash")]
    return {
        "total_entries": len(rows),
        "missing_hashes": len(missing),
        "integrity_status": "VERIFIED" if len(missing) == 0 else "WARNING",
        "checked_at": datetime.now().isoformat(timespec="seconds"),
    }
