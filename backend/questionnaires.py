from typing import List, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from db import get_conn

router = APIRouter(prefix="/api/questionnaires", tags=["questionnaires"])


class TemplateCreate(BaseModel):
    name: str
    client_org: str = ""
    questionnaire_type: str = "External Vendor"
    mapped_standards: List[str] = []
    description: str = ""


class QuestionItem(BaseModel):
    section: str = "General"
    question_number: str = ""
    question_text: str
    response_type: str = "Yes/No/Partial"
    mapped_standard_id: str = ""
    mapped_control_id: str = ""
    expected_evidence: str = ""
    severity: str = "Medium"


class BulkQuestionsIn(BaseModel):
    questions: List[QuestionItem]


class ResponseItem(BaseModel):
    question_id: int
    answer_status: str = "Pending"
    answer_text: str = ""
    evidence_notes: str = ""
    responded_by: str = ""


class BulkResponsesIn(BaseModel):
    responses: List[ResponseItem]


@router.get("")
def list_templates():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT t.id, t.name, t.client_org, t.questionnaire_type,
                   t.mapped_standards, t.description, t.created_at,
                   COUNT(q.id) AS question_count
            FROM questionnaire_templates t
            LEFT JOIN questionnaire_questions q ON q.template_id = t.id
            GROUP BY t.id
            ORDER BY t.created_at DESC
            """
        )
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        return [(dict(r) if isinstance(r, dict) else dict(zip(cols, r))) for r in rows]


@router.post("")
def create_template(payload: TemplateCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO questionnaire_templates
                (name, client_org, questionnaire_type, mapped_standards, description)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id, name, client_org, questionnaire_type, mapped_standards, description, created_at
            """,
            (
                payload.name.strip(),
                payload.client_org.strip(),
                payload.questionnaire_type,
                payload.mapped_standards,
                payload.description.strip(),
            ),
        )
        row = cur.fetchone()
        cols = [d[0] for d in cur.description]
        conn.commit()
        result = (dict(row) if isinstance(row, dict) else dict(zip(cols, row)))
        result["question_count"] = 0
        return result


@router.get("/{template_id}")
def get_template(template_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, name, client_org, questionnaire_type, mapped_standards, description, created_at FROM questionnaire_templates WHERE id = %s",
            (template_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Questionnaire template not found")
        t_cols = [d[0] for d in cur.description]
        template = (dict(row) if isinstance(row, dict) else dict(zip(t_cols, row)))

        cur.execute(
            """
            SELECT id, template_id, section, question_number, question_text,
                   response_type, mapped_standard_id, mapped_control_id,
                   expected_evidence, severity, sort_order
            FROM questionnaire_questions
            WHERE template_id = %s
            ORDER BY sort_order ASC, id ASC
            """,
            (template_id,),
        )
        q_cols = [d[0] for d in cur.description]
        template["questions"] = [(dict(r) if isinstance(r, dict) else dict(zip(q_cols, r))) for r in cur.fetchall()]
        return template


@router.post("/{template_id}/questions/bulk")
def add_questions_bulk(template_id: int, payload: BulkQuestionsIn):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COALESCE(MAX(sort_order), 0) FROM questionnaire_questions WHERE template_id = %s", (template_id,))
        order = cur.fetchone()[0]
        inserted = []
        for q in payload.questions:
            if not q.question_text.strip():
                continue
            order += 1
            cur.execute(
                """
                INSERT INTO questionnaire_questions
                    (template_id, section, question_number, question_text, response_type,
                     mapped_standard_id, mapped_control_id, expected_evidence, severity, sort_order)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, section, question_number, question_text, response_type,
                          mapped_standard_id, mapped_control_id, expected_evidence, severity, sort_order
                """,
                (
                    template_id,
                    q.section.strip() or "General",
                    q.question_number.strip() or f"Q{order}",
                    q.question_text.strip(),
                    q.response_type,
                    q.mapped_standard_id.strip(),
                    q.mapped_control_id.strip(),
                    q.expected_evidence.strip(),
                    q.severity,
                    order,
                ),
            )
            cols = [d[0] for d in cur.description]
            inserted.append(dict(zip(cols, cur.fetchone())))
        conn.commit()
        return {"added": len(inserted), "questions": inserted}


@router.delete("/{template_id}")
def delete_template(template_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM questionnaire_templates WHERE id = %s RETURNING id", (template_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Template not found")
        conn.commit()
        return {"deleted": template_id}


@router.get("/{template_id}/responses/{vendor_id}")
def get_vendor_responses(template_id: int, vendor_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT question_id, answer_status, answer_text, evidence_notes, responded_by, updated_at
            FROM questionnaire_responses
            WHERE template_id = %s AND vendor_id = %s
            """,
            (template_id, vendor_id),
        )
        cols = [d[0] for d in cur.description]
        return [(dict(r) if isinstance(r, dict) else dict(zip(cols, r))) for r in cur.fetchall()]


@router.put("/{template_id}/responses/{vendor_id}")
def save_vendor_responses(template_id: int, vendor_id: int, payload: BulkResponsesIn):
    with get_conn() as conn, conn.cursor() as cur:
        for r in payload.responses:
            cur.execute(
                """
                INSERT INTO questionnaire_responses
                    (vendor_id, template_id, question_id, answer_status, answer_text, evidence_notes, responded_by, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (vendor_id, template_id, question_id)
                DO UPDATE SET
                    answer_status = EXCLUDED.answer_status,
                    answer_text = EXCLUDED.answer_text,
                    evidence_notes = EXCLUDED.evidence_notes,
                    responded_by = EXCLUDED.responded_by,
                    updated_at = NOW()
                """,
                (
                    vendor_id,
                    template_id,
                    r.question_id,
                    r.answer_status,
                    r.answer_text,
                    r.evidence_notes,
                    r.responded_by,
                ),
            )
        conn.commit()
        return {"saved": len(payload.responses)}
