import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from db import get_conn
from engine import load_standards_catalog
from risk_engine import sync_tpra_safely

router = APIRouter(tags=["assessment-jobs"])

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"

# In-memory job tracker (single-node local TPRM server)
JOBS: Dict[str, Dict[str, Any]] = {}
JOBS_LOCK = threading.Lock()


class AsyncDocIn(BaseModel):
    filename: str = "evidence.txt"
    doc_type: str = "Security Policy"
    content_text: str
    evidence_date: Optional[str] = None
    expiration_date: Optional[str] = None
    bridge_letter_required: bool = False


class AsyncAssessmentIn(BaseModel):
    version_label: str = "v1 - Async Assessment"
    standards_selected: List[str]
    model_used: str = "qwen3:8b"
    actor: str = "Julian Morrisette"
    documents: List[AsyncDocIn]


def _evaluate_control_ollama(model: str, control: Dict[str, Any], evidence_text: str) -> Dict[str, str]:
    prompt = (
        "You are an enterprise TPRM compliance auditor. Evaluate the vendor evidence against the control below.\n"
        "Respond ONLY with valid JSON containing keys: verdict (Met, Partial, Gap, or N/A), "
        "location (short section/page reference), evidence_quote (short quote or 'None'), "
        "explanation (1-2 concise sentences).\n\n"
        f"Control ID: {control.get('control_id')}\n"
        f"Title: {control.get('title')}\n"
        f"Requirement: {control.get('requirement')}\n\n"
        f"Vendor Evidence (truncated to 12000 chars):\n{evidence_text[:12000]}"
    )
    try:
        resp = requests.post(
            OLLAMA_URL,
            json={"model": model, "prompt": prompt, "stream": False, "format": "json"},
            timeout=120,
        )
        resp.raise_for_status()
        raw = resp.json().get("response", "{}")
        parsed = json.loads(raw)
        verdict = parsed.get("verdict", "Gap")
        if verdict not in ("Met", "Partial", "Gap", "N/A"):
            verdict = "Gap"
        return {
            "verdict": verdict,
            "location": str(parsed.get("location", "Submitted Packet"))[:250],
            "evidence_quote": str(parsed.get("evidence_quote", ""))[:500],
            "explanation": str(parsed.get("explanation", "Evaluated by Ollama."))[:1000],
        }
    except Exception as exc:
        return {
            "verdict": "Gap",
            "location": "Evaluation Error",
            "evidence_quote": "",
            "explanation": f"Ollama evaluation fallback: {exc}",
        }


