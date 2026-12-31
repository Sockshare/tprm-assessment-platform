import csv
import hashlib
import io
import json
import os
from datetime import date, timedelta
from typing import Optional
import requests
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from db import get_conn
from risk_engine import sync_tpra_safely
from rag_engine import hybrid_search

router = APIRouter(prefix="/api/questionnaires", tags=["questionnaires"])

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
ASSESS_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:8b")

AVAILABLE_STANDARDS = [
    {"id": "SOC2", "label": "SOC 2 Type II"},
    {"id": "NIST_800_53", "label": "NIST 800-53"},
    {"id": "NIST_800_171", "label": "NIST 800-171"},
    {"id": "CMMC_L1", "label": "CMMC Level 1"},
    {"id": "CMMC_L2", "label": "CMMC Level 2"},
    {"id": "ISO_27001", "label": "ISO 27001"},
    {"id": "PCI_DSS", "label": "PCI-DSS"},
    {"id": "GDPR", "label": "GDPR"},
    {"id": "HIPAA", "label": "HIPAA"},
    {"id": "AI_GOVERNANCE", "label": "AI Governance"},
]


class QuestionItemIn(BaseModel):
    section: str = "General Security"
    question_number: str = ""
    question_text: str
    response_type: str = "Yes/No/Partial + Narrative"
    mapped_standard_id: str = "SOC2"
    mapped_control_id: str = ""
    evidence_required: bool = False
    expected_evidence: str = ""
    severity: str = "Medium"


class FullQuestionnaireCreate(BaseModel):
    name: str
    client_org: str = "Internal"
    questionnaire_type: str = "Custom Vendor Security"
    mapped_standards: list[str]
    description: str = ""
    questions: list[QuestionItemIn]


class AssessQuestionnaireRequest(BaseModel):
    vendor_id: int
    model: str = ASSESS_MODEL
    actor: str = "TPRM Analyst"


def _sha256_json(obj: dict) -> str:
    canonical = json.dumps(obj, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


@router.get("/standards-catalog")
def get_standards_catalog():
    return AVAILABLE_STANDARDS


@router.get("/templates-ext")
def list_templates_with_counts():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT t.*,
                   COUNT(q.id)::int AS question_count,
                   COALESCE(SUM(CASE WHEN q.evidence_required THEN 1 ELSE 0 END), 0)::int AS evidence_slot_count
            FROM questionnaire_templates t
            LEFT JOIN questionnaire_questions q ON q.template_id = t.id
            GROUP BY t.id
            ORDER BY t.client_org ASC, t.id DESC
        """)
        return cur.fetchall()


@router.post("/templates-ext/full")
def create_full_questionnaire(payload: FullQuestionnaireCreate):
    """Create a questionnaire template, formally bind toggled standards, and log to audit_logs."""
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Questionnaire name is required")
    if not payload.mapped_standards:
        raise HTTPException(status_code=400, detail="Select at least one compliance standard")
    valid_qs = [q for q in payload.questions if q.question_text.strip()]
    if not valid_qs:
        raise HTTPException(status_code=400, detail="At least one question with text is required")

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO questionnaire_templates
                (name, client_org, questionnaire_type, mapped_standards, description)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                payload.name.strip(),
                payload.client_org.strip() or "Internal",
                payload.questionnaire_type.strip() or "Custom Vendor Security",
                payload.mapped_standards,
                payload.description.strip(),
            ),
        )
        tpl = cur.fetchone()

        default_std = payload.mapped_standards[0]
        for idx, q in enumerate(valid_qs, start=1):
            q_num = q.question_number.strip() or f"Q-{idx:03d}"
            cur.execute(
                """
                INSERT INTO questionnaire_questions
                    (template_id, section, question_number, question_text, response_type,
                     mapped_standard_id, mapped_control_id, evidence_required, expected_evidence,
                     severity, sort_order)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    tpl["id"],
                    q.section.strip() or "General Security",
                    q_num,
                    q.question_text.strip(),
                    q.response_type.strip() or "Yes/No/Partial + Narrative",
                    q.mapped_standard_id.strip() or default_std,
                    q.mapped_control_id.strip(),
                    bool(q.evidence_required),
                    q.expected_evidence.strip(),
                    q.severity.strip() or "Medium",
                    idx,
                ),
            )

        after_state = {
            "template_id": tpl["id"],
            "name": tpl["name"],
            "client_org": tpl["client_org"],
            "mapped_standards": payload.mapped_standards,
            "question_count": len(valid_qs),
        }
        cur.execute(
            """
            INSERT INTO audit_logs
                (vendor_id, assessment_id, actor, event_type, before_state, after_state, reason, sha256_hash)
            VALUES (NULL, NULL, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
            """,
            (
                "TPRM Analyst",
                "QUESTIONNAIRE_STANDARDS_BOUND",
                json.dumps({}),
                json.dumps(after_state),
                f"Formally bound standards {', '.join(payload.mapped_standards)} to questionnaire '{tpl['name']}'",
                _sha256_json(after_state),
            ),
        )
        conn.commit()
        return {"template": tpl, "inserted_questions": len(valid_qs)}


