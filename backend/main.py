import os
from datetime import date, timedelta
from typing import List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from contextlib import asynccontextmanager

from db import compute_sha256, get_conn, log_audit_event, rebuild_living_context
from engine import (
    DEFAULT_MODEL,
    calculate_assessment_metrics,
    chat_ai_insights,
    evaluate_control_with_ollama,
    index_evidence_bundle,
    load_standards_catalog,
)

load_dotenv()

from risk_engine import sweep_safely, sync_tpra_safely


@asynccontextmanager
async def lifespan(_: FastAPI):
    sweep_safely()
    yield


app = FastAPI(title="TPRM Assessment Platform API", version="1.0.0", lifespan=lifespan)

from workbench_ext import router as workbench_ext_router
app.include_router(workbench_ext_router)
from admin_metrics_ext import router as admin_metrics_router
app.include_router(admin_metrics_router)
from platform_core_ext import router as platform_core_router
app.include_router(platform_core_router)
from contracts_ext import router as contracts_router
app.include_router(contracts_router)
from internal_ops_ext import router as internal_ops_router
app.include_router(internal_ops_router)
from governance_ext import router as governance_router
app.include_router(governance_router)
from workspace_ext import router as workspace_router
app.include_router(workspace_router)


from questionnaires_ext import router as questionnaires_ext_router
app.include_router(questionnaires_ext_router)


cors_origins = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5174,http://127.0.0.1:5174").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# -------------------- Pydantic Schemas --------------------

class VendorCreate(BaseModel):
    name: str
    industry: str = ""
    delivery_model: str = "SaaS"
    lifecycle_status: str = "Intake"
    inherent_risk_tier: str = "Tier 2 - High"
    business_owner: str = ""
    business_purpose: str = ""
    data_types: List[str] = Field(default_factory=list)
    data_flow_method: str = ""
    system_integration: str = ""
    communication_style: str = ""
    exit_strategy: str = ""
    next_review_date: Optional[date] = None
    cod_received: bool = False
    notes: str = ""
    actor: str = "Analyst"


class ContactCreate(BaseModel):
    full_name: str
    email: str = ""
    phone: str = ""
    side: str = "External Vendor"
    role: str = ""
    notes: str = ""


class SubprocessorCreate(BaseModel):
    name: str
    purpose: str = ""
    data_shared: str = ""
    region: str = ""


class TriggerEventCreate(BaseModel):
    event_type: str
    description: str
    requires_reassessment: bool = True
    event_date: Optional[date] = None


class EvidenceDocInput(BaseModel):
    filename: str
    doc_type: str = "Security Policy"
    content_text: str
    evidence_date: Optional[date] = None
    expiration_date: Optional[date] = None
    bridge_letter_required: bool = False


class AssessmentRunRequest(BaseModel):
    version_label: str = "v1 - Onboarding"
    standards_selected: List[str]
    documents: List[EvidenceDocInput]
    model_used: str = DEFAULT_MODEL
    actor: str = "Analyst"


class FindingOverrideRequest(BaseModel):
    final_verdict: str  # Met | Partial | Gap | N/A
    evidence_present: bool = True
    evidence_source_type: str = "Phone Call / Verbal Attestation"
    analyst_explanation: str
    attested_by_contact_id: Optional[int] = None
    actor: str = "Analyst"


class FindingExceptionRequest(BaseModel):
    exception_approved: bool = True
    exception_owner: str
    compensating_control: str
    exception_expires_at: Optional[date] = None
    actor: str = "Analyst"


class GovernanceSignoffRequest(BaseModel):
    decision: str  # Approved | Approved with Conditions | Rejected
    decision_rationale: str
    analyst_signoff: str
    sponsor_signoff: str
    actor: str = "Analyst"


class FollowUpCreate(BaseModel):
    finding_id: Optional[int] = None
    owner_side: str = "External Vendor"
    assigned_contact_id: Optional[int] = None
    question: str
    required_artifact: str = ""
    due_date: Optional[date] = None
    next_followup_date: Optional[date] = None


class FollowUpUpdate(BaseModel):
    status: str
    response_notes: str = ""
    next_followup_date: Optional[date] = None


class AddendumCreate(BaseModel):
    clause_title: str
    rationale: str
    priority: str = "High"
    status: str = "Required"


class AddendumStatusUpdate(BaseModel):
    status: str


