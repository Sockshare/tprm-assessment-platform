import subprocess
import sys
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import requests

from db import get_conn
from risk_engine import sync_tpra_safely

router = APIRouter(prefix="/api/admin", tags=["admin"])

MANAGED_TABLES = [
    "vendors",
    "assessments",
    "findings",
    "evidence_files",
    "assessment_jobs",
    "questionnaire_templates",
    "questionnaire_responses",
    "audit_logs",
]


class ContextUpdateRequest(BaseModel):
    model: str = 'qwen3:8b'


class WipeRequest(BaseModel):
    include_audit_logs: bool = False
    include_templates: bool = False


def _existing_tables(cur) -> list[str]:
    cur.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
        """
    )
    return [row["table_name"] for row in cur.fetchall()]


@router.get("/stats")
def get_admin_stats():
    counts = {}
    with get_conn() as conn, conn.cursor() as cur:
        existing = set(_existing_tables(cur))
        for tbl in MANAGED_TABLES:
            if tbl in existing:
                cur.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}")
                counts[tbl] = cur.fetchone()["cnt"]

    ollama_ok = False
    try:
        r = requests.get("http://127.0.0.1:11434/api/tags", timeout=1.5)
        ollama_ok = r.status_code == 200
    except Exception:
        ollama_ok = False

    return {
        "database": "connected",
        "ollama": "online" if ollama_ok else "offline",
        "table_counts": counts,
    }


@router.post("/wipe")
def wipe_data(req: WipeRequest):
    # DELETE, not TRUNCATE ... CASCADE: truncating vendors would also empty every table that references it
    # (contracts, incidents, firewall, IAM, the risk register). DELETE honours each ON DELETE rule instead.
    # Ids are not reset, so register rows can never point at a different record that reused an id.
    targets = ["findings", "assessments", "questionnaire_responses", "vendors"]
    if req.include_templates:
        targets.append("questionnaire_templates")

    wiped = []
    with get_conn() as conn, conn.cursor() as cur:
        existing = set(_existing_tables(cur))
        if "audit_logs" in existing:
            if req.include_audit_logs:
                cur.execute("DELETE FROM audit_logs")
                wiped.append("audit_logs")
            else:
                # audit_logs cascades from vendors and assessments; detach the rows so the history survives.
                cur.execute("UPDATE audit_logs SET vendor_id = NULL, assessment_id = NULL")
        for tbl in targets:
            if tbl in existing:
                cur.execute(f"DELETE FROM {tbl}")
                wiped.append(tbl)
        conn.commit()

    sync_tpra_safely()
    return {
        "status": "wiped",
        "tables_cleared": wiped,
    }


@router.post("/seed")
def seed_demo_data():
    script = Path(__file__).parent / "seed_demo.py"
    if not script.exists():
        raise HTTPException(status_code=404, detail="seed_demo.py not found")

    env = {"PYTHONPATH": str(Path(__file__).parent)}
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        env={**dict(__import__("os").environ), **env},
    )
    if result.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail=result.stderr.strip() or result.stdout.strip() or "Seed failed",
        )
    return {"status": "seeded", "output": result.stdout.strip()}


@router.post("/generate-detail-context")
def generate_detail_context(req: ContextUpdateRequest | None = None, model: str = "qwen3:8b"):
    model = (req.model if req and req.model else model)
    import json
    from datetime import datetime, timezone

    snapshot = {}
    with get_conn() as conn, conn.cursor() as cur:
        existing = set(_existing_tables(cur))

        queries = {
            "vendors": "SELECT * FROM vendors ORDER BY id ASC",
            "assessments": "SELECT * FROM assessments ORDER BY id DESC",
            "findings": "SELECT * FROM findings ORDER BY id ASC",
            "evidence_files": "SELECT id, vendor_id, filename, sha256_hash, uploaded_at FROM evidence_files ORDER BY id DESC LIMIT 50",
            "questionnaire_templates": "SELECT id, name, description FROM questionnaire_templates ORDER BY id ASC",
            "questionnaire_responses": "SELECT * FROM questionnaire_responses ORDER BY id DESC LIMIT 50",
            "audit_logs_recent": "SELECT id, actor, action, entity_type, entity_id, created_at FROM audit_logs ORDER BY id DESC LIMIT 40",
        }

        for key, sql in queries.items():
            tbl = "audit_logs" if key == "audit_logs_recent" else key
            if tbl in existing:
                try:
                    cur.execute(sql)
                    snapshot[key] = cur.fetchall()
                except Exception:
                    conn.rollback()
                    snapshot[key] = []

    raw_json = json.dumps(snapshot, default=str)
    # Keep prompt payload well within local context window while preserving full breadth
    if len(raw_json) > 48000:
        raw_json = raw_json[:48000] + "... [truncated]"

    system_prompt = (
        "You are the Principal Enterprise TPRM & GRC Architect. "
        "Synthesize the provided PostgreSQL database snapshot into a comprehensive, authoritative "
        "Master Living Context Document in Markdown. This document will be injected into future "
        "AI Insights conversations so the assistant knows EVERYTHING about the platform.\n\n"
        "Cover every section thoroughly with concrete names, IDs, scores, and counts:\n"
        "1. Executive Portfolio Overview (total vendors, tier distribution, overall compliance posture)\n"
        "2. Vendor & Application Inventory (each vendor's tier, delivery model, data types, business owner, subprocessors)\n"
        "3. Assessments & Compliance Scores (every assessment, frameworks evaluated, scores, residual risk, decisions)\n"
        "4. Critical/High Risks, Open Gaps & Remediation (specific control IDs, severities, target fix dates, HITL overrides)\n"
        "5. Approved Risk Exceptions & Compensating Controls (owners, expiration dates, compensating controls)\n"
        "6. Evidence, Questionnaires & Governance Audit Activity (uploaded evidence, active questionnaires, recent audit trail)\n"
        "7. Key Risk Themes & Recommended Priorities (4th-party concentration, overdue items, immediate next actions)"
    )

    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"Generate the complete Master Living Context Document from this live TPRM database snapshot:\n\n{raw_json}",
            },
        ],
    }

    try:
        resp = requests.post("http://127.0.0.1:11434/api/chat", json=payload, timeout=300)
        resp.raise_for_status()
        data = resp.json()
        content_md = (data.get("message", {}).get("content") or "").strip()
        if not content_md:
            raise ValueError("Ollama returned an empty response")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Ollama generation failed: {exc}")

    now_iso = datetime.now(timezone.utc).isoformat()
    header = f"<!-- Generated by {model} at {now_iso} -->\n\n"
    full_doc = header + content_md

    # Persist into the living_context table used by /api/living-context?scope=global
    saved_table = None
    with get_conn() as conn, conn.cursor() as cur:
        existing = set(_existing_tables(cur))
        ctx_table = next((t for t in ("living_context", "living_contexts") if t in existing), None)
        if ctx_table:
            cur.execute(f"SELECT id FROM {ctx_table} WHERE scope = %s LIMIT 1", ("global",))
            row = cur.fetchone()
            if row:
                cur.execute(
                    f"UPDATE {ctx_table} SET content_md = %s, updated_at = NOW() WHERE id = %s",
                    (full_doc, row["id"]),
                )
            else:
                cur.execute(
                    f"INSERT INTO {ctx_table} (scope, content_md) VALUES (%s, %s)",
                    ("global", full_doc),
                )
            conn.commit()
            saved_table = ctx_table

    import hashlib
    sha256_hash = hashlib.sha256(full_doc.encode("utf-8")).hexdigest()
    token_estimate = max(1, len(full_doc) // 4)
    return {
        "status": "ok",
        "model": model,
        "saved_table": saved_table,
        "generated_at": now_iso,
        "chars": len(full_doc),
        "token_estimate": token_estimate,
        "sha256_hash": sha256_hash,
        "content_md": full_doc,
    }
