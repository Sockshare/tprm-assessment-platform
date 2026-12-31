"""Demo records for the 15 modules around TPRA. Called by seed_demo.py.

Every record goes through its module's own create function, so tagging, the activity ledger and risk
ingestion run exactly as they do for a real record. Nothing is written to the risk register by hand.
"""
from datetime import date, timedelta
from typing import Any, Callable, Optional

import contracts_ext as cont
import governance_ext as gov
import internal_ops_ext as ops
import platform_core_ext as core
from activity import log_activity
from compliance import MappingIn
from db import get_conn
from module_registry import TYPES
from workspace_ext import RecordPatch, get_row, patch_record

ACTOR = "Demo Seed"


def day(offset: int) -> date:
    return date.today() + timedelta(days=offset)


def tags(*pairs: tuple[str, str]) -> list[MappingIn]:
    return [MappingIn(standard_id=s, control_ref=c) for s, c in pairs]


class Seeder:
    def __init__(self, vendors_recreated: bool) -> None:
        self.vendors_recreated = vendors_recreated
        self.created: dict[str, int] = {}

    def add(self, record_type: str, key: str, name_col: str, create: Callable, body: Any,
            parent_id: Optional[int] = None, then: Optional[dict] = None) -> tuple[int, bool]:
        """Create one record unless it is already there. Returns (id, whether it was created now).

        The ledger remembers each seeded key, so a demo record that was renamed or edited is recognised and left alone.
        """
        rt = TYPES[record_type]
        name = getattr(body, name_col)
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT t.id FROM platform_activity_log l JOIN {rt.table} t ON t.id = l.record_id
                WHERE l.action = 'DEMO_SEEDED' AND l.record_type = %s AND l.details = %s
                ORDER BY l.id DESC LIMIT 1
                """,
                (record_type, key),
            )
            found = cur.fetchone()
            if not found:
                scope, params = ("", [name]) if parent_id is None else (f" AND {rt.parent[1]} = %s", [name, parent_id])
                cur.execute(f"SELECT id FROM {rt.table} WHERE {name_col} = %s{scope} ORDER BY id LIMIT 1", params)
                found = cur.fetchone()
        if found:
            vendor_id = getattr(body, rt.vendor_col, None) if rt.vendor_col else None  # redlines inherit it from the contract
            if self.vendors_recreated and vendor_id:
                self._relink_vendor(rt, found["id"], vendor_id)
            return found["id"], False

        record_id = (create(body) if parent_id is None else create(parent_id, body))["id"]
        if then:
            patch_record(record_type, record_id, RecordPatch(changes=then, actor=ACTOR))
        with get_conn() as conn, conn.cursor() as cur:
            log_activity(cur, rt.module, record_type, record_id, get_row(cur, record_type, record_id)["_code"], "DEMO_SEEDED", ACTOR, key)
            conn.commit()
        self.created[rt.module] = self.created.get(rt.module, 0) + 1
        return record_id, True


    @staticmethod
    def _relink_vendor(rt: Any, record_id: int, vendor_id: int) -> None:
        """An admin wipe deletes vendors and blanks links to them, so point demo records at the re-seeded vendor."""
        with get_conn() as conn, conn.cursor() as cur:
            linked = get_row(cur, rt.key, record_id)[rt.vendor_col]
        if linked is None:
            patch_record(rt.key, record_id, RecordPatch(changes={rt.vendor_col: vendor_id}, actor=ACTOR))


def _accept_risk(record_type: str, record_id: int, changes: dict) -> None:
    """Record an analyst decision on the risk that a seeded record raised."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM risk_register_items WHERE source_record_type = %s AND source_record_id = %s", (record_type, record_id))
        risk = cur.fetchone()
    if risk:
        patch_record("risk", risk["id"], RecordPatch(changes=changes, actor=ACTOR))