class AIInsightsRequest(BaseModel):
    prompt: str
    scope: str = "global"  # global | vendor
    vendor_id: Optional[int] = None
    model: str = DEFAULT_MODEL


# -------------------- Health & Standards Library --------------------

@app.get("/api/health")
def health_check():
    return {"status": "ok", "default_model": DEFAULT_MODEL}


@app.get("/api/standards/index")
def get_standards_index():
    """Lightweight list of standards for selectors: everything except the controls themselves."""
    index = []
    for std_id, std in load_standards_catalog().items():
        controls = std["controls"]
        index.append({
            "standard_id": std_id,
            **{k: std[k] for k in ("name", "version", "category", "source")},
            "control_count": len(controls),
            "control_families": list(dict.fromkeys(c["control_family"] for c in controls)),
            "baseline_tags": list(dict.fromkeys(t for c in controls for t in c["baseline_tags"])),
        })
    return index


@app.get("/api/standards")
def get_standards(
    search: Optional[str] = None,
    delivery_model: Optional[str] = None,
    standard_id: Optional[str] = None,
    control_family: Optional[str] = None,
    baseline_tag: Optional[str] = None,
):
    catalog = load_standards_catalog()
    if standard_id:
        if standard_id not in catalog:
            raise HTTPException(status_code=404, detail=f"Unknown standard: {standard_id}")
        catalog = {standard_id: catalog[standard_id]}

    q = (search or "").lower().strip()
    if q or delivery_model or control_family or baseline_tag:
        filtered = {}
        for std_id, std in catalog.items():
            controls = []
            for c in std["controls"]:
                if delivery_model and delivery_model not in c["delivery_models"]:
                    continue
                if control_family and control_family != c["control_family"]:
                    continue
                if baseline_tag and baseline_tag not in c["baseline_tags"]:
                    continue
                if q:
                    haystack = " ".join([
                        std_id, std["name"], c["control_id"], c["title"], c["control_family"],
                        c["requirement"], c["suggested_addendum"], *c["objectives"],
                    ]).lower()
                    if q not in haystack:
                        continue
                controls.append(c)
            if controls:
                filtered[std_id] = {**std, "controls": controls}
        catalog = filtered
    # The catalog is already plain JSON, so skip FastAPI's per-field encoding of several megabytes.
    return JSONResponse(catalog)


# -------------------- Dashboard & Master Risk Register --------------------

