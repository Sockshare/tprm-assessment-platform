from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from db import get_conn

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
        "status": "planned",
        "description": "Universal front door for anything touching company data; routes requests to review modules.",
    },
    {
        "key": "cmdb",
        "prefix": "CMDB",
        "name": "Local CMDB & Data Asset Inventory",
        "layer": "Layer 1: Front Door & Shared Core",
        "status": "planned",
        "description": "Internal apps, databases, servers, firewalls, data classification, and dependency mapping.",
    },
    {
        "key": "req",
        "prefix": "REQ",
        "name": "Universal Request & Task Engine",
        "layer": "Layer 1: Front Door & Shared Core",
        "status": "planned",
        "description": "Shared ticket backbone with lifecycle states, SLA timers, and chronological activity logs.",
    },
    {
        "key": "note",
        "prefix": "NOTE",
        "name": "Global Analyst Notes & Knowledge Hub",
        "layer": "Layer 1: Front Door & Shared Core",
        "status": "planned",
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
        "status": "planned",
        "description": "Per-vendor MSA, DPA, and InfoSec Exhibit redlines, fallback clauses, and legal sign-off tracking.",
    },
    # Layer 3: Internal Security & Operations Queues
    {
        "key": "app",
        "prefix": "APP",
        "name": "Internal App & Data Security Reviews",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "planned",
        "description": "Architecture reviews, API/DB integrations, data-flow docs, and SOC 2/NIST/ISO readiness.",
    },
    {
        "key": "priv",
        "prefix": "PRIV",
        "name": "Privacy & Data Protection",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "planned",
        "description": "GDPR/CCPA/CPRA reviews, DPIAs, Record of Processing Activities (RoPA), and transfer approvals.",
    },
    {
        "key": "chg",
        "prefix": "CHG",
        "name": "Change Management",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "planned",
        "description": "Standard, Normal, and Emergency changes, maintenance windows, rollback plans, and blast radius.",
    },
    {
        "key": "fw",
        "prefix": "FW",
        "name": "Network & Firewall Requests",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "planned",
        "description": "Source/destination IPs, ports, protocols, NIST/CIS rule checks, and temporary rule expiration.",
    },
    {
        "key": "iam",
        "prefix": "IAM",
        "name": "User Access & Identity (IAM)",
        "layer": "Layer 3: Internal Security & Ops",
        "status": "planned",
        "description": "Standard and privileged access requests, least-privilege justification, and recertification logs.",
    },
    # Layer 4: Governance, Risk, Resilience & Audit
    {
        "key": "risk",
        "prefix": "RISK",
        "name": "Unified Risk Register & Exceptions",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "planned",
        "description": "Roll-up of open gaps, accepted risks, compensating controls, and expiring exceptions across modules.",
    },
    {
        "key": "pol",
        "prefix": "POL",
        "name": "Policy, Standards & Control Crosswalk",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "planned",
        "description": "Internal security policies, version history, and test-once-comply-many control mappings.",
    },
    {
        "key": "aud",
        "prefix": "AUD",
        "name": "Audit & Evidence Management",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "planned",
        "description": "Internal and external audit engagements linked to control tests and vaulted evidence artifacts.",
    },
    {
        "key": "bcdr",
        "prefix": "BCDR",
        "name": "Business Continuity & Disaster Recovery",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "planned",
        "description": "RTO/RPO targets, Business Impact Analyses (BIAs), DR test logs, and vendor failover readiness.",
    },
    {
        "key": "inc_ai",
        "prefix": "INC/AI",
        "name": "Security Incidents & AI Governance",
        "layer": "Layer 4: Governance, Risk & Audit",
        "status": "planned",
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


@router.get("/modules")
def list_modules():
    """Return the master catalog of all 16 modules for the Main Screen and Admin Panel."""
    return {"total": len(MODULE_CATALOG), "modules": MODULE_CATALOG}


@router.get("/modules/{module_key}/metrics")
def get_module_admin_metrics(module_key: str) -> dict[str, Any]:
    """Return deep admin telemetry strictly for the selected module."""
    mod = MODULE_MAP.get(module_key.lower())
    if not mod:
        raise HTTPException(status_code=404, detail=f"Unknown module key: {module_key}")

    checked_at = datetime.now().isoformat(timespec="seconds")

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
    cutoff = date.today() + timedelta(days=90)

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
    backups = sorted(BACKUP_DIR.glob("tprm_snapshot_*.tar.gz"), reverse=True) if BACKUP_DIR.exists() else []
    latest_backup = backups[0].name if backups else None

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