def _run_job(job_id: str, vendor_id: int, payload: AsyncAssessmentIn):
    catalog = load_standards_catalog()
    controls_to_eval = []
    for std_id in payload.standards_selected:
        std = catalog.get(std_id)
        if not std:
            continue
        for ctrl in std.get("controls", []):
            controls_to_eval.append((std_id, ctrl))

    total = len(controls_to_eval)
    with JOBS_LOCK:
        JOBS[job_id]["status"] = "running"
        JOBS[job_id]["total_controls"] = total

    combined_evidence = "\n\n".join(
        f"=== {d.filename} ({d.doc_type}) ===\n{d.content_text}" for d in payload.documents
    )

    try:
        # 1. Create the assessment shell & store evidence documents
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO assessments
                    (vendor_id, version_label, standards_selected, model_used, overall_score, residual_risk, analyst_summary, decision)
                VALUES (%s, %s, %s, %s, 0, 'Pending', 'Async Ollama evaluation in progress...', 'Pending')
                RETURNING id
                """,
                (vendor_id, payload.version_label, payload.standards_selected, payload.model_used),
            )
            assessment_id = cur.fetchone()["id"]

            for d in payload.documents:
                cur.execute(
                    """
                    INSERT INTO evidence_documents
                        (assessment_id, filename, doc_type, content_text, evidence_date, expiration_date, bridge_letter_required)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        assessment_id,
                        d.filename,
                        d.doc_type,
                        d.content_text,
                        d.evidence_date or None,
                        d.expiration_date or None,
                        d.bridge_letter_required,
                    ),
                )
            conn.commit()

        with JOBS_LOCK:
            JOBS[job_id]["assessment_id"] = assessment_id

        # 2. Evaluate each control sequentially & save incrementally
        score_sum = 0.0
        scored_count = 0
        open_critical_or_high = 0

        for idx, (std_id, ctrl) in enumerate(controls_to_eval, start=1):
            with JOBS_LOCK:
                if JOBS[job_id].get("cancel_requested"):
                    JOBS[job_id]["status"] = "cancelled"
                    return
                JOBS[job_id]["current_control"] = f"{std_id} {ctrl.get('control_id')} — {ctrl.get('title', '')}"

            res = _evaluate_control_ollama(payload.model_used, ctrl, combined_evidence)
            verdict = res["verdict"]
            severity = ctrl.get("default_severity", "Medium")
            sla_days = int(ctrl.get("sla_days", 30))
            target_fix = (datetime.now(timezone.utc) + timedelta(days=sla_days)).date().isoformat() if verdict in ("Gap", "Partial") else None

            if verdict == "Met":
                score_sum += 1.0
                scored_count += 1
            elif verdict == "Partial":
                score_sum += 0.5
                scored_count += 1
                if severity in ("Critical", "High"):
                    open_critical_or_high += 1
            elif verdict == "Gap":
                scored_count += 1
                if severity in ("Critical", "High"):
                    open_critical_or_high += 1

            with get_conn() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO findings
                        (assessment_id, standard_id, control_id, control_title, severity,
                         ai_verdict, ai_location, ai_evidence_quote, ai_violation_explanation,
                         final_verdict, evidence_present, remediation_sla_days, target_fix_date)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        assessment_id,
                        std_id,
                        ctrl.get("control_id", ""),
                        ctrl.get("title", ""),
                        severity,
                        verdict,
                        res["location"],
                        res["evidence_quote"],
                        res["explanation"],
                        verdict,
                        verdict == "Met",
                        sla_days,
                        target_fix,
                    ),
                )
                conn.commit()

            with JOBS_LOCK:
                JOBS[job_id]["completed_controls"] = idx

        # 3. Finalize overall score & residual risk
        overall_score = round((score_sum / scored_count) * 100) if scored_count > 0 else 100
        if open_critical_or_high >= 3 or overall_score < 50:
            residual_risk = "Critical"
        elif open_critical_or_high >= 1 or overall_score < 75:
            residual_risk = "High"
        elif overall_score < 90:
            residual_risk = "Medium"
        else:
            residual_risk = "Low"

        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE assessments
                SET overall_score = %s,
                    residual_risk = %s,
                    analyst_summary = %s
                WHERE id = %s
                """,
                (
                    overall_score,
                    residual_risk,
                    f"Completed async evaluation of {total} controls using {payload.model_used}.",
                    assessment_id,
                ),
            )
            conn.commit()

        sync_tpra_safely(vendor_id)

        with JOBS_LOCK:
            JOBS[job_id]["status"] = "completed"
            JOBS[job_id]["current_control"] = "Done"

    except Exception as exc:
        with JOBS_LOCK:
            JOBS[job_id]["status"] = "failed"
            JOBS[job_id]["error"] = str(exc)


@router.post("/api/vendors/{vendor_id}/assessments/async")
def start_async_assessment(vendor_id: int, payload: AsyncAssessmentIn):
    job_id = str(uuid.uuid4())
    with JOBS_LOCK:
        JOBS[job_id] = {
            "job_id": job_id,
            "vendor_id": vendor_id,
            "status": "queued",
            "total_controls": 0,
            "completed_controls": 0,
            "current_control": "Initializing...",
            "assessment_id": None,
            "error": None,
            "cancel_requested": False,
        }
    t = threading.Thread(target=_run_job, args=(job_id, vendor_id, payload), daemon=True)
    t.start()
    return {"job_id": job_id, "status": "queued"}


@router.get("/api/assessment-jobs/{job_id}")
def get_job_status(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Assessment job not found")
        return dict(job)


@router.post("/api/assessment-jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Assessment job not found")
        job["cancel_requested"] = True
        return {"job_id": job_id, "status": "cancelling"}