@app.get("/api/dashboard")
def get_dashboard():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT v.*,
                   (SELECT a.residual_risk FROM assessments a WHERE a.vendor_id = v.id ORDER BY a.created_at DESC LIMIT 1) AS latest_residual_risk,
                   (SELECT a.overall_score FROM assessments a WHERE a.vendor_id = v.id ORDER BY a.created_at DESC LIMIT 1) AS latest_score,
                   (SELECT COUNT(*) FROM findings f JOIN assessments a ON a.id = f.assessment_id
                    WHERE a.vendor_id = v.id AND f.final_verdict IN ('Gap', 'Partial') AND f.exception_approved = FALSE) AS open_gaps
            FROM vendors v
            ORDER BY v.id DESC
            """
        )
        vendors = cur.fetchall()

        cur.execute(
            """
            SELECT severity, COUNT(*) AS count
            FROM findings
            WHERE final_verdict IN ('Gap', 'Partial') AND exception_approved = FALSE
            GROUP BY severity
            """
        )
        risk_counts = {row["severity"]: row["count"] for row in cur.fetchall()}

        cur.execute(
            """
            SELECT COUNT(*) AS overdue_followups
            FROM follow_ups
            WHERE status != 'Resolved' AND next_followup_date IS NOT NULL AND next_followup_date < CURRENT_DATE
            """
        )
        overdue_followups = cur.fetchone()["overdue_followups"]

        cur.execute(
            """
            SELECT name, COUNT(DISTINCT vendor_id) AS vendor_count
            FROM subprocessors
            GROUP BY name
            HAVING COUNT(DISTINCT vendor_id) >= 2
            ORDER BY vendor_count DESC
            """
        )
        concentration = cur.fetchall()

        return {
            "total_vendors": len(vendors),
            "risk_counts": {
                "Critical": risk_counts.get("Critical", 0),
                "High": risk_counts.get("High", 0),
                "Medium": risk_counts.get("Medium", 0),
                "Low": risk_counts.get("Low", 0),
            },
            "overdue_followups": overdue_followups,
            "concentration_risk": concentration,
            "vendors": vendors,
        }


@app.get("/api/risk-register")
def get_risk_register(severity: Optional[str] = None, vendor_id: Optional[int] = None):
    with get_conn() as conn, conn.cursor() as cur:
        clauses = ["f.final_verdict IN ('Gap', 'Partial')"]
        params = []
        if severity:
            clauses.append("f.severity = %s")
            params.append(severity)
        if vendor_id:
            clauses.append("v.id = %s")
            params.append(vendor_id)

        cur.execute(
            f"""
            SELECT f.*, a.version_label, v.id AS vendor_id, v.name AS vendor_name, v.business_owner,
                   (f.target_fix_date - CURRENT_DATE) AS days_to_fix
            FROM findings f
            JOIN assessments a ON a.id = f.assessment_id
            JOIN vendors v ON v.id = a.vendor_id
            WHERE {' AND '.join(clauses)}
            ORDER BY CASE f.severity WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END,
                     f.target_fix_date ASC NULLS LAST
            """,
            params,
        )
        return cur.fetchall()


# -------------------- Vendors, Contacts, Subprocessors, Triggers --------------------

@app.get("/api/vendors")
def list_vendors():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM vendors ORDER BY id DESC")
        return cur.fetchall()


@app.post("/api/vendors")
def create_vendor(payload: VendorCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO vendors (
                name, industry, delivery_model, lifecycle_status, inherent_risk_tier,
                business_owner, business_purpose, data_types, data_flow_method,
                system_integration, communication_style, exit_strategy,
                next_review_date, cod_received, notes
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                payload.name,
                payload.industry,
                payload.delivery_model,
                payload.lifecycle_status,
                payload.inherent_risk_tier,
                payload.business_owner,
                payload.business_purpose,
                payload.data_types,
                payload.data_flow_method,
                payload.system_integration,
                payload.communication_style,
                payload.exit_strategy,
                payload.next_review_date,
                payload.cod_received,
                payload.notes,
            ),
        )
        vendor = cur.fetchone()
        log_audit_event(
            conn,
            actor=payload.actor,
            event_type="VENDOR_CREATED",
            vendor_id=vendor["id"],
            after_state={"name": vendor["name"], "delivery_model": vendor["delivery_model"]},
            reason="Initial vendor intake created",
        )
        rebuild_living_context(conn, "vendor", vendor["id"])
        rebuild_living_context(conn, "global")
        conn.commit()
    sync_tpra_safely(vendor["id"])
    return vendor


@app.get("/api/vendors/{vendor_id}")
def get_vendor_detail(vendor_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM vendors WHERE id = %s", (vendor_id,))
        vendor = cur.fetchone()
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found")

        cur.execute("SELECT * FROM vendor_contacts WHERE vendor_id = %s ORDER BY id", (vendor_id,))
        contacts = cur.fetchall()
        cur.execute("SELECT * FROM subprocessors WHERE vendor_id = %s ORDER BY id", (vendor_id,))
        subprocessors = cur.fetchall()
        cur.execute("SELECT * FROM trigger_events WHERE vendor_id = %s ORDER BY event_date DESC", (vendor_id,))
        triggers = cur.fetchall()
        cur.execute("SELECT * FROM assessments WHERE vendor_id = %s ORDER BY created_at DESC", (vendor_id,))
        assessments = cur.fetchall()

        return {
            **vendor,
            "contacts": contacts,
            "subprocessors": subprocessors,
            "triggers": triggers,
            "assessments": assessments,
        }


@app.post("/api/vendors/{vendor_id}/contacts")
def add_contact(vendor_id: int, payload: ContactCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO vendor_contacts (vendor_id, full_name, email, phone, side, role, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (vendor_id, payload.full_name, payload.email, payload.phone, payload.side, payload.role, payload.notes),
        )
        contact = cur.fetchone()
        rebuild_living_context(conn, "vendor", vendor_id)
        conn.commit()
        return contact


@app.post("/api/vendors/{vendor_id}/subprocessors")
def add_subprocessor(vendor_id: int, payload: SubprocessorCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO subprocessors (vendor_id, name, purpose, data_shared, region)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (vendor_id, payload.name, payload.purpose, payload.data_shared, payload.region),
        )
        sub = cur.fetchone()
        rebuild_living_context(conn, "vendor", vendor_id)
        conn.commit()
        return sub


@app.post("/api/vendors/{vendor_id}/triggers")
def add_trigger_event(vendor_id: int, payload: TriggerEventCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO trigger_events (vendor_id, event_type, description, requires_reassessment, event_date)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                vendor_id,
                payload.event_type,
                payload.description,
                payload.requires_reassessment,
                payload.event_date or date.today(),
            ),
        )
        trig = cur.fetchone()
        rebuild_living_context(conn, "vendor", vendor_id)
        conn.commit()
        return trig


# -------------------- Assessments & Ollama Control Evaluation --------------------

@app.post("/api/vendors/{vendor_id}/assessments")
async def run_assessment(vendor_id: int, payload: AssessmentRunRequest):
    catalog = load_standards_catalog()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM vendors WHERE id = %s", (vendor_id,))
        vendor = cur.fetchone()
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found")

        cur.execute(
            """
            INSERT INTO assessments (vendor_id, version_label, standards_selected, model_used)
            VALUES (%s, %s, %s, %s)
            RETURNING *
            """,
            (vendor_id, payload.version_label, payload.standards_selected, payload.model_used),
        )
        assessment = cur.fetchone()
        assessment_id = assessment["id"]

        docs_dicts = [d.model_dump() for d in payload.documents]
        for doc in docs_dicts:
            cur.execute(
                """
                INSERT INTO evidence_documents
                    (assessment_id, filename, doc_type, content_text, evidence_date, expiration_date, bridge_letter_required)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    assessment_id,
                    doc["filename"],
                    doc["doc_type"],
                    doc["content_text"],
                    doc["evidence_date"],
                    doc["expiration_date"],
                    doc["bridge_letter_required"],
                ),
            )

        indexed_evidence = index_evidence_bundle(docs_dicts)
        created_findings = []

        for std_id in payload.standards_selected:
            std = catalog.get(std_id)
            if not std:
                continue
            for ctrl in std.get("controls", []):
                result = await evaluate_control_with_ollama(
                    vendor=vendor,
                    standard_id=std_id,
                    control=ctrl,
                    indexed_evidence=indexed_evidence,
                    model=payload.model_used,
                )
                sla_days = ctrl.get("sla_days", 60)
                target_fix = date.today() + timedelta(days=sla_days) if result["verdict"] in ("Gap", "Partial") else None

                cur.execute(
                    """
                    INSERT INTO findings (
                        assessment_id, standard_id, control_id, control_title, severity,
                        ai_verdict, ai_location, ai_evidence_quote, ai_violation_explanation,
                        final_verdict, evidence_present, remediation_sla_days, target_fix_date
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING *
                    """,
                    (
                        assessment_id,
                        std_id,
                        ctrl["control_id"],
                        ctrl["title"],
                        ctrl.get("default_severity", "Medium"),
                        result["verdict"],
                        result["location"],
                        result["evidence_quote"],
                        result["violation_explanation"],
                        result["verdict"],
                        result["verdict"] == "Met",
                        sla_days,
                        target_fix,
                    ),
                )
                finding = cur.fetchone()
                created_findings.append(finding)

                if result["verdict"] in ("Gap", "Partial"):
                    if result.get("follow_up_question"):
                        cur.execute(
                            """
                            INSERT INTO follow_ups (assessment_id, finding_id, owner_side, question, due_date, next_followup_date)
                            VALUES (%s, %s, 'External Vendor', %s, %s, %s)
                            """,
                            (
                                assessment_id,
                                finding["id"],
                                result["follow_up_question"],
                                target_fix,
                                date.today() + timedelta(days=7),
                            ),
                        )
                    if ctrl.get("suggested_addendum"):
                        cur.execute(
                            """
                            INSERT INTO contract_addendums (assessment_id, clause_title, rationale, priority)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (
                                assessment_id,
                                f"{ctrl['control_id']} — {ctrl['title']}",
                                ctrl["suggested_addendum"],
                                ctrl.get("default_severity", "High"),
                            ),
                        )

        metrics = calculate_assessment_metrics(created_findings)
        report_hash = compute_sha256({"assessment_id": assessment_id, "metrics": metrics, "count": len(created_findings)})

        cur.execute(
            """
            UPDATE assessments
            SET overall_score = %s, residual_risk = %s, report_hash = %s, updated_at = NOW()
            WHERE id = %s
            RETURNING *
            """,
            (metrics["overall_score"], metrics["residual_risk"], report_hash, assessment_id),
        )
        updated_assessment = cur.fetchone()

        cur.execute("UPDATE vendors SET lifecycle_status = 'Under Assessment', updated_at = NOW() WHERE id = %s", (vendor_id,))
        log_audit_event(
            conn,
            actor=payload.actor,
            event_type="ASSESSMENT_RUN",
            vendor_id=vendor_id,
            assessment_id=assessment_id,
            after_state={"standards": payload.standards_selected, "metrics": metrics},
            reason=f"Executed {payload.version_label} with {payload.model_used}",
        )
        rebuild_living_context(conn, "vendor", vendor_id)
        rebuild_living_context(conn, "global")
        conn.commit()
    sync_tpra_safely(vendor_id)
    return {"assessment": updated_assessment, "findings": created_findings}


@app.get("/api/assessments/{assessment_id}")
def get_assessment_detail(assessment_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM assessments WHERE id = %s", (assessment_id,))
        assessment = cur.fetchone()
        if not assessment:
            raise HTTPException(status_code=404, detail="Assessment not found")

        cur.execute("SELECT * FROM evidence_documents WHERE assessment_id = %s ORDER BY id", (assessment_id,))
        docs = cur.fetchall()
        cur.execute(
            """
            SELECT f.*, c.full_name AS attested_by_name
            FROM findings f
            LEFT JOIN vendor_contacts c ON c.id = f.attested_by_contact_id
            WHERE f.assessment_id = %s
            ORDER BY f.id
            """,
            (assessment_id,),
        )
        findings = cur.fetchall()
        cur.execute(
            """
            SELECT fu.*, c.full_name AS assigned_contact_name,
                   (fu.next_followup_date - CURRENT_DATE) AS days_until_followup
            FROM follow_ups fu
            LEFT JOIN vendor_contacts c ON c.id = fu.assigned_contact_id
            WHERE fu.assessment_id = %s
            ORDER BY fu.next_followup_date ASC NULLS LAST
            """,
            (assessment_id,),
        )
        follow_ups = cur.fetchall()
        cur.execute("SELECT * FROM contract_addendums WHERE assessment_id = %s ORDER BY id", (assessment_id,))
        addendums = cur.fetchall()

        return {
            **assessment,
            "evidence_documents": docs,
            "findings": findings,
            "follow_ups": follow_ups,
            "contract_addendums": addendums,
        }


# -------------------- HITL Overrides, Exceptions & Governance Sign-Off --------------------

def _recalculate_assessment(conn, assessment_id: int):
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM findings WHERE assessment_id = %s", (assessment_id,))
        findings = cur.fetchall()
        metrics = calculate_assessment_metrics(findings)
        report_hash = compute_sha256({"assessment_id": assessment_id, "metrics": metrics, "findings": findings})
        cur.execute(
            "UPDATE assessments SET overall_score = %s, residual_risk = %s, report_hash = %s, updated_at = NOW() WHERE id = %s",
            (metrics["overall_score"], metrics["residual_risk"], report_hash, assessment_id),
        )
        return metrics


@app.patch("/api/findings/{finding_id}/override")
def override_finding(finding_id: int, payload: FindingOverrideRequest):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT f.*, a.vendor_id FROM findings f
            JOIN assessments a ON a.id = f.assessment_id
            WHERE f.id = %s
            """,
            (finding_id,),
        )
        before = cur.fetchone()
        if not before:
            raise HTTPException(status_code=404, detail="Finding not found")

        cur.execute(
            """
            UPDATE findings
            SET final_verdict = %s,
                evidence_present = %s,
                evidence_source_type = %s,
                analyst_explanation = %s,
                attested_by_contact_id = %s,
                overridden_by = %s,
                overridden_at = NOW()
            WHERE id = %s
            RETURNING *
            """,
            (
                payload.final_verdict,
                payload.evidence_present,
                payload.evidence_source_type,
                payload.analyst_explanation,
                payload.attested_by_contact_id,
                payload.actor,
                finding_id,
            ),
        )
        after = cur.fetchone()
        metrics = _recalculate_assessment(conn, before["assessment_id"])
        log_audit_event(
            conn,
            actor=payload.actor,
            event_type="FINDING_OVERRIDE",
            vendor_id=before["vendor_id"],
            assessment_id=before["assessment_id"],
            before_state={"final_verdict": before["final_verdict"], "evidence_present": before["evidence_present"]},
            after_state={
                "final_verdict": after["final_verdict"],
                "evidence_present": after["evidence_present"],
                "evidence_source_type": after["evidence_source_type"],
            },
            reason=payload.analyst_explanation,
        )
        rebuild_living_context(conn, "vendor", before["vendor_id"])
        rebuild_living_context(conn, "global")
        conn.commit()
    sync_tpra_safely(before["vendor_id"])
    return {"finding": after, "metrics": metrics}