def seed_modules(vendors_recreated: bool = False) -> dict[str, int]:
    s = Seeder(vendors_recreated)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name FROM vendors")
        vendor = {v["name"]: v["id"] for v in cur.fetchall()}
    aegis, paystream = vendor.get("AegisAI Copilot"), vendor.get("PayStream Global")

    # ----- Layer 1: CMDB, INTK, REQ -----
    def asset(key: str, **f: Any) -> tuple[int, bool]:
        return s.add("asset", key, "name", core.create_asset, core.AssetCreate(**f))

    billing, new_billing = asset(
        "asset-billing", name="Core Billing API", asset_type="Application", criticality_tier="Tier 0", owner="Payments Engineering",
        data_classification=["PCI", "PII"], next_review_date=day(40), description="Invoices customers and settles card payments through PayStream.",
        compliance_mappings=tags(("PCI_DSS", ""), ("SOC2", "CC6.1")))
    database, _ = asset(
        "asset-customer-db", name="Customer PostgreSQL Cluster", asset_type="Database", criticality_tier="Tier 0", owner="Data Platform",
        data_classification=["PII", "Confidential"], next_review_date=day(-9), description="System of record for customer accounts.",
        compliance_mappings=tags(("NIST_800_53", "SC-28"), ("GDPR", "Art. 32")))
    firewall, _ = asset(
        "asset-edge-fw", name="Edge Firewall Pair", asset_type="Firewall", criticality_tier="Tier 1", owner="Network Security",
        data_classification=["Internal"], next_review_date=day(120), description="Internet boundary for the production network.",
        compliance_mappings=tags(("NIST_800_53", "SC-7")))
    if new_billing:
        for child, kind, note in ((database, "depends_on", "Reads and writes account data"), (firewall, "hosted_on", "Published through the edge")):
            core.create_asset_relationship(core.AssetRelationshipCreate(parent_asset_id=billing, child_asset_id=child, relationship_type=kind, notes=note))

    def intake(key: str, **f: Any) -> None:
        s.add("intake", key, "title", core.create_intake, core.IntakeCreate(**f))

    intake("intake-ai-notes", title="AI meeting notes for the sales team", requester="Jordan Lee (Sales Ops)", scope_type="External",
           data_classifications=["PII", "Confidential"], uses_ai=True,
           summary="SaaS tool that records customer calls and drafts summaries.", compliance_mappings=tags(("AI_GOVERNANCE", ""), ("GDPR", "Art. 35")))
    intake("intake-refund-portal", title="Self-service refund portal", requester="Dana Ortiz (Payments)", scope_type="Internal",
           data_classifications=["PCI"], linked_asset_id=billing, summary="New internal screen that lets support staff issue refunds.",
           compliance_mappings=tags(("PCI_DSS", "")))

    def ticket(key: str, then: Optional[dict] = None, **f: Any) -> None:
        s.add("request", key, "title", core.create_request, core.RequestCreate(**f), then=then)

    ticket("request-soc2-report", {"state": "Pending Info"}, title="Collect the renewed SOC 2 report from PayStream", priority="High",
           requester="GRC", linked_vendor_id=paystream, sla_due_date=day(-4), description="Last year's report expired. The vendor promised the new one this month.",
           compliance_mappings=tags(("SOC2", "CC9.2")))
    ticket("request-key-rotation", {"state": "In Review"}, title="Rotate database encryption keys", priority="Medium", requester="Data Platform",
           linked_asset_id=database, sla_due_date=day(21), compliance_mappings=tags(("NIST_800_53", "SC-28")))

    # ----- Layer 2: CONT -----
    def contract(key: str, then: dict, **f: Any) -> int:
        return s.add("contract", key, "title", cont.create_contract, cont.ContractCreate(**f), then=then)[0]

    def redline(key: str, parent: int, then: Optional[dict] = None, **f: Any) -> None:
        s.add("redline", key, "vendor_language", cont.create_redline, cont.RedlineCreate(**f), parent, then)

    dpa = contract("contract-aegis-dpa", {"status": "Redlining", "legal_signoff": "In Legal Review"}, vendor_id=aegis, vendor_name="AegisAI Copilot",
                   doc_type="DPA", title="Data Processing Addendum 2027", renewal_date=day(20), compliance_mappings=tags(("GDPR", "Art. 28"), ("SOC2", "CC9.2")))
    redline("redline-aegis-retention", dpa, clause_category="Data Deletion", risk_level="Critical",
            vendor_language="Provider may retain prompts for up to 30 days for abuse monitoring.",
            fallback_clause="Provider shall not retain prompts or outputs, and shall not use them to train any model.",
            analyst_notes="Blocks use with source code or personal data until resolved.", compliance_mappings=tags(("AI_GOVERNANCE", "AI-01")))
    redline("redline-aegis-breach", dpa, {"status": "Proposed"}, clause_category="Breach Notification", risk_level="High",
            vendor_language="Provider will notify Customer of a breach without undue delay.",
            fallback_clause="Provider shall notify Customer within 72 hours of confirming a breach.", compliance_mappings=tags(("GDPR", "Art. 33")))
    msa = contract("contract-paystream-msa", {"status": "Executed", "legal_signoff": "Approved"}, vendor_id=paystream, vendor_name="PayStream Global",
                   doc_type="MSA", title="Master Services Agreement 2026", effective_date=day(-300), renewal_date=day(65),
                   compliance_mappings=tags(("PCI_DSS", ""), ("SOC2", "CC9.2")))
    redline("redline-paystream-audit", msa, {"status": "Vendor Accepted"}, clause_category="Audit Rights", risk_level="Medium",
            vendor_language="Audits are limited to a review of published reports.", fallback_clause="Customer may audit once a year with 30 days' notice.")

    # ----- Layer 3: APP, PRIV, CHG, FW, IAM -----
    def review(key: str, status: str, **f: Any) -> None:
        s.add("app_review", key, "title", ops.create_app_review, ops.AppReviewCreate(**f), then={"status": status})

    review("app-refund-portal", "In Review", title="Refund portal architecture review", linked_asset_id=billing, risk_rating="High", data_flow_documented=False,
           summary="Refund approvals have no second approver, and the card data flow is not drawn yet.", compliance_mappings=tags(("SOC2", "CC8.1"), ("PCI_DSS", "")))
    review("app-usage-export", "Approved", title="Usage export to the data lake", linked_asset_id=database, risk_rating="Low", data_flow_documented=True,
           summary="Anonymised nightly export over a private link.", compliance_mappings=tags(("SOC2", "CC6.7")))

    def privacy(key: str, then: dict, **f: Any) -> None:
        s.add("privacy", key, "title", ops.create_privacy_assessment, ops.PrivacyCreate(**f), then=then)

    privacy("privacy-call-recording", {"status": "In Review", "compensating_controls": "Recording is off by default and customers are told at the start of each call.",
                                       "control_effectiveness": "Partial"},
            title="Customer call recording DPIA", assessment_type="DPIA", regulations=["GDPR"], data_subjects="Customers and prospects", legal_basis="Consent",
            cross_border_transfer=True, transfer_mechanism="SCCs", risk_level="High", compliance_mappings=tags(("GDPR", "Art. 35")))
    privacy("privacy-billing-ropa", {"status": "Approved"}, title="Billing records of processing", assessment_type="RoPA", regulations=["GDPR", "CCPA"],
            data_subjects="Customers", legal_basis="Contract", risk_level="Low", linked_asset_id=billing)

    def change(key: str, then: dict, **f: Any) -> None:
        s.add("change", key, "title", ops.create_change, ops.ChangeCreate(**f), then=then)

    change("change-db-hotfix", {"status": "Implemented", "cab_approval": "Emergency Waived"}, title="Emergency failover patch on the customer database",
           change_type="Emergency", blast_radius="High", maintenance_window="Applied outside the window", rollback_plan="Restore the previous minor version",
           linked_asset_id=database, compliance_mappings=tags(("SOC2", "CC8.1"), ("ISO_27001", "A.8.32")))
    change("change-tls", {"status": "Approved", "cab_approval": "Approved"}, title="Retire TLS 1.1 on the billing API", change_type="Normal", blast_radius="Medium",
           maintenance_window="Sunday 02:00 to 04:00", rollback_plan="Re-enable the old listener", linked_asset_id=billing)

    def rule(key: str, status: str, **f: Any) -> int:
        return s.add("firewall", key, "title", ops.create_firewall_request, ops.FirewallCreate(**f), then={"status": status})[0]

    rule("fw-vendor-ssh", "In Review", title="Vendor remote support over SSH", source_cidr="0.0.0.0/0", dest_cidr="10.20.4.15/32", port="22", direction="Inbound",
         expires_on=day(12), linked_asset_id=firewall, justification="Vendor engineers connect from changing addresses.", compliance_mappings=tags(("PCI_DSS", "1.3.1"), ("SOC2", "CC6.6")))
    rule("fw-billing-db", "Implemented", title="Billing API to customer database", source_cidr="10.20.0.0/24", dest_cidr="10.30.0.10/32", port="5432", direction="Inbound",
         linked_asset_id=database, justification="Application traffic only.", compliance_mappings=tags(("NIST_800_53", "SC-7")))

    def access(key: str, status: str, **f: Any) -> None:
        s.add("iam", key, "target_user", ops.create_iam_request, ops.IamCreate(**f), then={"status": status})

    access("iam-breakglass", "Implemented", target_user="svc-breakglass-dba", target_system="Customer PostgreSQL Cluster", access_level="Break-Glass",
           recert_due_date=day(-21), approver="Head of Data Platform", linked_asset_id=database, justification="Emergency database recovery.",
           compliance_mappings=tags(("SOC2", "CC6.2"), ("ISO_27001", "A.5.18")))
    access("iam-network-admin", "Implemented", target_user="r.khan", target_system="Edge Firewall Pair", access_level="Privileged", recert_due_date=day(30),
           approver="CISO", linked_asset_id=firewall, justification="Firewall administration.", compliance_mappings=tags(("NIST_800_53", "AC-6")))

    # ----- Layer 4: POL, AUD, BCDR, INC/AI, RISK -----
    def policy(key: str, status: str, **f: Any) -> int:
        return s.add("policy", key, "title", gov.create_policy, gov.PolicyCreate(**f), then={"status": status})[0]

    def control(key: str, result: str, **f: Any) -> None:
        s.add("control", key, "control_title", gov.create_control, gov.ControlCreate(**f), then={"test_status": result})

    access_policy = policy("policy-access", "Published", title="Access Control Policy", version="3.1", owner="CISO", next_review_date=day(60),
                           summary="Who may access what, and how access is approved and recertified.", compliance_mappings=tags(("SOC2", "CC6.1"), ("ISO_27001", "A.5.15")))
    network_policy = policy("policy-network", "In Review", title="Network Security Standard", version="2.0", category="Standard", owner="Network Security",
                            next_review_date=day(-14), summary="Boundary protection and firewall rule reviews.", compliance_mappings=tags(("NIST_800_53", "SC-7")))
    control("control-mfa", "Pass", control_title="MFA for administrative access", policy_id=access_policy, soc2_ref="CC6.1", nist_800_53_ref="IA-2", pci_dss_ref="8.4.2")
    control("control-recert", "Partial", control_title="Privileged access is recertified every quarter", policy_id=access_policy,
            soc2_ref="CC6.2", nist_800_53_ref="AC-2", iso_27001_ref="A.5.18", pci_dss_ref="7.2.4", cmmc_ref="AC.L2-3.1.1")
    control("control-boundary", "Fail", control_title="No internet-wide access to administrative ports", policy_id=network_policy,
            soc2_ref="CC6.6", nist_800_53_ref="SC-7", iso_27001_ref="A.8.20", pci_dss_ref="1.3.1", cmmc_ref="SC.L2-3.13.1")

    def audit(key: str, status: str, **f: Any) -> int:
        return s.add("audit", key, "title", gov.create_audit, gov.AuditCreate(**f), then={"status": status})[0]

    def evidence(key: str, parent: int, then: Optional[dict] = None, **f: Any) -> None:
        s.add("evidence_request", key, "request_title", gov.create_audit_evidence, gov.AuditEvidenceCreate(**f), parent, then)

    soc2 = audit("audit-soc2", "Fieldwork", title="SOC 2 Type II, current period", framework="SOC 2", auditor="External audit firm", start_date=day(-20), target_end_date=day(45))
    evidence("evidence-recert", soc2, control_ref="CC6.2", request_title="Quarterly privileged access recertification", owner="IAM Team", due_date=day(-5))
    evidence("evidence-changes", soc2, control_ref="CC8.1", request_title="Sample of 25 approved changes", owner="Change Manager", due_date=day(14))
    evidence("evidence-mfa", soc2, {"status": "Collected"}, control_ref="CC6.1", request_title="MFA enforcement settings", owner="IAM Team", due_date=day(-10))
    audit("audit-iso", "Planning", title="ISO 27001 internal audit", audit_type="Internal", framework="ISO 27001", auditor="Internal Audit", start_date=day(30), target_end_date=day(80))

    def plan(key: str, **f: Any) -> None:
        s.add("bcdr", key, "system_name", gov.create_bcdr_plan, gov.BcdrCreate(**f))

    plan("bcdr-billing", system_name="Core Billing API", bia_tier="Tier 0", rto_hours=2, rpo_hours=1, rto_actual_hours=6, rpo_actual_hours=1, failover_status="Failed",
         last_dr_test_date=day(-30), next_dr_test_date=day(15), linked_asset_id=billing, notes="Failover needed a manual DNS change.", compliance_mappings=tags(("SOC2", "A1.3"), ("ISO_27001", "A.5.30")))
    plan("bcdr-customer-db", system_name="Customer PostgreSQL Cluster", bia_tier="Tier 1", rto_hours=4, rpo_hours=1, rto_actual_hours=2.5, rpo_actual_hours=0.5,
         failover_status="Passed", last_dr_test_date=day(-60), next_dr_test_date=day(120), linked_asset_id=database, compliance_mappings=tags(("SOC2", "A1.2")))

    def incident(key: str, status: str, **f: Any) -> tuple[int, bool]:
        return s.add("incident", key, "title", gov.create_incident, gov.IncidentCreate(**f), then={"status": status})

    phishing, new_phishing = incident("incident-phishing", "Contained", title="Finance mailbox compromised by phishing", incident_type="Phishing", severity="High",
                                      containment_summary="Sessions revoked and password reset. Mailbox rules under review.", compliance_mappings=tags(("SOC2", "CC7.4"), ("ISO_27001", "A.5.26")))
    if new_phishing:
        _accept_risk("incident", phishing, {"status": "Accepted", "treatment": "Accept", "owner": "CISO", "exception_expires_on": day(25).isoformat(),
                                            "compensating_controls": "Conditional access and enhanced mailbox monitoring.", "control_effectiveness": "Partial"})
    incident("incident-misdirected-invoice", "Closed", title="Invoice emailed to the wrong customer", incident_type="Data Exposure", severity="Medium",
             linked_asset_id=billing, containment_summary="Recipient confirmed deletion. Address validation was added to the billing API.")

    def model(key: str, status: str, **f: Any) -> None:
        s.add("ai_model", key, "model_name", gov.create_ai_model, gov.AiModelCreate(**f), then={"approval_status": status})

    model("ai-qwen", "Approved", model_name="qwen3:8b", provider="Local (Ollama)", hosting_mode="Air-Gapped Local", owner="GRC",
          allowed_data_classes=["PII", "Confidential", "Internal"], guardrails_summary="Runs locally with no internet access. An analyst reviews every verdict.",
          compliance_mappings=tags(("AI_GOVERNANCE", "")))
    model("ai-aegis", "In Review", model_name="AegisAI Copilot assistant", provider="AegisAI", hosting_mode="External SaaS", owner="VP Engineering",
          allowed_data_classes=["Internal"], guardrails_summary="Pilot group only until the zero-retention clause is signed.", compliance_mappings=tags(("AI_GOVERNANCE", "AI-01")))

    s.add("risk", "risk-key-person", "title", gov.create_risk, gov.RiskCreate(
        title="Only one engineer can operate the billing platform", severity="Medium", likelihood="Medium", owner="VP Engineering", linked_asset_id=billing,
        description="Raised in the quarterly risk workshop.", compensating_controls="Runbooks written and a second engineer is in training.",
        control_effectiveness="Partial", compliance_mappings=tags(("SOC2", "CC1.4"))))

    # ----- NOTE, last so it can point at the records above -----
    def note(key: str, **f: Any) -> None:
        s.add("note", key, "title", core.create_note, core.GlobalNoteCreate(**f))

    note("note-aegis-call", title="AegisAI negotiation call", category="Red Flag", risk_rating="High", entity_type="contract", entity_id=dpa, tags=["dpa", "ai"],
         body="Their counsel will accept 72-hour breach notice, but is still pushing for 30-day prompt retention.")
    note("note-audit-kickoff", title="SOC 2 kickoff notes", category="Audit", pinned=True, entity_type="audit", entity_id=soc2, tags=["soc2"],
         body="The auditors want the privileged access recertification first. It is already late.")
    return s.created
