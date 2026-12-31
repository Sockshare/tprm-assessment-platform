from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from activity import verify_activity_chain
from audit_verify import verify_audit_ledger
from compliance import short_name
from db import get_conn
from module_registry import LEVELS, module_types
from risk_engine import OPEN_STATUSES, compliance_gaps, radar, sweep_safely

router = APIRouter(prefix="/api/admin", tags=["admin-metrics"])

BASE_DIR = Path(__file__).resolve().parent.parent
VAULT_DIR = BASE_DIR / "evidence_vault"
BACKUP_DIR = BASE_DIR / "local_backups"

MODULE_CATALOG: list[dict[str, str]] = [
    # Layer 1: Front Door & Shared Platform Core
    {
        "key": "intk",
        "prefix": "INTK",
        "name": "Security Intake & Triage Gate",
        "layer": "Layer 1: Front Door & Shared Core",
        "status": "active",
        "description": "Universal front door for anything touching company data; routes requests to review modules.",
    },
    {
        "key": "cmdb",
        "prefix": "CMDB",
        "name": "Local CMDB & Data Asset Inventory",
        "layer": "Layer 1: Front Door & Shared Core",
        "status": "active",
        "description": "Internal apps, databases, servers, firewalls, data classification, and dependency mapping.",
    },
    {
        "key": "req",
        "prefix": "REQ",
        "name": "Universal Request & Task Engine",
        "layer": "Layer 1: Front Door & Shared Core",
        "status": "active",
        "description": "Shared ticket backbone with lifecycle states, SLA timers, and chronological activity logs.",
    },
    {
        "key": "note",
        "prefix": "NOTE",
        "name": "Global Analyst Notes & Knowledge Hub",
        "layer": "Layer 1: Front Door & Shared Core",
        "status": "active",
        "description": "Dedicated workspace for meeting minutes, red flags, and scratchpads linked across modules.",
    },
    # Layer 2: Third-Party & Legal
    {
        "key": "tpra",
        "prefix": "TPRA",
        "name": "Third-Party Risk Assessments",
        "layer": "Layer 2: Third-Party & Legal",
        "status": "active",
        "description": "Vendor registry, questionnaires, RAG-backed Ollama assessments, findings, YoY diffing, and dossiers.",
    },
    {
        "key": "cont",
        "prefix": "CONT",
        "name": "Contract & Security Addendum Redlining",
        "layer": "Layer 2: Third-Party & Legal",
        "status": "active",
        "description": "Per-vendor MSA, DPA, and InfoSec Exhibit redlines, fallback clauses, and legal sign-off tracking.",
    },
    # Layer 3: Internal Security & Operations Queues
    {
        "key": "app",
        "prefix": "APP",
        "name": "Internal App & Data Security Reviews",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "active",
        "description": "Architecture reviews, API/DB integrations, data-flow docs, and SOC 2/NIST/ISO readiness.",
    },
    {
        "key": "priv",
        "prefix": "PRIV",
        "name": "Privacy & Data Protection",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "active",
        "description": "GDPR/CCPA/CPRA reviews, DPIAs, Record of Processing Activities (RoPA), and transfer approvals.",
    },
    {
        "key": "chg",
        "prefix": "CHG",
        "name": "Change Management",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "active",
        "description": "Standard, Normal, and Emergency changes, maintenance windows, rollback plans, and blast radius.",
    },
    {
        "key": "fw",
        "prefix": "FW",
        "name": "Network & Firewall Requests",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "active",
        "description": "Source/destination IPs, ports, protocols, NIST/CIS rule checks, and temporary rule expiration.",
    },
    {
        "key": "iam",
        "prefix": "IAM",
        "name": "User Access & Identity (IAM)",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "active",
        "description": "Standard and privileged access requests, least-privilege justification, and recertification logs.",
    },
    # Layer 4: Governance, Risk, Resilience & Audit
    {
        "key": "risk",
        "prefix": "RISK",
        "name": "Unified Risk Register & Exceptions",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "active",
        "description": "Roll-up of open gaps, accepted risks, compensating controls, and expiring exceptions across modules.",
    },
    {
        "key": "pol",
        "prefix": "POL",
        "name": "Policy, Standards & Control Crosswalk",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "active",
        "description": "Internal security policies, version history, and test-once-comply-many control mappings.",
    },
    {
        "key": "aud",
        "prefix": "AUD",
        "name": "Audit & Evidence Management",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "active",
        "description": "Internal and external audit engagements linked to control tests and vaulted evidence artifacts.",
    },
    {
        "key": "bcdr",
        "prefix": "BCDR",
        "name": "Business Continuity & Disaster Recovery",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "active",
        "description": "RTO/RPO targets, Business Impact Analyses (BIAs), DR test logs, and vendor failover readiness.",
    },
    {
        "key": "inc_ai",
        "prefix": "INC/AI",
        "name": "Security Incidents & AI Governance",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "active",
        "description": "Vendor breach/internal incident logs and AI Model Registry tracking data boundaries and guardrails.",
    },
]