@app.patch("/api/findings/{finding_id}/exception")
def grant_finding_exception(finding_id: int, payload: FindingExceptionRequest):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT f.*, a.vendor_id FROM findings f
            JOIN assessments a ON a.id = f.assessment_id
            WHERE f.id = %s
            """,
            (finding_id,),
        )
        before = cur.fetchone()
        if not before:
            raise HTTPException(status_code=404, detail="Finding not found")

        cur.execute(
            """
            UPDATE findings
            SET exception_approved = %s,
                exception_owner = %s,
                compensating_control = %s,
                exception_expires_at = %s
            WHERE id = %s
            RETURNING *
            """,
            (
                payload.exception_approved,
                payload.exception_owner,
                payload.compensating_control,
                payload.exception_expires_at,
                finding_id,
            ),
        )
        after = cur.fetchone()
        metrics = _recalculate_assessment(conn, before["assessment_id"])
        log_audit_event(
            conn,
            actor=payload.actor,
            event_type="EXCEPTION_GRANTED",
            vendor_id=before["vendor_id"],
            assessment_id=before["assessment_id"],
            before_state={"exception_approved": before["exception_approved"]},
            after_state={"exception_approved": after["exception_approved"], "owner": payload.exception_owner},
            reason=payload.compensating_control,
        )
        rebuild_living_context(conn, "vendor", before["vendor_id"])
        rebuild_living_context(conn, "global")
        conn.commit()
    sync_tpra_safely(before["vendor_id"])
    return {"finding": after, "metrics": metrics}


@app.post("/api/assessments/{assessment_id}/signoff")
def governance_signoff(assessment_id: int, payload: GovernanceSignoffRequest):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM assessments WHERE id = %s", (assessment_id,))
        before = cur.fetchone()
        if not before:
            raise HTTPException(status_code=404, detail="Assessment not found")

        final_hash = compute_sha256({"assessment_id": assessment_id, "decision": payload.model_dump()})
        cur.execute(
            """
            UPDATE assessments
            SET decision = %s,
                decision_rationale = %s,
                analyst_signoff = %s,
                sponsor_signoff = %s,
                finalized_at = NOW(),
                report_hash = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING *
            """,
            (
                payload.decision,
                payload.decision_rationale,
                payload.analyst_signoff,
                payload.sponsor_signoff,
                final_hash,
                assessment_id,
            ),
        )
        after = cur.fetchone()
        new_status = "Approved" if payload.decision == "Approved" else (
            "Conditional Approval" if payload.decision == "Approved with Conditions" else "Retired"
        )
        cur.execute("UPDATE vendors SET lifecycle_status = %s, updated_at = NOW() WHERE id = %s", (new_status, before["vendor_id"]))
        log_audit_event(
            conn,
            actor=payload.actor,
            event_type="GOVERNANCE_SIGNOFF",
            vendor_id=before["vendor_id"],
            assessment_id=assessment_id,
            before_state={"decision": before["decision"]},
            after_state={"decision": after["decision"], "report_hash": final_hash},
            reason=payload.decision_rationale,
        )
        rebuild_living_context(conn, "vendor", before["vendor_id"])
        rebuild_living_context(conn, "global")
        conn.commit()
    sync_tpra_safely(before["vendor_id"])
    return after


# -------------------- Follow-Ups & Contract Addendums --------------------

@app.post("/api/assessments/{assessment_id}/follow-ups")
def create_followup(assessment_id: int, payload: FollowUpCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO follow_ups (assessment_id, finding_id, owner_side, assigned_contact_id, question, required_artifact, due_date, next_followup_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                assessment_id,
                payload.finding_id,
                payload.owner_side,
                payload.assigned_contact_id,
                payload.question,
                payload.required_artifact,
                payload.due_date,
                payload.next_followup_date,
            ),
        )
        fu = cur.fetchone()
        rebuild_living_context(conn, "global")
        conn.commit()
        return fu


@app.patch("/api/follow-ups/{followup_id}")
def update_followup(followup_id: int, payload: FollowUpUpdate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE follow_ups
            SET status = %s, response_notes = %s, next_followup_date = COALESCE(%s, next_followup_date)
            WHERE id = %s
            RETURNING *
            """,
            (payload.status, payload.response_notes, payload.next_followup_date, followup_id),
        )
        fu = cur.fetchone()
        if not fu:
            raise HTTPException(status_code=404, detail="Follow-up not found")
        rebuild_living_context(conn, "global")
        conn.commit()
        return fu