@router.delete("/templates-ext/{template_id}")
def delete_template_ext(template_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM questionnaire_responses WHERE template_id = %s", (template_id,))
        cur.execute("DELETE FROM questionnaire_questions WHERE template_id = %s", (template_id,))
        cur.execute("DELETE FROM questionnaire_templates WHERE id = %s RETURNING id", (template_id,))
        deleted = cur.fetchone()
        conn.commit()
        if not deleted:
            raise HTTPException(status_code=404, detail="Template not found")
        return {"deleted_id": template_id}


@router.get("/templates-ext/{template_id}/questions")
def get_template_questions(template_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT * FROM questionnaire_questions
            WHERE template_id = %s
            ORDER BY sort_order ASC, id ASC
            """,
            (template_id,),
        )
        return cur.fetchall()


@router.get("/templates-ext/{template_id}/export-csv")
def export_vendor_questionnaire_csv(template_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT name, client_org FROM questionnaire_templates WHERE id = %s", (template_id,))
        tpl = cur.fetchone()
        if not tpl:
            raise HTTPException(status_code=404, detail="Template not found")

        cur.execute(
            """
            SELECT question_number, section, question_text, evidence_required, expected_evidence
            FROM questionnaire_questions
            WHERE template_id = %s
            ORDER BY sort_order ASC, id ASC
            """,
            (template_id,),
        )
        rows = cur.fetchall()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "question_number",
        "section",
        "question_text",
        "evidence_required",
        "expected_evidence",
        "answer_status",
        "answer_text",
        "evidence_notes",
    ])
    for r in rows:
        writer.writerow([
            r["question_number"],
            r["section"],
            r["question_text"],
            "Yes" if r.get("evidence_required") else "Optional",
            r["expected_evidence"] or "",
            "",
            "",
            "",
        ])

    buf.seek(0)
    safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in f"{tpl['client_org']}_{tpl['name']}")
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}_Questionnaire.csv"'},
    )


@router.post("/templates-ext/{template_id}/import-responses")
async def import_vendor_responses_csv(
    template_id: int,
    vendor_id: int = Form(...),
    responded_by: str = Form("Vendor Security Team"),
    assessment_id: Optional[int] = Form(None),
    file: UploadFile = File(...),
):
    raw = (await file.read()).decode("utf-8-sig", errors="ignore")
    reader = csv.DictReader(io.StringIO(raw))

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, question_number, question_text FROM questionnaire_questions WHERE template_id = %s",
            (template_id,),
        )
        q_rows = cur.fetchall()
        by_num = {(r["question_number"] or "").strip().lower(): r["id"] for r in q_rows}
        by_text = {(r["question_text"] or "").strip().lower(): r["id"] for r in q_rows}

        ingested = 0
        skipped = 0
        for row in reader:
            norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            q_id = by_num.get(norm.get("question_number", "").lower()) or by_text.get(norm.get("question_text", "").lower())
            if not q_id:
                skipped += 1
                continue

            cur.execute(
                "DELETE FROM questionnaire_responses WHERE vendor_id = %s AND template_id = %s AND question_id = %s",
                (vendor_id, template_id, q_id),
            )
            cur.execute(
                """
                INSERT INTO questionnaire_responses
                    (vendor_id, template_id, question_id, assessment_id, answer_status,
                     answer_text, evidence_notes, responded_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    vendor_id,
                    template_id,
                    q_id,
                    assessment_id,
                    norm.get("answer_status") or "Answered",
                    norm.get("answer_text") or "",
                    norm.get("evidence_notes") or "",
                    responded_by,
                ),
            )
            ingested += 1

        conn.commit()

    return {"status": "ok", "ingested_responses": ingested, "skipped_rows": skipped}


@router.post("/templates-ext/{template_id}/assess")
def assess_questionnaire_with_llm(template_id: int, payload: AssessQuestionnaireRequest):
    """Run deterministic Ollama (temp=0) compliance analysis on vendor responses + RAG evidence and persist to assessments/findings."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM questionnaire_templates WHERE id = %s", (template_id,))
        tpl = cur.fetchone()
        if not tpl:
            raise HTTPException(status_code=404, detail="Questionnaire template not found")

        cur.execute("SELECT id, name, inherent_risk_tier FROM vendors WHERE id = %s", (payload.vendor_id,))
        vendor = cur.fetchone()
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found")

        cur.execute(
            """
            SELECT q.id AS question_id, q.question_number, q.section, q.question_text,
                   q.mapped_standard_id, q.mapped_control_id, q.severity,
                   q.evidence_required, q.expected_evidence,
                   r.answer_status, r.answer_text, r.evidence_notes, r.responded_by
            FROM questionnaire_questions q
            LEFT JOIN questionnaire_responses r
              ON r.question_id = q.id AND r.vendor_id = %s AND r.template_id = %s
            WHERE q.template_id = %s
            ORDER BY q.sort_order ASC, q.id ASC
            """,
            (payload.vendor_id, template_id, template_id),
        )
        qa_rows = cur.fetchall()
        if not qa_rows:
            raise HTTPException(status_code=400, detail="Questionnaire has no questions to assess")

    standards = tpl.get("mapped_standards") or ["SOC2"]

    # Pull supporting vendor evidence chunks from pgvector Hybrid RAG
    rag_query = f"{vendor['name']} {' '.join(standards)} security controls encryption access logging"
    rag_chunks = hybrid_search(rag_query, vendor_id=payload.vendor_id, top_k=6)
    rag_context = "\n\n".join(
        f"[Evidence File: {c['filename']} | Chunk {c['chunk_index'] + 1}]\n{c['chunk_text']}"
        for c in rag_chunks
    ) or "No uploaded evidence documents indexed for this vendor."

    qa_block = json.dumps(
        [
            {
                "question_number": r["question_number"],
                "section": r["section"],
                "question_text": r["question_text"],
                "mapped_standard": r["mapped_standard_id"] or standards[0],
                "mapped_control_id": r["mapped_control_id"] or r["question_number"],
                "severity": r["severity"] or "Medium",
                "evidence_required": bool(r["evidence_required"]),
                "expected_evidence": r["expected_evidence"] or "",
                "vendor_answer_status": r["answer_status"] or "No Response",
                "vendor_answer_text": r["answer_text"] or "",
                "vendor_evidence_notes": r["evidence_notes"] or "",
            }
            for r in qa_rows
        ],
        indent=2,
    )

    prompt = f"""You are a Senior TPRM & Compliance Auditor performing a formal, deterministic assessment.
Vendor: {vendor['name']} (Inherent Risk: {vendor.get('inherent_risk_tier') or 'Unknown'})
Questionnaire: {tpl['name']} ({tpl['client_org']})
Formally Bound Compliance Standards: {', '.join(standards)}

### Vendor Questionnaire Responses:
{qa_block}

### Supporting Vendor Evidence Excerpts (from pgvector RAG):
{rag_context}

### Evaluation Rules:
1. Evaluate EVERY question strictly against the bound compliance standards ({', '.join(standards)}).
2. Verdict must be one of: "Pass", "Partial", or "Gap".
   - If the vendor answered "No", "No Response", or failed to provide required evidence, mark "Gap" (or "Partial" if mitigating controls exist).
3. Return ONLY valid JSON with this exact schema:
{{
  "analyst_summary": "2-4 sentence executive summary of overall posture and key gaps.",
  "findings": [
    {{
      "question_number": "Q-001",
      "standard_id": "SOC2",
      "control_id": "CC6.1",
      "control_title": "Short control title",
      "severity": "Critical|High|Medium|Low",
      "verdict": "Pass|Partial|Gap",
      "evidence_present": true,
      "evidence_quote": "Direct quote from vendor answer or evidence file",
      "violation_explanation": "Concrete gap analysis or compliance confirmation"
    }}
  ]
}}"""

    resp = requests.post(
        f"{OLLAMA_URL}/api/chat",
        json={
            "model": payload.model or ASSESS_MODEL,
            "stream": False,
            "think": False,
            "format": "json",
            "options": {"temperature": 0},
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=300,
    )
    resp.raise_for_status()
    raw_content = (resp.json().get("message", {}).get("content") or "").strip()
    try:
        parsed = json.loads(raw_content)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=502, detail=f"LLM returned invalid JSON: {e}")

    findings_out = parsed.get("findings") or []
    analyst_summary = (parsed.get("analyst_summary") or "Automated LLM questionnaire assessment completed.").strip()

    # Deterministic score & residual risk calculation
    total = max(len(findings_out), 1)
    pts = 0.0
    critical_gaps = 0
    high_gaps = 0
    for f in findings_out:
        v = (f.get("verdict") or "Gap").strip()
        sev = (f.get("severity") or "Medium").strip()
        if v == "Pass":
            pts += 1.0
        elif v == "Partial":
            pts += 0.5
        if v in ("Gap", "Partial") and sev == "Critical":
            critical_gaps += 1
        elif v in ("Gap", "Partial") and sev == "High":
            high_gaps += 1

    overall_score = round((pts / total) * 100.0, 1)
    if critical_gaps > 0 or overall_score < 60:
        residual_risk = "Critical"
        decision = "Conditional / Remediation Required"
    elif high_gaps > 0 or overall_score < 80:
        residual_risk = "High"
        decision = "Conditional Approval"
    elif overall_score < 92:
        residual_risk = "Medium"
        decision = "Approved with Monitoring"
    else:
        residual_risk = "Low"
        decision = "Approved"

    report_hash = _sha256_json({
        "vendor_id": payload.vendor_id,
        "template_id": template_id,
        "standards": standards,
        "score": overall_score,
        "findings": findings_out,
    })

    sla_map = {"Critical": 15, "High": 30, "Medium": 60, "Low": 90}
    today = date.today()

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assessments
                (vendor_id, version_label, standards_selected, model_used, overall_score,
                 residual_risk, analyst_summary, decision, report_hash)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                payload.vendor_id,
                f"Questionnaire: {tpl['name']}",
                standards,
                payload.model or ASSESS_MODEL,
                overall_score,
                residual_risk,
                analyst_summary,
                decision,
                report_hash,
            ),
        )
        assessment_id = cur.fetchone()["id"]

        for f in findings_out:
            verdict = (f.get("verdict") or "Gap").strip()
            sev = (f.get("severity") or "Medium").strip()
            sla_days = sla_map.get(sev, 60)
            target_fix = today + timedelta(days=sla_days) if verdict != "Pass" else None
            cur.execute(
                """
                INSERT INTO findings
                    (assessment_id, standard_id, control_id, control_title, severity,
                     ai_verdict, ai_location, ai_evidence_quote, ai_violation_explanation,
                     final_verdict, evidence_present, evidence_source_type,
                     remediation_sla_days, target_fix_date)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    assessment_id,
                    (f.get("standard_id") or standards[0]).strip(),
                    (f.get("control_id") or f.get("question_number") or "CTRL").strip(),
                    (f.get("control_title") or f.get("question_number") or "Questionnaire Control").strip(),
                    sev,
                    verdict,
                    f"Questionnaire: {tpl['name']} ({f.get('question_number') or ''})",
                    (f.get("evidence_quote") or "").strip(),
                    (f.get("violation_explanation") or "").strip(),
                    verdict,
                    bool(f.get("evidence_present", False)),
                    "Vendor Questionnaire + RAG",
                    sla_days,
                    target_fix,
                ),
            )

        # Link vendor responses to this assessment
        cur.execute(
            """
            UPDATE questionnaire_responses
            SET assessment_id = %s
            WHERE vendor_id = %s AND template_id = %s
            """,
            (assessment_id, payload.vendor_id, template_id),
        )

        # Write immutable SHA-256 audit log
        audit_payload = {
            "assessment_id": assessment_id,
            "vendor_id": payload.vendor_id,
            "template_id": template_id,
            "standards": standards,
            "overall_score": overall_score,
            "residual_risk": residual_risk,
            "findings_count": len(findings_out),
            "report_hash": report_hash,
        }
        cur.execute(
            """
            INSERT INTO audit_logs
                (vendor_id, assessment_id, actor, event_type, before_state, after_state, reason, sha256_hash)
            VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
            """,
            (
                payload.vendor_id,
                assessment_id,
                payload.actor,
                "LLM_QUESTIONNAIRE_ASSESSMENT",
                json.dumps({}),
                json.dumps(audit_payload),
                f"Automated {payload.model or ASSESS_MODEL} assessment of '{tpl['name']}' against {', '.join(standards)}",
                _sha256_json(audit_payload),
            ),
        )
        conn.commit()

    sync_tpra_safely(payload.vendor_id)

    return {
        "assessment_id": assessment_id,
        "vendor_name": vendor["name"],
        "overall_score": overall_score,
        "residual_risk": residual_risk,
        "decision": decision,
        "findings_count": len(findings_out),
        "report_hash": report_hash,
        "analyst_summary": analyst_summary,
    }
