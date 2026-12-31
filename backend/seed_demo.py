from datetime import date, timedelta
from db import get_conn
from risk_engine import run_sweep
from seed_modules import seed_modules

TODAY = date.today()
SEED_LOCK = 7007009


def seed():
    """Seed TPRA, then the other 15 modules. Safe to re-run: existing records are kept as they are."""
    with get_conn() as lock:
        lock.execute("SELECT pg_advisory_lock(%s)", (SEED_LOCK,))  # two seeds at once would both see "not there yet"
        vendors_added = seed_tpra()
        added = seed_modules(vendors_recreated=vendors_added > 0)
        risks = run_sweep(force=True)
    print(f"✅ Demo seed complete ({vendors_added} new vendors added; existing records preserved).")
    print(f"   Other modules: {sum(added.values())} new records" + (f" ({', '.join(f'{k} {n}' for k, n in added.items())})" if added else ""))
    print(f"   Risk register: {risks['linked']} risks linked to a source record, {risks['total']} in total")


def seed_tpra() -> int:
    with get_conn() as conn, conn.cursor() as cur:
        vendors = [
            {
                "name": "AegisAI Copilot",
                "industry": "Generative AI / Productivity",
                "delivery_model": "AI Application",
                "lifecycle_status": "Under Review",
                "inherent_risk_tier": "Tier 1 - Critical",
                "business_owner": "Sarah Chen (VP Engineering)",
                "business_purpose": "Internal code and document summarization assistant connected to Slack and Jira.",
                "data_types": ["PII", "Source Code", "Confidential IP"],
                "data_flow_method": "Bi-directional REST API",
                "system_integration": "Okta SSO / SCIM",
                "communication_style": "Shared Slack & Email",
                "exit_strategy": "30-day export + Zero Data Retention attestation",
                "next_review_date": (TODAY + timedelta(days=180)).isoformat(),
                "subprocessors": [
                    ("Amazon Web Services (AWS)", "Primary Cloud Hosting", "All tenant data", "US-East-1"),
                    ("OpenAI", "LLM Inference API", "Prompt payloads", "US"),
                ],
                "contacts": [
                    ("Marcus Vance", "mvance@aegisai.io", "415-555-0192", "External Vendor", "Head of Security"),
                    ("Sarah Chen", "schen@company.internal", "415-555-0114", "Internal Business", "Business Sponsor"),
                ],
                "assessment": {
                    "version_label": "v1 - Onboarding 2026",
                    "standards_selected": ["TPRM_BASELINE", "SOC2", "AI_GOVERNANCE"],
                    "model_used": "qwen3:8b",
                    "overall_score": 68,
                    "residual_risk": "High",
                    "analyst_summary": "Strong SOC 2 baseline, but missing contractual Zero Data Retention (ZDR) and subprocessor notification SLA.",
                    "decision": "Pending",
                    "findings": [
                        ("AI_GOVERNANCE", "AI-1", "Zero Data Retention & Training Opt-Out", "Critical", "Gap", "DPA Section 4.2", "Customer prompts may be retained for 30 days for abuse monitoring.", "No contractual ZDR clause or explicit opt-out from foundation model training.", "Gap", False, 15, (TODAY + timedelta(days=10)).isoformat(), False, "", "", None),
                        ("SOC2", "CC6.1", "Logical Access & MFA Enforcement", "High", "Met", "SOC 2 Type II p.18", "SSO via SAML 2.0 and hardware MFA enforced for all production access.", "Control evidenced in SOC 2 Type II report with zero exceptions.", "Met", True, 30, None, False, "", "", None),
                        ("TPRM_BASELINE", "TPRM-4", "Subprocessor Change Notification", "High", "Partial", "MSA Section 9", "Vendor publishes subprocessor updates on its trust portal.", "Passive portal updates without 30-day advance email notice or objection right.", "Partial", False, 30, (TODAY - timedelta(days=3)).isoformat(), False, "", "", None),
                    ],
                    "follow_ups": [
                        ("External Vendor", "Provide signed ZDR addendum confirming prompts are never used for model training.", "Signed AI Addendum / DPA", "Pending Vendor", (TODAY + timedelta(days=7)).isoformat(), (TODAY + timedelta(days=2)).isoformat()),
                    ],
                    "addendums": [
                        ("AI Zero Data Retention & No-Training Clause", "Required before production PII or source code is sent to AegisAI.", "Critical", "Required"),
                    ],
                },
            },
            {
                "name": "PayStream Global",
                "industry": "FinTech / Payment Processing",
                "delivery_model": "SaaS",
                "lifecycle_status": "Active",
                "inherent_risk_tier": "Tier 1 - Critical",
                "business_owner": "David Morales (VP Finance)",
                "business_purpose": "Customer credit card billing, invoicing, and recurring subscription settlement.",
                "data_types": ["PCI", "PII", "Financial"],
                "data_flow_method": "Tokenized API + Webhooks",
                "system_integration": "ERP & Checkout Gateway",
                "communication_style": "Dedicated TAM & Email",
                "exit_strategy": "Token migration export within 60 days + CoD",
                "next_review_date": (TODAY + timedelta(days=90)).isoformat(),
                "subprocessors": [
                    ("Amazon Web Services (AWS)", "Core Infrastructure", "Tokenized cardholder data", "US-West-2"),
                    ("Datadog", "Security & APM Logging", "System telemetry", "US"),
                ],
                "contacts": [
                    ("Elena Rostova", "erostova@paystream.example", "212-555-0148", "External Vendor", "Compliance Director"),
                ],
                "assessment": {
                    "version_label": "v2 - Annual Review 2026",
                    "standards_selected": ["PCI_DSS", "SOC2", "TPRM_BASELINE"],
                    "model_used": "qwen3:8b",
                    "overall_score": 91,
                    "residual_risk": "Low",
                    "analyst_summary": "Current PCI-DSS v4.0.1 AoC verified. Minor gap on annual DR failover test evidence accepted with compensating control.",
                    "decision": "Approved with Conditions",
                    "findings": [
                        ("PCI_DSS", "REQ-3", "Protect Stored Account Data", "Critical", "Met", "PCI AoC v4.0.1", "AES-256 encryption with HSM-backed key rotation every 12 months.", "Verified by QSA in current Attestation of Compliance.", "Met", True, 15, None, False, "", "", None),
                        ("SOC2", "A1.2", "Disaster Recovery Failover Testing", "Medium", "Partial", "BCP Summary p.4", "Tabletop exercise completed; full region failover scheduled for Q2.", "Full automated failover test is overdue by 45 days.", "Partial", False, 60, (TODAY + timedelta(days=45)).isoformat(), True, "David Morales (VP Finance)", "Active-active multi-AZ deployment verified; Q2 failover test date locked in contract.", (TODAY + timedelta(days=90)).isoformat()),
                    ],
                    "follow_ups": [
                        ("External Vendor", "Upload Q2 automated region failover test report upon completion.", "DR Test Report", "Open", (TODAY + timedelta(days=60)).isoformat(), (TODAY + timedelta(days=30)).isoformat()),
                    ],
                    "addendums": [
                        ("72-Hour Breach Notification SLA", "Standardized incident notification window aligned with PCI & Privacy obligations.", "High", "Executed"),
                    ],
                },
            },
            {
                "name": "StratosCloud Data Lake",
                "industry": "Cloud Infrastructure / Analytics",
                "delivery_model": "PaaS",
                "lifecycle_status": "Active",
                "inherent_risk_tier": "Tier 2 - High",
                "business_owner": "Priya Patel (Director of Data)",
                "business_purpose": "Enterprise BI warehouse aggregating anonymized product usage and CRM metrics.",
                "data_types": ["PII", "Financial"],
                "data_flow_method": "Batch ETL (SFTP / PrivateLink)",
                "system_integration": "AWS PrivateLink + Okta SSO",
                "communication_style": "Support Portal & Email",
                "exit_strategy": "Parquet export to S3 + CoD",
                "next_review_date": (TODAY + timedelta(days=240)).isoformat(),
                "subprocessors": [
                    ("Amazon Web Services (AWS)", "Compute & Storage", "Warehouse datasets", "US-East-1"),
                    ("OpenAI", "Natural Language SQL Assist", "Schema metadata", "US"),
                ],
                "contacts": [
                    ("Liam O'Connor", "liam@stratoscloud.example", "650-555-0177", "External Vendor", "Enterprise Security Architect"),
                ],
                "assessment": {
                    "version_label": "v1 - Initial Assessment",
                    "standards_selected": ["NIST_800_53", "SOC2"],
                    "model_used": "qwen3:8b",
                    "overall_score": 82,
                    "residual_risk": "Medium",
                    "analyst_summary": "Solid encryption and PrivateLink isolation; needs formal customer-managed encryption key (CMEK) rollout.",
                    "decision": "Approved",
                    "findings": [
                        ("NIST_800_53", "SC-28", "Protection of Information at Rest", "High", "Met", "Security Whitepaper p.9", "All volumes encrypted with AES-256 via AWS KMS.", "Encryption at rest confirmed across all storage tiers.", "Met", True, 30, None, False, "", "", None),
                        ("NIST_800_53", "AU-6", "Audit Record Review & SIEM Export", "Medium", "Gap", "Admin Guide p.22", "Audit logs retained for 90 days in UI; SIEM streaming requires Enterprise tier.", "No automated SIEM log forwarding enabled on current plan.", "Gap", False, 45, (TODAY + timedelta(days=25)).isoformat(), False, "", "", None),
                    ],
                    "follow_ups": [],
                    "addendums": [],
                },
            },
        ]

        created_count = 0
        for v in vendors:
            cur.execute("SELECT id FROM vendors WHERE name = %s", (v["name"],))
            if cur.fetchone():
                continue

            cur.execute(
                """
                INSERT INTO vendors
                    (name, industry, delivery_model, lifecycle_status, inherent_risk_tier,
                     business_owner, business_purpose, data_types, data_flow_method,
                     system_integration, communication_style, exit_strategy, next_review_date)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (
                    v["name"], v["industry"], v["delivery_model"], v["lifecycle_status"],
                    v["inherent_risk_tier"], v["business_owner"], v["business_purpose"],
                    v["data_types"], v["data_flow_method"], v["system_integration"],
                    v["communication_style"], v["exit_strategy"], v["next_review_date"],
                ),
            )
            vendor_id = cur.fetchone()["id"]
            created_count += 1

            for sp in v["subprocessors"]:
                cur.execute(
                    "INSERT INTO subprocessors (vendor_id, name, purpose, data_shared, region) VALUES (%s,%s,%s,%s,%s)",
                    (vendor_id, *sp),
                )

            for c in v["contacts"]:
                cur.execute(
                    "INSERT INTO vendor_contacts (vendor_id, full_name, email, phone, side, role) VALUES (%s,%s,%s,%s,%s,%s)",
                    (vendor_id, *c),
                )

            a = v["assessment"]
            cur.execute(
                """
                INSERT INTO assessments
                    (vendor_id, version_label, standards_selected, model_used,
                     overall_score, residual_risk, analyst_summary, decision)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (
                    vendor_id, a["version_label"], a["standards_selected"], a["model_used"],
                    a["overall_score"], a["residual_risk"], a["analyst_summary"], a["decision"],
                ),
            )
            assessment_id = cur.fetchone()["id"]

            for f in a["findings"]:
                cur.execute(
                    """
                    INSERT INTO findings
                        (assessment_id, standard_id, control_id, control_title, severity,
                         ai_verdict, ai_location, ai_evidence_quote, ai_violation_explanation,
                         final_verdict, evidence_present, remediation_sla_days, target_fix_date,
                         exception_approved, exception_owner, compensating_control, exception_expires_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (assessment_id, *f),
                )

            for fu in a["follow_ups"]:
                cur.execute(
                    """
                    INSERT INTO follow_ups
                        (assessment_id, owner_side, question, required_artifact, status, due_date, next_followup_date)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (assessment_id, *fu),
                )

            for add in a["addendums"]:
                cur.execute(
                    """
                    INSERT INTO contract_addendums
                        (assessment_id, clause_title, rationale, priority, status)
                    VALUES (%s,%s,%s,%s,%s)
                    """,
                    (assessment_id, *add),
                )

        # Seed a sample Company Questionnaire if none exist
        cur.execute("SELECT COUNT(*) AS cnt FROM questionnaire_templates")
        if cur.fetchone()["cnt"] == 0:
            cur.execute(
                """
                INSERT INTO questionnaire_templates
                    (name, client_org, questionnaire_type, mapped_standards, description)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    "Standard Vendor Security & AI Intake (SIG Lite)",
                    "Enterprise Internal",
                    "External Vendor",
                    ["SOC2", "NIST_800_53", "AI_GOVERNANCE", "TPRM_BASELINE"],
                    "Core onboarding questionnaire sent to all Tier 1 and Tier 2 SaaS/AI vendors.",
                ),
            )
            tid = cur.fetchone()["id"]
            sample_qs = [
                ("Access Control", "Q1", "Do you enforce SSO (SAML 2.0 / OIDC) and phishing-resistant MFA for all administrative access?", "SOC2", "CC6.1", "High"),
                ("Data Protection", "Q2", "Is customer data encrypted at rest (AES-256) and in transit (TLS 1.2+)?", "NIST_800_53", "SC-28", "Critical"),
                ("AI Governance", "Q3", "Do you contractually guarantee Zero Data Retention (ZDR) and opt-out of foundation model training?", "AI_GOVERNANCE", "AI-1", "Critical"),
                ("Incident Response", "Q4", "Will you notify us within 72 hours of confirming a security incident affecting our data?", "TPRM_BASELINE", "TPRM-2", "High"),
            ]
            for idx, (sec, num, qtxt, std, ctrl, sev) in enumerate(sample_qs, start=1):
                cur.execute(
                    """
                    INSERT INTO questionnaire_questions
                        (template_id, section, question_number, question_text, mapped_standard_id, mapped_control_id, severity, sort_order)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (tid, sec, num, qtxt, std, ctrl, sev, idx),
                )

        conn.commit()
    return created_count


if __name__ == "__main__":
    seed()