@app.post("/api/assessments/{assessment_id}/addendums")
def create_addendum(assessment_id: int, payload: AddendumCreate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO contract_addendums (assessment_id, clause_title, rationale, priority, status)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (assessment_id, payload.clause_title, payload.rationale, payload.priority, payload.status),
        )
        add = cur.fetchone()
        conn.commit()
        return add


@app.patch("/api/addendums/{addendum_id}")
def update_addendum(addendum_id: int, payload: AddendumStatusUpdate):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE contract_addendums SET status = %s WHERE id = %s RETURNING *",
            (payload.status, addendum_id),
        )
        add = cur.fetchone()
        if not add:
            raise HTTPException(status_code=404, detail="Addendum not found")
        conn.commit()
        return add


# -------------------- Living Context & AI Insights (Ollama) --------------------

@app.get("/api/living-context")
def get_living_context(scope: str = Query("global"), vendor_id: Optional[int] = None):
    with get_conn() as conn:
        ctx = rebuild_living_context(conn, scope=scope, vendor_id=vendor_id)
        conn.commit()
        return ctx


@app.post("/api/ai-insights")
async def run_ai_insights(payload: AIInsightsRequest):
    with get_conn() as conn:
        ctx = rebuild_living_context(conn, scope=payload.scope, vendor_id=payload.vendor_id)
        conn.commit()
    if not ctx or not ctx.get("content_md"):
        raise HTTPException(status_code=404, detail="Living context not found for requested scope")
    from rag_engine import hybrid_search
    rag_vendor_id = payload.vendor_id if getattr(payload, "scope", "global") == "vendor" else None
    rag_chunks = hybrid_search(payload.prompt, vendor_id=rag_vendor_id, top_k=6)
    combined_context = ctx["content_md"]
    if rag_chunks:
        excerpts = "\n\n".join(
            f"### File: {c['filename']} | Chunk {c['chunk_index'] + 1}\n{c['chunk_text']}"
            for c in rag_chunks
        )
        combined_context += (
            "\n\n---\n## Retrieved Evidence Document Excerpts (Cite filenames when referencing)\n\n"
            + excerpts
        )
    answer = await chat_ai_insights(payload.prompt, combined_context, model=payload.model)
    return {
        "answer": answer,
        "scope": payload.scope,
        "vendor_id": payload.vendor_id,
        "context_hash": ctx["sha256_hash"],
        "token_estimate": ctx["token_estimate"],
    }


