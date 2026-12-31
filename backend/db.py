import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any, Optional

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://tprm_admin:tprm_dev_pass@localhost:5433/tprm_workbench",
)


def get_conn():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def compute_sha256(payload: Any) -> str:
    serialized = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def log_audit_event(
    conn,
    actor: str,
    event_type: str,
    vendor_id: Optional[int] = None,
    assessment_id: Optional[int] = None,
    before_state: Optional[dict] = None,
    after_state: Optional[dict] = None,
    reason: str = "",
) -> str:
    ts = datetime.now(timezone.utc).isoformat()
    digest = compute_sha256(
        {
            "timestamp": ts,
            "actor": actor,
            "event_type": event_type,
            "vendor_id": vendor_id,
            "assessment_id": assessment_id,
            "before_state": before_state,
            "after_state": after_state,
            "reason": reason,
        }
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit_logs
                (vendor_id, assessment_id, actor, event_type, before_state, after_state, reason, sha256_hash)
            VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
            """,
            (
                vendor_id,
                assessment_id,
                actor,
                event_type,
                json.dumps(before_state, default=str) if before_state is not None else None,
                json.dumps(after_state, default=str) if after_state is not None else None,
                reason,
                digest,
            ),
        )
    return digest


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def rebuild_living_context(conn, scope: str = "global", vendor_id: Optional[int] = None) -> dict:
    """Regenerates the token-capped Living Context Document for Ollama AI Insights."""
    lines = []
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    with conn.cursor() as cur:
        if scope == "global":
            lines.append(f"# TPRM Program Living Context (Updated {now_str})\n")
            cur.execute("SELECT id, name, delivery_model, lifecycle_status, inherent_risk_tier, business_owner, next_review_date FROM vendors ORDER BY id DESC LIMIT 25")
            vendors = cur.fetchall()
            lines.append(f"## Active Portfolio ({len(vendors)} vendors)")
            for v in vendors:
                lines.append(
                    f"- [{v['id']}] **{v['name']}** ({v['delivery_model']}) | Status: {v['lifecycle_status']} | "
                    f"Inherent: {v['inherent_risk_tier']} | Owner: {v['business_owner'] or 'Unassigned'} | "
                    f"Next Review: {v['next_review_date'] or 'Not set'}"
                )

            cur.execute(
                """
                SELECT f.id, v.name AS vendor_name, f.standard_id, f.control_id, f.severity, f.final_verdict, f.target_fix_date
                FROM findings f
                JOIN assessments a ON a.id = f.assessment_id
                JOIN vendors v ON v.id = a.vendor_id
                WHERE f.final_verdict IN ('Gap', 'Partial') AND f.severity IN ('Critical', 'High')
                ORDER BY CASE f.severity WHEN 'Critical' THEN 1 ELSE 2 END, f.target_fix_date ASC NULLS LAST
                LIMIT 20
                """
            )
            risks = cur.fetchall()
            lines.append(f"\n## Open Critical & High Risks (Top {len(risks)})")
            for r in risks:
                lines.append(
                    f"- **{r['vendor_name']}** | {r['standard_id']} {r['control_id']} | "
                    f"{r['severity']} ({r['final_verdict']}) | Target Fix: {r['target_fix_date'] or 'Unset'}"
                )

            cur.execute(
                """
                SELECT fu.id, v.name AS vendor_name, fu.owner_side, fu.status, fu.next_followup_date, fu.question
                FROM follow_ups fu
                JOIN assessments a ON a.id = fu.assessment_id
                JOIN vendors v ON v.id = a.vendor_id
                WHERE fu.status != 'Resolved'
                ORDER BY fu.next_followup_date ASC NULLS LAST
                LIMIT 15
                """
            )
            fups = cur.fetchall()
            lines.append(f"\n## Upcoming Open Follow-Ups ({len(fups)})")
            for fu in fups:
                lines.append(
                    f"- **{fu['vendor_name']}** ({fu['owner_side']}) | Status: {fu['status']} | "
                    f"Next Check-in: {fu['next_followup_date'] or 'Unset'} | {fu['question'][:110]}"
                )

            content_md = "\n".join(lines)[:7200]  # Hard cap (~1,800 tokens)
        else:
            cur.execute("SELECT * FROM vendors WHERE id = %s", (vendor_id,))
            v = cur.fetchone()
            if not v:
                return {}
            lines.append(f"# Vendor Dossier: {v['name']} (Updated {now_str})\n")
            lines.append(
                f"- **Delivery Model:** {v['delivery_model']} | **Status:** {v['lifecycle_status']} | **Inherent Risk:** {v['inherent_risk_tier']}\n"
                f"- **Internal Business Owner:** {v['business_owner']} | **Purpose:** {v['business_purpose']}\n"
                f"- **Data Types:** {', '.join(v['data_types'] or [])} | **Data Flow:** {v['data_flow_method']}\n"
                f"- **Integration:** {v['system_integration']} | **Comms:** {v['communication_style']}"
            )

            cur.execute("SELECT full_name, side, role, email FROM vendor_contacts WHERE vendor_id = %s", (vendor_id,))
            contacts = cur.fetchall()
            if contacts:
                lines.append("\n## Attached Contacts")
                for c in contacts:
                    lines.append(f"- {c['full_name']} ({c['side']} — {c['role']}) <{c['email']}>")

            cur.execute("SELECT name, purpose, data_shared, region FROM subprocessors WHERE vendor_id = %s", (vendor_id,))
            subs = cur.fetchall()
            if subs:
                lines.append("\n## 4th-Party Subprocessors")
                for s in subs:
                    lines.append(f"- {s['name']} | {s['purpose']} | Data: {s['data_shared']} | Region: {s['region']}")

            cur.execute(
                "SELECT * FROM assessments WHERE vendor_id = %s ORDER BY created_at DESC LIMIT 1",
                (vendor_id,),
            )
            latest = cur.fetchone()
            if latest:
                lines.append(
                    f"\n## Latest Assessment: {latest['version_label']}\n"
                    f"- **Standards:** {', '.join(latest['standards_selected'] or [])}\n"
                    f"- **Score:** {latest['overall_score']}% | **Residual Risk:** {latest['residual_risk']} | **Decision:** {latest['decision']}"
                )
                cur.execute(
                    """
                    SELECT standard_id, control_id, control_title, severity, ai_verdict, final_verdict,
                           evidence_source_type, analyst_explanation, ai_violation_explanation, target_fix_date
                    FROM findings WHERE assessment_id = %s ORDER BY id
                    """,
                    (latest["id"],),
                )
                for f in cur.fetchall():
                    override_note = f" [Analyst Override via {f['evidence_source_type']}: {f['analyst_explanation']}]" if f["analyst_explanation"] else ""
                    lines.append(
                        f"- **{f['standard_id']} {f['control_id']}** ({f['severity']}): Final={f['final_verdict']} (AI={f['ai_verdict']}){override_note}"
                    )

                cur.execute("SELECT clause_title, priority, status FROM contract_addendums WHERE assessment_id = %s", (latest["id"],))
                adds = cur.fetchall()
                if adds:
                    lines.append("\n## Contract Addendums")
                    for a in adds:
                        lines.append(f"- [{a['priority']} / {a['status']}] {a['clause_title']}")

            content_md = "\n".join(lines)[:9600]

        token_est = _estimate_tokens(content_md)
        digest = compute_sha256({"scope": scope, "vendor_id": vendor_id, "content_md": content_md})

        if scope == "global":
            cur.execute("SELECT id FROM living_contexts WHERE scope = 'global' AND vendor_id IS NULL")
            existing = cur.fetchone()
            if existing:
                cur.execute(
                    "UPDATE living_contexts SET content_md = %s, token_estimate = %s, sha256_hash = %s, updated_at = NOW() WHERE id = %s",
                    (content_md, token_est, digest, existing["id"]),
                )
            else:
                cur.execute(
                    "INSERT INTO living_contexts (scope, vendor_id, content_md, token_estimate, sha256_hash) VALUES ('global', NULL, %s, %s, %s)",
                    (content_md, token_est, digest),
                )
        else:
            cur.execute(
                """
                INSERT INTO living_contexts (scope, vendor_id, content_md, token_estimate, sha256_hash, updated_at)
                VALUES ('vendor', %s, %s, %s, %s, NOW())
                ON CONFLICT (scope, vendor_id)
                DO UPDATE SET content_md = EXCLUDED.content_md,
                              token_estimate = EXCLUDED.token_estimate,
                              sha256_hash = EXCLUDED.sha256_hash,
                              updated_at = NOW()
                """,
                (vendor_id, content_md, token_est, digest),
            )

    return {"scope": scope, "vendor_id": vendor_id, "token_estimate": token_est, "sha256_hash": digest, "content_md": content_md}
