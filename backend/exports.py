import hashlib
import io
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from fpdf import FPDF
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from db import get_conn

router = APIRouter(tags=["exports"])


def _safe(val) -> str:
    if val is None:
        return "—"
    if isinstance(val, list):
        return ", ".join(str(x) for x in val) if val else "—"
    # fpdf2 core fonts use latin-1; replace unsupported chars cleanly
    return str(val).encode("latin-1", "replace").decode("latin-1")


class TPRMReportPDF(FPDF):
    def header(self):
        self.set_fill_color(15, 23, 42)  # Slate 900
        self.rect(0, 0, 210, 22, "F")
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 13)
        self.set_xy(12, 6)
        self.cell(0, 6, "ENTERPRISE TPRM WORKBENCH  |  EXECUTIVE RISK REPORT", new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 8)
        self.set_text_color(148, 163, 184)
        self.set_x(12)
        self.cell(0, 5, f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}  •  Confidential - Internal Governance")
        self.ln(12)

    def footer(self):
        self.set_y(-14)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 8, f"Page {self.page_no()}/{{nb}}  •  Third-Party Risk Management Audit Artifact", align="C")


@router.get("/api/assessments/{assessment_id}/export/pdf")
def export_assessment_pdf(assessment_id: int):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT a.*, v.name AS vendor_name, v.industry, v.delivery_model,
                   v.inherent_risk_tier, v.business_owner, v.data_types
            FROM assessments a
            JOIN vendors v ON v.id = a.vendor_id
            WHERE a.id = %s
            """,
            (assessment_id,),
        )
        assessment = cur.fetchone()
        if not assessment:
            raise HTTPException(status_code=404, detail="Assessment not found")

        cur.execute(
            """
            SELECT standard_id, control_id, control_title, severity, ai_verdict,
                   final_verdict, ai_violation_explanation, analyst_explanation,
                   exception_approved, exception_owner, compensating_control,
                   exception_expires_at, target_fix_date
            FROM findings
            WHERE assessment_id = %s
            ORDER BY
                CASE severity WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END,
                standard_id, control_id
            """,
            (assessment_id,),
        )
        findings = cur.fetchall()

    pdf = TPRMReportPDF()
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # Vendor & Assessment Overview
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 8, _safe(assessment["vendor_name"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(71, 85, 105)
    pdf.cell(
        0,
        6,
        _safe(f"{assessment['industry']}  |  {assessment['delivery_model']}  |  {assessment['inherent_risk_tier']}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)

    # KPI Summary Boxes
    kpis = [
        ("Overall Score", f"{assessment['overall_score']}%"),
        ("Residual Risk", _safe(assessment["residual_risk"])),
        ("Decision", _safe(assessment["decision"])),
        ("Total Controls", str(len(findings))),
    ]
    start_x = 12
    box_w = 44
    for idx, (label, val) in enumerate(kpis):
        x = start_x + idx * (box_w + 3)
        y = pdf.get_y()
        pdf.set_fill_color(241, 245, 249)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(x, y, box_w, 18, "DF")
        pdf.set_xy(x + 3, y + 3)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(box_w - 6, 4, label)
        pdf.set_xy(x + 3, y + 9)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(box_w - 6, 6, val[:18])
    pdf.ln(23)

    # Metadata Block
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "1. Assessment Scope & Executive Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(51, 65, 85)
    meta_lines = [
        f"Assessment Version: {_safe(assessment['version_label'])}",
        f"Business Owner: {_safe(assessment['business_owner'])}",
        f"Data Types in Scope: {_safe(assessment['data_types'])}",
        f"Frameworks Assessed: {_safe(assessment['standards_selected'])}",
        f"AI Evaluation Model: {_safe(assessment['model_used'])}",
    ]
    for line in meta_lines:
        pdf.cell(0, 5.5, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.multi_cell(0, 5.5, f"Executive Summary: {_safe(assessment['analyst_summary'])}")
    pdf.ln(5)

    # Findings Breakdown
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 7, "2. Control Findings, Overrides & Risk Exceptions", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)

    for f in findings:
        verdict = f["final_verdict"] or f["ai_verdict"]
        pdf.set_fill_color(248, 250, 252)
        pdf.set_draw_color(226, 232, 240)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(15, 23, 42)
        header_txt = _safe(f"[{f['severity']}] {f['standard_id']} {f['control_id']} — {f['control_title']}  ({verdict})")
        pdf.cell(0, 6.5, header_txt, border=1, fill=True, new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(51, 65, 85)
        body = f"Finding: {_safe(f['ai_violation_explanation'])}"
        if f.get("analyst_explanation"):
            body += f"\nHITL Override: {_safe(f['analyst_explanation'])}"
        if f.get("exception_approved"):
            body += (
                f"\nRisk Exception Approved (Owner: {_safe(f['exception_owner'])}, "
                f"Expires: {_safe(f['exception_expires_at'])}): {_safe(f['compensating_control'])}"
            )
        elif f.get("target_fix_date") and verdict in ("Gap", "Partial"):
            body += f"\nTarget Remediation Date: {_safe(f['target_fix_date'])}"
        pdf.multi_cell(0, 4.8, body, border="LRB")
        pdf.ln(2)

    # Cryptographic Integrity Footer
    raw_bytes = bytes(pdf.output())
    digest = hashlib.sha256(raw_bytes).hexdigest()
    filename = f"TPRM_Executive_Report_{assessment['vendor_name'].replace(' ', '_')}_A{assessment_id}.pdf"
    return StreamingResponse(
        io.BytesIO(raw_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-SHA256": digest,
        },
    )


@router.get("/api/risk-register/export/xlsx")
def export_risk_register_xlsx():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT v.name AS vendor_name, v.inherent_risk_tier, v.business_owner,
                   a.version_label, f.standard_id, f.control_id, f.control_title,
                   f.severity, f.final_verdict, f.target_fix_date,
                   f.exception_approved, f.exception_owner, f.exception_expires_at,
                   f.compensating_control, f.ai_violation_explanation
            FROM findings f
            JOIN assessments a ON a.id = f.assessment_id
            JOIN vendors v ON v.id = a.vendor_id
            WHERE f.final_verdict IN ('Gap', 'Partial')
            ORDER BY
                CASE f.severity WHEN 'Critical' THEN 1 WHEN 'High' THEN 2 WHEN 'Medium' THEN 3 ELSE 4 END,
                v.name, f.standard_id
            """
        )
        rows = cur.fetchall()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Master Risk Register (POA&M)"

    headers = [
        "Vendor", "Risk Tier", "Business Owner", "Assessment",
        "Standard", "Control ID", "Control Title", "Severity",
        "Verdict", "Status", "Target Fix Date", "Exception Owner",
        "Exception Expires", "Compensating Control", "Finding Details",
    ]
    ws.append(headers)

    header_fill = PatternFill("solid", fgColor="0F172A")
    header_font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")

    sev_colors = {
        "Critical": "FEE2E2",
        "High": "FFEDD5",
        "Medium": "FEF9C3",
        "Low": "DCFCE7",
    }

    for r in rows:
        status = "Risk Accepted" if r["exception_approved"] else "Open Remediation"
        ws.append([
            r["vendor_name"], r["inherent_risk_tier"], r["business_owner"],
            r["version_label"], r["standard_id"], r["control_id"], r["control_title"],
            r["severity"], r["final_verdict"], status,
            str(r["target_fix_date"] or ""), r["exception_owner"] or "",
            str(r["exception_expires_at"] or ""), r["compensating_control"] or "",
            r["ai_violation_explanation"] or "",
        ])
        sev_cell = ws.cell(row=ws.max_row, column=8)
        if r["severity"] in sev_colors:
            sev_cell.fill = PatternFill("solid", fgColor=sev_colors[r["severity"]])

    ws.auto_filter.ref = ws.dimensions
    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 48)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"TPRM_Master_Risk_Register_POAM_{datetime.now(timezone.utc).strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