# -------------------- Audit Ledger --------------------

@app.get("/api/audit-logs")
def list_audit_logs(vendor_id: Optional[int] = None, limit: int = 100):
    with get_conn() as conn, conn.cursor() as cur:
        if vendor_id:
            cur.execute(
                "SELECT * FROM audit_logs WHERE vendor_id = %s ORDER BY created_at DESC LIMIT %s",
                (vendor_id, limit),
            )
        else:
            cur.execute("SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT %s", (limit,))
        return cur.fetchall()

from questionnaires import router as questionnaires_router
app.include_router(questionnaires_router)

from evidence_parser import router as evidence_router
app.include_router(evidence_router)

from assessment_jobs import router as assessment_jobs_router
app.include_router(assessment_jobs_router)

from exports import router as exports_router
app.include_router(exports_router)

from audit_verify import router as audit_verify_router
app.include_router(audit_verify_router)

from admin import router as admin_router
app.include_router(admin_router)


@app.post("/api/living-context/update")
def update_living_context(req: dict | None = None):
    from admin import generate_detail_context, ContextUpdateRequest
    model_name = (req or {}).get("model") or "qwen3:8b"
    return generate_detail_context(req=ContextUpdateRequest(model=model_name))


@app.post("/api/rag/reindex")
def rag_reindex_endpoint():
    from rag_engine import reindex_all_evidence
    return reindex_all_evidence()