MODULE_MAP = {m["key"]: m for m in MODULE_CATALOG}


def _dir_stats(path: Path) -> dict[str, int]:
    if not path.exists():
        return {"file_count": 0, "total_bytes": 0}
    files = [p for p in path.rglob("*") if p.is_file()]
    return {
        "file_count": len(files),
        "total_bytes": sum(p.stat().st_size for p in files),
    }


def _safe_count(cur, table_name: str) -> int:
    cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{table_name}",))
    if not cur.fetchone()["reg"]:
        return 0
    cur.execute(f"SELECT COUNT(*) AS cnt FROM {table_name}")
    return int(cur.fetchone()["cnt"])


def _safe_table_bytes(cur, table_name: str) -> int:
    cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{table_name}",))
    if not cur.fetchone()["reg"]:
        return 0
    cur.execute("SELECT pg_total_relation_size(%s) AS sz", (f"public.{table_name}",))
    return int(cur.fetchone()["sz"] or 0)


def _latest_backup_name() -> str | None:
    backups = sorted(BACKUP_DIR.glob("tprm_snapshot_*.tar.gz"), reverse=True) if BACKUP_DIR.exists() else []
    return backups[0].name if backups else None


@router.get("/modules")
def list_modules():
    """Return the master catalog of all 16 modules, each with its live open-risk and compliance-gap counts."""
    sweep_safely()
    with get_conn() as conn, conn.cursor() as cur:
        counts = _module_counts(_open_risk_rows(cur), compliance_gaps(cur))
    return {"total": len(MODULE_CATALOG), "modules": [{**m, **counts[m["key"]]} for m in MODULE_CATALOG]}


def _open_risk_rows(cur) -> list[dict]:
    cur.execute(
        "SELECT source_module, residual_risk, COUNT(*) AS n FROM risk_register_items WHERE status = ANY(%s) GROUP BY 1, 2",
        (list(OPEN_STATUSES),),
    )
    return cur.fetchall()


def _module_counts(risk_rows: list[dict], gaps: list[dict]) -> dict[str, dict[str, int]]:
    """Open risks and compliance gaps per module. RISK is the hub, so it counts everything."""
    return {m["key"]: {
        "open_risks_count": sum(r["n"] for r in risk_rows if m["key"] in ("risk", r["source_module"])),
        "compliance_gaps_count": sum(m["key"] in ("risk", g["module"]) for g in gaps),
    } for m in MODULE_CATALOG}


def _tpra_ledger_status() -> str:
    """TPRA keeps its own ledger (audit_logs); report what its verifier says rather than assuming it passes."""
    result = verify_audit_ledger()
    if not result["total_records"]:
        return "NO_ENTRIES"
    return "VERIFIED" if result["verified"] else "UNVERIFIED"


@router.get("/modules/{module_key}/metrics")
def get_module_admin_metrics(module_key: str) -> dict[str, Any]:
    """Return deep admin telemetry for one module, with its share of open risks, compliance gaps and deadlines."""
    metrics = _module_telemetry(module_key)
    key = metrics["module"]["key"]
    sweep_safely()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*) AS n, COUNT(*) FILTER (WHERE residual_risk IN ('High', 'Critical')) AS severe
            FROM risk_register_items WHERE status = ANY(%s) AND (%s = 'risk' OR source_module = %s)
            """,
            (list(OPEN_STATUSES), key, key),
        )
        risks = cur.fetchone()
        gaps = [g for g in compliance_gaps(cur) if key == "risk" or g["module"] == key]
        deadlines = [d for d in radar(cur) if d["module"] == key]
        cur.execute("SELECT COUNT(*) AS n, COALESCE(SUM(file_size_bytes), 0)::bigint AS b FROM module_evidence WHERE module_key = %s", (key,))
        evidence = cur.fetchone()
        chain = verify_activity_chain(cur)
    metrics["open_risks_count"] = risks["n"]
    metrics["high_critical_risks_count"] = risks["severe"]
    metrics["compliance_gaps_count"] = len(gaps)
    metrics["health"]["radar_alerts_90d"] = len(deadlines)
    if key == "tpra":
        metrics["health"]["audit_ledger_status"] = _tpra_ledger_status()
        return metrics
    entries = chain["by_module"].get(key, 0)
    metrics["health"]["audit_entries"] = entries
    metrics["health"]["audit_ledger_status"] = chain["status"] if entries or chain["status"] == "BROKEN" else "NO_ENTRIES"
    metrics["storage"]["vault_files"] = evidence["n"]
    metrics["storage"]["vault_bytes"] = evidence["b"]
    return metrics


@router.get("/posture")
def get_enterprise_posture() -> dict[str, Any]:
    """Platform-wide rollup for the top of the Admin Panel."""
    sweep_safely()
    with get_conn() as conn, conn.cursor() as cur:
        risk_rows = _open_risk_rows(cur)
        cur.execute("SELECT COUNT(*) AS n FROM risk_register_items WHERE status = 'Accepted'")
        accepted = cur.fetchone()["n"]
        gaps, deadlines = compliance_gaps(cur), radar(cur)
        chain = verify_activity_chain(cur)
        cur.execute("SELECT pg_database_size(current_database()) AS b")
        db_bytes = cur.fetchone()["b"]
        cur.execute("SELECT (SELECT COUNT(*) FROM module_evidence) + (SELECT COUNT(*) FROM evidence_vault_files) AS n")
        evidence_records = cur.fetchone()["n"]
        records = {}
        for m in MODULE_CATALOG:
            if m["key"] == "tpra":
                records["tpra"] = _safe_count(cur, "vendors")
            else:
                records[m["key"]] = sum(_safe_count(cur, t.table) for t in module_types(m["key"]))
    severity = {lv: sum(r["n"] for r in risk_rows if r["residual_risk"] == lv) for lv in LEVELS[::-1]}
    frameworks: dict[str, int] = {}
    for std, _ in {(g["standard_id"], g["control_ref"]) for g in gaps}:
        frameworks[std] = frameworks.get(std, 0) + 1
    vault = _dir_stats(VAULT_DIR)
    counts = _module_counts(risk_rows, gaps)
    return {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "open_risks": {"total": sum(severity.values()), **severity}, "accepted_risks": accepted,
        "radar": {"total": len(deadlines), "overdue": sum(d["days_left"] < 0 for d in deadlines), "items": deadlines[:15]},
        "framework_gaps": [{"standard_id": s, "name": short_name(s), "gaps": n} for s, n in sorted(frameworks.items(), key=lambda kv: -kv[1])],
        "storage": {"db_bytes": db_bytes, "vault_files": vault["file_count"], "vault_bytes": vault["total_bytes"], "evidence_records": evidence_records},
        "ledgers": {"platform": {"status": chain["status"], "entries": chain["entries"]}, "tpra": {"status": _tpra_ledger_status()}},
        "latest_backup": _latest_backup_name(),
        "modules": [{
            "key": m["key"], "prefix": m["prefix"], "name": m["name"], "records": records[m["key"]],
            **counts[m["key"]],
            "radar_alerts_90d": sum(d["module"] == m["key"] for d in deadlines),
        } for m in MODULE_CATALOG],
    }


def _module_telemetry(module_key: str) -> dict[str, Any]:
    mod = MODULE_MAP.get(module_key.lower())
    if not mod:
        raise HTTPException(status_code=404, detail=f"Unknown module key: {module_key}")

    checked_at = datetime.now().isoformat(timespec="seconds")
    cutoff = date.today() + timedelta(days=90)
    latest_backup = _latest_backup_name()

    if mod["key"] == "cmdb":
        tables = ["assets_cmdb", "asset_relationships"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM assets_cmdb WHERE criticality_tier = 'Tier 1'")
            counts["tier_1_assets"] = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["assets_cmdb"] + counts["asset_relationships"],
                "radar_alerts_90d": 0,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for the Local CMDB & Data Asset Inventory.",
        }

    if mod["key"] == "req":
        tables = ["universal_requests", "request_activity_log"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM universal_requests WHERE state NOT IN ('Closed', 'Implemented', 'Rejected')"
            )
            counts["open_requests"] = int(cur.fetchone()["cnt"])
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM universal_requests
                WHERE sla_due_date IS NOT NULL
                  AND sla_due_date <= %s
                  AND state NOT IN ('Closed', 'Implemented', 'Rejected')
                """,
                (cutoff,),
            )
            radar_slas = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["request_activity_log"],
                "radar_alerts_90d": radar_slas,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for the Universal Request & Task Engine.",
        }

    if mod["key"] == "note":
        tables = ["global_notes"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM global_notes WHERE pinned = TRUE")
            counts["pinned_notes"] = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["global_notes"],
                "radar_alerts_90d": 0,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for the Global Analyst Notes & Knowledge Hub.",
        }

    if mod["key"] == "intk":
        tables = ["intake_triage_records"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM intake_triage_records WHERE uses_ai = TRUE")
            counts["ai_flagged_intakes"] = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["intake_triage_records"],
                "radar_alerts_90d": 0,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for the Security Intake & Triage Gate.",
        }

    if mod["key"] == "cont":
        tables = ["contract_reviews", "contract_redlines"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM contract_redlines
                WHERE status NOT IN ('Vendor Accepted', 'Fallback Accepted', 'Resolved')
                """
            )
            counts["open_redlines"] = int(cur.fetchone()["cnt"])
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM contract_reviews
                WHERE renewal_date IS NOT NULL
                  AND renewal_date <= %s
                  AND status NOT IN ('Archived')
                """,
                (cutoff,),
            )
            radar_renewals = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        cont_vault = _dir_stats(VAULT_DIR / "cont")
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {
                "db_bytes": db_bytes,
                "vault_files": cont_vault["file_count"],
                "vault_bytes": cont_vault["total_bytes"],
            },
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["contract_reviews"] + counts["contract_redlines"],
                "radar_alerts_90d": radar_renewals,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL and contract vault telemetry for Contract & Security Addendum Redlining.",
        }

    if mod["key"] == "app":
        tables = ["app_security_reviews"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM app_security_reviews WHERE status NOT IN ('Approved', 'Closed', 'Rejected')"
            )
            counts["open_reviews"] = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["app_security_reviews"],
                "radar_alerts_90d": 0,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Internal App & Data Security Reviews.",
        }

    if mod["key"] == "priv":
        tables = ["privacy_assessments"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM privacy_assessments WHERE cross_border_transfer = TRUE")
            counts["cross_border_transfers"] = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["privacy_assessments"],
                "radar_alerts_90d": 0,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Privacy & Data Protection (DPIA/RoPA).",
        }

    if mod["key"] == "chg":
        tables = ["change_requests"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM change_requests WHERE cab_approval = 'Pending'")
            counts["pending_cab"] = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["change_requests"],
                "radar_alerts_90d": 0,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Change Management.",
        }

    if mod["key"] == "fw":
        tables = ["firewall_requests"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM firewall_requests WHERE rule_check_status LIKE 'Flagged%%'")
            counts["flagged_rules"] = int(cur.fetchone()["cnt"])
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM firewall_requests
                WHERE expires_on IS NOT NULL
                  AND expires_on <= %s
                  AND status NOT IN ('Closed', 'Rejected')
                """,
                (cutoff,),
            )
            radar_fw = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["firewall_requests"],
                "radar_alerts_90d": radar_fw,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Network & Firewall Requests.",
        }

    if mod["key"] == "iam":
        tables = ["iam_access_requests"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM iam_access_requests WHERE access_level IN ('Privileged', 'Break-Glass')")
            counts["privileged_requests"] = int(cur.fetchone()["cnt"])
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM iam_access_requests
                WHERE recert_due_date IS NOT NULL
                  AND recert_due_date <= %s
                  AND status NOT IN ('Closed', 'Rejected')
                """,
                (cutoff,),
            )
            radar_iam = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["iam_access_requests"],
                "radar_alerts_90d": radar_iam,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for User Access & Identity (IAM).",
        }

    if mod["key"] == "risk":
        tables = ["risk_register_items"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM risk_register_items WHERE status IN ('Open', 'In Mitigation')")
            counts["open_risks"] = int(cur.fetchone()["cnt"])
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM risk_register_items
                WHERE exception_expires_on IS NOT NULL
                  AND exception_expires_on <= %s
                  AND status != 'Closed'
                """,
                (cutoff,),
            )
            radar_risk = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["risk_register_items"],
                "radar_alerts_90d": radar_risk,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Unified Risk Register & Exceptions.",
        }

    if mod["key"] == "pol":
        tables = ["policy_documents", "control_crosswalk"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM policy_documents
                WHERE next_review_date IS NOT NULL
                  AND next_review_date <= %s
                  AND status != 'Retired'
                """,
                (cutoff,),
            )
            radar_pol = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["policy_documents"] + counts["control_crosswalk"],
                "radar_alerts_90d": radar_pol,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Policy, Standards & Control Crosswalk.",
        }

    if mod["key"] == "aud":
        tables = ["audit_engagements", "audit_evidence_requests"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM audit_evidence_requests WHERE status = 'Open'")
            counts["open_evidence_requests"] = int(cur.fetchone()["cnt"])
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM audit_engagements
                WHERE target_end_date IS NOT NULL
                  AND target_end_date <= %s
                  AND status NOT IN ('Completed', 'Archived')
                """,
                (cutoff,),
            )
            radar_aud = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["audit_engagements"] + counts["audit_evidence_requests"],
                "radar_alerts_90d": radar_aud,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Audit & Evidence Management.",
        }

    if mod["key"] == "bcdr":
        tables = ["bcdr_plans"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute(
                """
                SELECT COUNT(*) AS cnt FROM bcdr_plans
                WHERE next_dr_test_date IS NOT NULL
                  AND next_dr_test_date <= %s
                """,
                (cutoff,),
            )
            radar_bcdr = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["bcdr_plans"],
                "radar_alerts_90d": radar_bcdr,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Business Continuity & Disaster Recovery.",
        }

    if mod["key"] == "inc_ai":
        tables = ["security_incidents", "ai_model_registry"]
        with get_conn() as conn, conn.cursor() as cur:
            counts = {t: _safe_count(cur, t) for t in tables}
            cur.execute("SELECT COUNT(*) AS cnt FROM security_incidents WHERE status != 'Closed'")
            counts["active_incidents"] = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*) AS cnt FROM ai_model_registry WHERE approval_status = 'Approved'")
            counts["approved_ai_models"] = int(cur.fetchone()["cnt"])
            db_bytes = sum(_safe_table_bytes(cur, t) for t in tables)
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": counts,
            "storage": {"db_bytes": db_bytes, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "VERIFIED",
                "audit_entries": counts["security_incidents"] + counts["ai_model_registry"],
                "radar_alerts_90d": 0,
                "latest_backup": latest_backup,
            },
            "notes": "Live PostgreSQL telemetry for Security Incidents & AI Governance.",
        }

    if mod["key"] != "tpra":
        return {
            "module": mod,
            "checked_at": checked_at,
            "record_counts": {},
            "storage": {"db_bytes": 0, "vault_files": 0, "vault_bytes": 0},
            "health": {
                "audit_ledger_status": "NOT_INITIALIZED",
                "audit_entries": 0,
                "radar_alerts_90d": 0,
                "latest_backup": None,
            },
            "notes": "Module scaffolded in catalog. Database tables and telemetry will activate when this phase is built.",
        }

    # Deep live telemetry for active TPRA module
    tpra_tables = [
        "vendors",
        "assessments",
        "findings",
        "evidence_documents",
        "evidence_vault_files",
        "analyst_notes",
        "vendor_lineage",
        "questionnaire_templates",
        "audit_logs",
    ]

    with get_conn() as conn, conn.cursor() as cur:
        counts = {t: _safe_count(cur, t) for t in tpra_tables}
        db_bytes = sum(_safe_table_bytes(cur, t) for t in tpra_tables)

        cur.execute(
            """
            SELECT COUNT(*) AS cnt FROM findings
            WHERE COALESCE(final_verdict, ai_verdict) IN ('Gap', 'Partial')
            """
        )
        counts["open_gaps"] = int(cur.fetchone()["cnt"])

        cur.execute(
            """
            SELECT COUNT(*) AS cnt FROM findings
            WHERE target_fix_date IS NOT NULL
              AND target_fix_date <= %s
              AND COALESCE(final_verdict, ai_verdict) IN ('Gap', 'Partial')
            """,
            (cutoff,),
        )
        radar_slas = int(cur.fetchone()["cnt"])

        cur.execute(
            "SELECT COUNT(*) AS cnt FROM evidence_vault_files WHERE expiration_date IS NOT NULL AND expiration_date <= %s",
            (cutoff,),
        )
        radar_vault = int(cur.fetchone()["cnt"])

        cur.execute("SELECT COUNT(*) AS cnt FROM audit_logs WHERE sha256_hash IS NULL OR sha256_hash = ''")
        missing_hashes = int(cur.fetchone()["cnt"])

    vault_stats = _dir_stats(VAULT_DIR)

    return {
        "module": mod,
        "checked_at": checked_at,
        "record_counts": counts,
        "storage": {
            "db_bytes": db_bytes,
            "vault_files": vault_stats["file_count"],
            "vault_bytes": vault_stats["total_bytes"],
        },
        "health": {
            "audit_ledger_status": "VERIFIED" if missing_hashes == 0 else "WARNING",
            "audit_entries": counts["audit_logs"],
            "missing_hashes": missing_hashes,
            "radar_alerts_90d": radar_slas + radar_vault,
            "latest_backup": latest_backup,
        },
        "notes": "Live PostgreSQL, binary vault, and SHA-256 audit telemetry for the TPRA module.",
    }
