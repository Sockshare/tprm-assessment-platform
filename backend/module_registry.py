"""Single description of every operational record type: storage, form schema, inherent rating, and risk rules.

The workspace API, the risk sync, the admin rollup and the frontend forms are all driven from this file.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable, Optional

LEVELS = ["Low", "Medium", "High", "Critical"]
EFFECTIVENESS = ["None", "Partial", "Effective"]
RADAR_DAYS = 90
URGENT_DAYS = 30

OPS_STATUSES = ["Submitted", "In Review", "Pending Info", "Approved", "Rejected", "Implemented", "Closed"]
DATA_CLASSES = ["PII", "PHI", "PCI", "CUI", "Confidential", "Internal"]


# ---------- Deterministic scoring ----------

def worst(*levels: Optional[str]) -> str:
    known = [lv for lv in levels if lv in LEVELS]
    return max(known, key=LEVELS.index) if known else "Low"


def inherent_from(impact: str, likelihood: str = "Medium") -> str:
    """Impact, moved one level up for High likelihood or one down for Low."""
    base = LEVELS.index(impact) if impact in LEVELS else 1
    step = {"High": 1, "Low": -1}.get(likelihood, 0)
    return LEVELS[max(0, min(len(LEVELS) - 1, base + step))]


def residual_from(inherent: str, controls: Optional[str], effectiveness: Optional[str]) -> str:
    """Inherent risk less 0, 1 or 2 levels. A rating without a described control earns no reduction."""
    if inherent not in LEVELS:
        inherent = "Medium"
    if not (controls or "").strip() or effectiveness not in EFFECTIVENESS:
        return inherent
    return LEVELS[max(0, LEVELS.index(inherent) - EFFECTIVENESS.index(effectiveness))]


@dataclass
class Condition:
    """One reason a record belongs in the risk register."""
    rule: str
    message: str
    impact: str
    likelihood: str = "Medium"
    refs: tuple = ()

    @property
    def inherent(self) -> str:
        return inherent_from(self.impact, self.likelihood)


@dataclass
class Field:
    name: str
    label: str
    kind: str = "text"  # text | textarea | select | multi | date | bool | int | number | asset | vendor | policy
    options: Optional[list] = None
    required: bool = False
    default: Any = None
    create: bool = True
    edit: bool = True
    placeholder: str = ""

    def as_json(self) -> dict:
        return dict(self.__dict__)


@dataclass
class RecordType:
    key: str
    module: str
    label: str
    table: str
    code: str                       # SQL expression over alias t
    title: str
    create_path: str
    fields: list
    base_rating: Callable[[dict], str]
    status_col: Optional[str] = None
    statuses: list = field(default_factory=list)
    closed: frozenset = frozenset()
    due_col: Optional[str] = None
    due_label: str = ""
    due_closed: Optional[frozenset] = None  # statuses that end the deadline, when they differ from `closed`
    columns: list = field(default_factory=list)   # extra table columns: (row key, label)
    conditions: Callable[[dict, date], list] = lambda row, today: []
    label_frameworks: Optional[str] = None        # legacy column holding framework labels
    has_asset: bool = False
    vendor_col: Optional[str] = None
    extra_select: str = ""
    parent: Optional[tuple] = None                # (parent record type, fk column)
    signals: list = field(default_factory=list)   # (label, predicate(row, today)) extra KPI tiles

    def is_closed(self, row: dict) -> bool:
        return bool(self.status_col) and row.get(self.status_col) in self.closed

    def due(self, row: dict) -> Optional[date]:
        """The date still being tracked, or None once the record no longer needs it."""
        done = self.closed if self.due_closed is None else self.due_closed
        if not self.due_col or (self.status_col and row.get(self.status_col) in done):
            return None
        return row.get(self.due_col)

    def select(self) -> str:
        asset = ("a.asset_code AS linked_asset_code, a.name AS linked_asset_name, "
                 "a.criticality_tier AS linked_asset_tier,") if self.has_asset else ""
        join = "LEFT JOIN assets_cmdb a ON a.id = t.linked_asset_id" if self.has_asset else ""
        extra = f"{self.extra_select}," if self.extra_select else ""
        return f"SELECT t.*, {asset} {extra} {self.code} AS _code, {self.title} AS _title FROM {self.table} t {join}"


# ---------- Rules ----------

def _expiry(rule: str, what: str, due: Optional[date], today: date, expired: str, soon: str, later: str,
            refs: tuple = ()) -> list:
    if not due or due > today + timedelta(days=RADAR_DAYS):
        return []
    days = (due - today).days
    if days < 0:
        return [Condition(rule, f"{what} expired {-days} days ago", expired, refs=refs)]
    return [Condition(rule, f"{what} expires in {days} days", soon if days <= URGENT_DAYS else later, refs=refs)]


def _contract_rules(r: dict, today: date) -> list:
    if r["status"] == "Archived" or r["legal_signoff"] in ("Approved", "Waived"):
        return []
    return _expiry("CONT_EXPIRING_UNSIGNED", "Contract without legal sign-off", r["renewal_date"], today, "High", "High", "Medium",
                   (("NIST_800_53", "SA-9"),))


def _redline_rules(r: dict, today: date) -> list:
    if r["contract_status"] == "Archived" or r["risk_level"] not in ("High", "Critical"):
        return []
    return [Condition("CONT_OPEN_REDLINE", f"Open {r['risk_level']} redline: {r['clause_category']}", r["risk_level"],
                      refs=(("NIST_800_53", "SA-4"),))]


def _app_rules(r: dict, today: date) -> list:
    out = []
    if r["risk_rating"] in ("High", "Critical") and r["status"] not in ("Approved", "Rejected", "Implemented", "Closed"):
        out.append(Condition("APP_ARCH_GAP", f"Unresolved {r['risk_rating']} architecture review", r["risk_rating"],
                             refs=(("NIST_800_53", "PL-8"),)))
    if not r["data_flow_documented"] and r["status"] not in ("Rejected", "Closed"):
        impact = "High" if r["risk_rating"] in ("High", "Critical") else "Medium"
        out.append(Condition("APP_NO_DATA_FLOW", "Data flow is not documented", impact, refs=(("NIST_800_53", "AC-4"),)))
    return out


def _privacy_rules(r: dict, today: date) -> list:
    out = []
    if r["risk_level"] in ("High", "Critical") and r["status"] not in ("Approved", "Rejected", "Implemented", "Closed"):
        out.append(Condition("PRIV_HIGH_RISK", f"Unresolved {r['risk_level']} {r['assessment_type']}", r["risk_level"],
                             refs=(("NIST_800_53", "RA-8"),)))
    if r["cross_border_transfer"] and not r["transfer_approved"] and r["status"] not in ("Rejected", "Closed"):
        out.append(Condition("PRIV_TRANSFER", "Cross-border transfer is not approved", "High", refs=(("GDPR", "Art. 44"),)))
    return out


def _change_rules(r: dict, today: date) -> list:
    if r["status"] in ("Rejected", "Closed") or r["cab_approval"] == "Approved":
        return []
    live = "High" if r["status"] == "Implemented" else "Medium"
    suffix = f"without CAB approval (CAB: {r['cab_approval']})"
    refs = (("NIST_800_53", "CM-3"),)
    out = []
    if r["blast_radius"] in ("High", "Critical"):
        out.append(Condition("CHG_BLAST_RADIUS", f"{r['blast_radius']} blast-radius change {suffix}", r["blast_radius"], live, refs))
    if r["change_type"] == "Emergency":
        out.append(Condition("CHG_EMERGENCY", f"Emergency change {suffix}", "High", live, refs))
    return out


def _firewall_rules(r: dict, today: date) -> list:
    if r["status"] in ("Rejected", "Closed"):
        return []
    out = []
    if (r["rule_check_status"] or "").startswith("Flagged"):
        out.append(Condition("FW_SC7", f"Internet-wide access to sensitive port ({r['source_cidr']} to {r['dest_cidr']} port {r['port']})",
                             "High", "High", (("NIST_800_53", "SC-7"),)))
    return out + _expiry("FW_EXPIRING", "Temporary rule", r["expires_on"], today, "High", "Medium", "Low",
                         (("NIST_800_53", "SC-7"),))


def _iam_rules(r: dict, today: date) -> list:
    due = r["recert_due_date"]
    if r["status"] in ("Rejected", "Closed") or r["access_level"] not in ("Privileged", "Break-Glass") or not due or due >= today:
        return []
    likelihood = "High" if r["access_level"] == "Break-Glass" else "Medium"
    return [Condition("IAM_RECERT", f"{r['access_level']} access is {(today - due).days} days overdue for recertification",
                      "High", likelihood, (("NIST_800_53", "AC-2"),))]


def _bcdr_rules(r: dict, today: date) -> list:
    out, top = [], r["bia_tier"] in ("Tier 0", "Tier 1")
    if r["failover_status"] == "Failed":
        out.append(Condition("BCDR_TEST_FAILED", f"{r['bia_tier']} DR test failed", "High", "High" if top else "Medium",
                             (("NIST_800_53", "CP-4"),)))
    if top:
        rto, rpo = r["rto_actual_hours"], r["rpo_actual_hours"]
        refs = (("NIST_800_53", "CP-10"),)
        if rto is None or rpo is None:
            out.append(Condition("BCDR_UNVALIDATED", f"{r['bia_tier']} system has no tested RTO/RPO", "High", refs=refs))
        elif rto > r["rto_hours"] or rpo > r["rpo_hours"]:
            out.append(Condition("BCDR_TARGET_MISSED",
                                 f"Tested RTO/RPO {rto:g}h/{rpo:g}h misses target {r['rto_hours']}h/{r['rpo_hours']}h", "High", refs=refs))
    return out


def _incident_rules(r: dict, today: date) -> list:
    if r["status"] == "Closed" or r["severity"] not in ("High", "Critical"):
        return []
    return [Condition("INC_ACTIVE", f"Active {r['severity']} incident ({r['status']})", r["severity"], refs=(("NIST_800_53", "IR-4"),))]


def _ai_impact(r: dict) -> str:
    return "Medium" if r["hosting_mode"] == "Air-Gapped Local" else "High"


def _ai_rules(r: dict, today: date) -> list:
    if not r["in_use"] or r["approval_status"] not in ("In Review", "Restricted", "Rejected"):
        return []
    likelihood = "High" if r["approval_status"] == "Rejected" else "Medium"
    return [Condition("AI_UNAPPROVED", f"AI model in use while {r['approval_status']} ({r['hosting_mode']})", _ai_impact(r), likelihood,
                      (("AI_GOVERNANCE", "ISO42001-A.9.2"),))]


# ---------- Inherent ratings that are not simply a stored field ----------

def _rate_intake(r: dict) -> str:
    classes = set(r["data_classifications"] or [])
    points = 2 if classes & {"PII", "PHI", "PCI", "CUI"} else (1 if "Confidential" in classes else 0)
    points += r["scope_type"] in ("External", "Hybrid")
    points += bool(r["uses_ai"])
    return LEVELS[max(0, min(3, points - 1))]


def _overdue(value: Optional[date]) -> bool:
    return bool(value and value < date.today())


def _within(value: Optional[date], today: date) -> bool:
    return bool(value and value <= today + timedelta(days=RADAR_DAYS))


ASSET = Field("linked_asset_id", "Linked CMDB asset", "asset")
_RISK = lambda name, label="Inherent risk", default="Medium": Field(name, label, "select", LEVELS[::-1], default=default)  # noqa: E731

_TYPES = [
    # ----- Layer 1 -----
    RecordType(
        "intake", "intk", "Intake", "intake_triage_records", "t.intake_code", "t.title", "/api/core/intake",
        [
            Field("title", "Title", required=True, placeholder="Onboard external AI analytics SaaS"),
            Field("requester", "Requester", default="Analyst"),
            Field("scope_type", "Scope", "select", ["Internal", "External", "Hybrid"], default="Internal", edit=False),
            Field("data_classifications", "Data classifications", "multi", DATA_CLASSES, edit=False),
            Field("touches_company_data", "Touches company data", "bool", default=True, edit=False),
            Field("uses_ai", "Uses AI / LLM", "bool", default=False, edit=False),
            ASSET,
            Field("summary", "Summary", "textarea", placeholder="Business justification, data flows, vendor context"),
        ],
        _rate_intake, "status", ["Triaged", "In Review", "Closed"], frozenset({"Closed"}),
        columns=[("scope_type", "Scope"), ("routed_modules", "Routed to"), ("spawned_tickets", "Tickets")], has_asset=True,
        signals=[("AI-flagged", lambda r, d: r["uses_ai"]),
                 ("Sensitive data", lambda r, d: bool(set(r["data_classifications"] or []) & {"PII", "PHI", "PCI", "CUI"}))],
    ),
    RecordType(
        "asset", "cmdb", "Asset", "assets_cmdb", "t.asset_code", "t.name", "/api/core/cmdb/assets",
        [
            Field("name", "Asset name", required=True, placeholder="Core Billing API"),
            Field("asset_type", "Type", "select", ["Application", "Database", "Server", "Firewall", "SaaS"], default="Application"),
            Field("criticality_tier", "Criticality", "select", ["Tier 0", "Tier 1", "Tier 2", "Tier 3"], default="Tier 2"),
            Field("environment", "Environment", "select", ["Production", "Staging", "Development"], default="Production"),
            Field("owner", "Owner / team"),
            Field("next_review_date", "Next review", "date"),
            Field("data_classification", "Data classification", "multi", DATA_CLASSES),
            Field("description", "Description", "textarea"),
        ],
        lambda r: {"Tier 0": "Critical", "Tier 1": "High", "Tier 2": "Medium"}.get(r["criticality_tier"], "Low"),
        "status", ["Active", "Retired"], frozenset({"Retired"}), "next_review_date", "Asset review",
        columns=[("asset_type", "Type"), ("criticality_tier", "Tier"), ("owner", "Owner"), ("data_classification", "Data")],
        signals=[("Tier 0 / Tier 1", lambda r, d: r["criticality_tier"] in ("Tier 0", "Tier 1")),
                 ("No owner", lambda r, d: not (r["owner"] or "").strip())],
    ),
    RecordType(
        "request", "req", "Request", "universal_requests", "t.ticket_code", "t.title", "/api/core/requests",
        [
            Field("title", "Title", required=True),
            Field("module_key", "Module", "select", ["req", "tpra", "cont", "app", "priv", "chg", "fw", "iam", "inc_ai"], default="req", edit=False),
            Field("priority", "Priority", "select", LEVELS[::-1], default="Medium"),
            Field("requester", "Requester", default="Analyst"),
            Field("sla_due_date", "SLA due", "date"),
            ASSET, Field("linked_vendor_id", "Linked vendor", "vendor"),
            Field("description", "Description", "textarea"),
        ],
        lambda r: r["priority"], "state", OPS_STATUSES, frozenset({"Closed", "Implemented", "Rejected"}), "sla_due_date", "SLA",
        columns=[("module_key", "Module"), ("priority", "Priority"), ("requester", "Requester"), ("sla_due_date", "SLA due")],
        has_asset=True, vendor_col="linked_vendor_id",
        signals=[("Pending info", lambda r, d: r["state"] == "Pending Info"),
                 ("SLA breached", lambda r, d: _overdue(r["sla_due_date"]) and r["state"] not in ("Closed", "Implemented", "Rejected"))],
    ),
    RecordType(
        "note", "note", "Note", "global_notes", "t.note_code", "t.title", "/api/core/notes",
        [
            Field("title", "Title", required=True),
            Field("category", "Category", "select", ["General", "Meeting", "Red Flag", "Architecture", "Audit"], default="General"),
            Field("risk_rating", "Risk significance", "select", LEVELS[::-1], default="Low"),
            Field("tags", "Tags (comma-separated)", "tags"),
            Field("pinned", "Pinned", "bool", default=False),
            Field("body", "Note", "textarea", required=True),
        ],
        lambda r: worst(r["risk_rating"], "Medium" if r["category"] == "Red Flag" else "Low"),
        columns=[("category", "Category"), ("tags", "Tags"), ("entity_type", "Linked to")],
        signals=[("Pinned", lambda r, d: r["pinned"]), ("Red flags", lambda r, d: r["category"] == "Red Flag")],
    ),
    # ----- Layer 2 -----
    RecordType(
        "contract", "cont", "Contract", "contract_reviews", "t.contract_code", "t.vendor_name || ' - ' || t.title", "/api/contracts",
        [
            Field("vendor_id", "TPRA vendor", "vendor"),
            Field("vendor_name", "Vendor name", required=True, placeholder="Acme Cloud"),
            Field("title", "Document title", required=True),
            Field("doc_type", "Document type", "select", ["DPA", "MSA", "InfoSec Exhibit", "BAA", "NDA"], default="DPA"),
            Field("effective_date", "Effective", "date"), Field("renewal_date", "Renewal", "date"),
            Field("legal_signoff", "Legal sign-off", "select", ["Pending", "In Legal Review", "Approved", "Rejected", "Waived"], create=False),
            ASSET,
        ],
        lambda r: r["worst_open_redline"] or "Low", "status",
        ["Draft", "In Review", "Redlining", "Pending Legal", "Executed", "Archived"], frozenset({"Executed", "Archived"}),
        "renewal_date", "Contract renewal", frozenset({"Archived"}),
        columns=[("doc_type", "Type"), ("legal_signoff", "Legal"), ("open_redline_count", "Open redlines"), ("renewal_date", "Renewal")],
        conditions=_contract_rules, has_asset=True, vendor_col="vendor_id",
        extra_select="""(SELECT COUNT(*) FROM contract_redlines x WHERE x.contract_id = t.id) AS redline_count,
            (SELECT COUNT(*) FROM contract_redlines x WHERE x.contract_id = t.id
              AND x.status NOT IN ('Vendor Accepted', 'Fallback Accepted', 'Resolved')) AS open_redline_count,
            (SELECT x.risk_level FROM contract_redlines x WHERE x.contract_id = t.id
              AND x.status NOT IN ('Vendor Accepted', 'Fallback Accepted', 'Resolved')
              ORDER BY array_position(ARRAY['Critical','High','Medium','Low'], x.risk_level) LIMIT 1) AS worst_open_redline""",
        signals=[("Awaiting sign-off", lambda r, d: r["legal_signoff"] in ("Pending", "In Legal Review") and r["status"] != "Archived"),
                 ("With open redlines", lambda r, d: r["open_redline_count"] > 0)],
    ),
    RecordType(
        "redline", "cont", "Clause redline", "contract_redlines",
        "(SELECT c.contract_code FROM contract_reviews c WHERE c.id = t.contract_id) || '-R' || t.id",
        "t.clause_category || ' (' || (SELECT c.vendor_name FROM contract_reviews c WHERE c.id = t.contract_id) || ')'",
        "/api/contracts/{parent}/redlines",
        [
            Field("clause_category", "Clause", "select",
                  ["Breach Notification", "Subprocessors", "Audit Rights", "Liability Cap", "Data Deletion", "Encryption", "Indemnification", "Other"],
                  default="Breach Notification"),
            _RISK("risk_level", "Risk", "High"),
            Field("vendor_language", "Vendor language", "textarea", required=True),
            Field("fallback_clause", "Fallback clause", "textarea"),
            Field("analyst_notes", "Negotiation notes", "textarea"),
        ],
        lambda r: r["risk_level"], "status", ["Open", "Proposed", "Vendor Accepted", "Fallback Accepted", "Escalated", "Resolved"],
        frozenset({"Vendor Accepted", "Fallback Accepted", "Resolved"}),
        conditions=lambda r, d: [] if r["status"] in ("Vendor Accepted", "Fallback Accepted", "Resolved") else _redline_rules(r, d),
        extra_select="(SELECT c.status FROM contract_reviews c WHERE c.id = t.contract_id) AS contract_status, "
                     "(SELECT c.vendor_id FROM contract_reviews c WHERE c.id = t.contract_id) AS contract_vendor_id",
        vendor_col="contract_vendor_id", parent=("contract", "contract_id"),
    ),
    # ----- Layer 3 -----
    RecordType(
        "app_review", "app", "App review", "app_security_reviews", "t.review_code", "t.title", "/api/ops/app-reviews",
        [
            Field("title", "Application or feature", required=True),
            Field("review_type", "Review type", "select", ["Architecture Review", "API Integration", "Database Change", "Threat Model"], default="Architecture Review"),
            _RISK("risk_rating"), Field("reviewer", "Reviewer", default="Analyst"), ASSET,
            Field("data_flow_documented", "Data-flow diagram documented", "bool", default=False),
            Field("summary", "Scope and findings", "textarea"),
        ],
        lambda r: r["risk_rating"], "status", OPS_STATUSES, frozenset({"Approved", "Rejected", "Implemented", "Closed"}),
        columns=[("review_type", "Type"), ("data_flow_documented", "Data flow"), ("linked_asset_name", "Asset")],
        conditions=_app_rules, label_frameworks="frameworks", has_asset=True,
        signals=[("Missing data flow", lambda r, d: not r["data_flow_documented"] and r["status"] not in ("Rejected", "Closed"))],
    ),
    RecordType(
        "privacy", "priv", "Privacy assessment", "privacy_assessments", "t.privacy_code", "t.title", "/api/ops/privacy",
        [
            Field("title", "Processing activity", required=True),
            Field("assessment_type", "Type", "select", ["DPIA", "RoPA", "Transfer Review"], default="DPIA"),
            _RISK("risk_level"), Field("data_subjects", "Data subjects", placeholder="EU customers, employees"),
            Field("legal_basis", "Legal basis", placeholder="Consent, contract, legitimate interest"), ASSET,
            Field("cross_border_transfer", "Cross-border transfer", "bool", default=False),
            Field("transfer_mechanism", "Transfer mechanism", "select", ["", "SCCs", "Adequacy Decision", "BCRs", "Derogation"], default=""),
            Field("transfer_approved", "Transfer approved", "bool", default=False),
            Field("notes", "Notes", "textarea"),
        ],
        lambda r: r["risk_level"], "status", OPS_STATUSES, frozenset({"Approved", "Rejected", "Implemented", "Closed"}),
        columns=[("assessment_type", "Type"), ("legal_basis", "Legal basis"), ("cross_border_transfer", "Cross-border")],
        conditions=_privacy_rules, label_frameworks="regulations", has_asset=True,
        signals=[("Unapproved transfers", lambda r, d: r["cross_border_transfer"] and not r["transfer_approved"] and r["status"] not in ("Rejected", "Closed"))],
    ),
    RecordType(
        "change", "chg", "Change", "change_requests", "t.change_code", "t.title", "/api/ops/changes",
        [
            Field("title", "Change title", required=True),
            Field("change_type", "Type", "select", ["Standard", "Normal", "Emergency"], default="Normal"),
            Field("blast_radius", "Blast radius", "select", ["High", "Medium", "Low"], default="Low"),
            Field("maintenance_window", "Maintenance window", placeholder="Sun 02:00-04:00 PST"),
            Field("requester", "Requester", default="Analyst"), ASSET,
            Field("cab_approval", "CAB decision", "select", ["Pending", "Approved", "Rejected", "Emergency Waived"], create=False),
            Field("rollback_plan", "Rollback plan", "textarea"),
        ],
        lambda r: worst(r["blast_radius"], "High" if r["change_type"] == "Emergency" else "Low"),
        "status", OPS_STATUSES, frozenset({"Rejected", "Implemented", "Closed"}),
        columns=[("change_type", "Type"), ("blast_radius", "Blast radius"), ("cab_approval", "CAB"), ("maintenance_window", "Window")],
        conditions=_change_rules, has_asset=True,
        signals=[("Pending CAB", lambda r, d: r["cab_approval"] == "Pending" and r["status"] not in ("Rejected", "Closed")),
                 ("No rollback plan", lambda r, d: not (r["rollback_plan"] or "").strip() and r["status"] not in ("Rejected", "Closed"))],
    ),
    RecordType(
        "firewall", "fw", "Firewall rule", "firewall_requests", "t.fw_code", "t.title", "/api/ops/firewall",
        [
            Field("title", "Rule title", required=True),
            Field("source_cidr", "Source CIDR", required=True, placeholder="10.0.1.0/24"),
            Field("dest_cidr", "Destination CIDR", required=True, placeholder="198.51.100.1/32"),
            Field("port", "Port(s)", required=True, default="443", placeholder="443, 8000-8100 or any"),
            Field("protocol", "Protocol", "select", ["TCP", "UDP", "ICMP"], default="TCP"),
            Field("direction", "Direction", "select", ["Inbound", "Outbound"], default="Outbound"),
            Field("expires_on", "Expires", "date"), ASSET,
            Field("justification", "Business justification", "textarea"),
        ],
        lambda r: "Medium" if (r["rule_check_status"] or "").startswith("Needs Review") else "Low",
        "status", OPS_STATUSES, frozenset({"Rejected", "Closed"}), "expires_on", "Rule expiry",
        columns=[("source_cidr", "Source"), ("dest_cidr", "Destination"), ("port", "Port"), ("rule_check_status", "SC-7 check"), ("expires_on", "Expires")],
        conditions=_firewall_rules, has_asset=True,
        signals=[("SC-7 flagged", lambda r, d: (r["rule_check_status"] or "").startswith("Flagged") and r["status"] not in ("Rejected", "Closed"))],
    ),
    RecordType(
        "iam", "iam", "Access request", "iam_access_requests", "t.iam_code", "t.target_user || ' on ' || t.target_system", "/api/ops/iam",
        [
            Field("target_user", "User", required=True, placeholder="j.analyst"),
            Field("target_system", "System / role", required=True),
            Field("access_level", "Access level", "select", ["Standard", "Privileged", "Break-Glass"], default="Standard"),
            Field("recert_due_date", "Recertification due", "date"), Field("approver", "Approver"), ASSET,
            Field("justification", "Least-privilege justification", "textarea"),
        ],
        lambda r: {"Break-Glass": "High", "Privileged": "Medium"}.get(r["access_level"], "Low"),
        "status", OPS_STATUSES, frozenset({"Rejected", "Closed"}), "recert_due_date", "Recertification",
        columns=[("access_level", "Access"), ("approver", "Approver"), ("recert_due_date", "Recert due")],
        conditions=_iam_rules, has_asset=True,
        signals=[("Privileged / break-glass", lambda r, d: r["access_level"] != "Standard" and r["status"] not in ("Rejected", "Closed")),
                 ("Privileged, no recert date", lambda r, d: r["access_level"] != "Standard" and not r["recert_due_date"] and r["status"] not in ("Rejected", "Closed"))],
    ),
    # ----- Layer 4 -----
    RecordType(
        "risk", "risk", "Risk", "risk_register_items", "t.risk_code", "t.title", "/api/gov/risks",
        [
            Field("title", "Risk", required=True),
            Field("severity", "Impact", "select", LEVELS[::-1], default="High"),
            Field("likelihood", "Likelihood", "select", ["High", "Medium", "Low"], default="Medium"),
            Field("treatment", "Treatment", "select", ["Mitigate", "Accept", "Transfer", "Avoid"], default="Mitigate"),
            Field("owner", "Owner", default="Analyst"),
            Field("exception_expires_on", "Exception expires", "date"), ASSET, Field("linked_vendor_id", "Linked vendor", "vendor"),
            Field("description", "Description", "textarea"),
        ],
        lambda r: r["inherent_risk"], "status", ["Open", "In Mitigation", "Accepted", "Closed"], frozenset({"Closed"}),
        "exception_expires_on", "Exception expiry",
        columns=[("source_module", "Source"), ("source_code", "Source record"), ("treatment", "Treatment"), ("owner", "Owner"), ("exception_expires_on", "Exception expires")],
        has_asset=True, vendor_col="linked_vendor_id",
    ),
    RecordType(
        "policy", "pol", "Policy", "policy_documents", "t.policy_code", "t.title", "/api/gov/policies",
        [
            Field("title", "Policy title", required=True, placeholder="Access Control Policy"),
            Field("version", "Version", default="1.0"),
            Field("category", "Category", "select", ["Security Policy", "Standard", "Procedure", "Guideline"], default="Security Policy"),
            Field("owner", "Owner", default="GRC"), Field("next_review_date", "Next review", "date"),
            Field("summary", "Summary", "textarea"),
        ],
        lambda r: "High" if _overdue(r["next_review_date"]) and r["status"] != "Retired" else ("Medium" if r["status"] in ("Draft", "In Review") else "Low"),
        "status", ["Draft", "In Review", "Published", "Retired"], frozenset({"Retired"}), "next_review_date", "Policy review",
        columns=[("version", "Version"), ("category", "Category"), ("owner", "Owner"), ("next_review_date", "Next review")],
        signals=[("Published", lambda r, d: r["status"] == "Published")],
    ),
    RecordType(
        "control", "pol", "Crosswalk control", "control_crosswalk", "t.control_code", "t.control_title", "/api/gov/controls",
        [
            Field("control_title", "Control objective", required=True, placeholder="MFA for privileged accounts"),
            Field("policy_id", "Governing policy", "policy"),
            Field("soc2_ref", "SOC 2", placeholder="CC6.1"), Field("nist_800_53_ref", "NIST 800-53", placeholder="IA-2"),
            Field("iso_27001_ref", "ISO 27001", placeholder="A.8.5"), Field("cmmc_ref", "CMMC", placeholder="IA.L2-3.5.3"),
            Field("pci_dss_ref", "PCI-DSS", placeholder="8.4.2"), Field("gdpr_ref", "GDPR", placeholder="Art. 32"),
            Field("ccpa_ref", "CCPA/CPRA", placeholder="1798.100(e)"),
        ],
        lambda r: {"Fail": "High", "Partial": "Medium", "Untested": "Medium"}.get(r["test_status"], "Low"),
        "test_status", ["Untested", "Pass", "Partial", "Fail"], frozenset(),
        columns=[("soc2_ref", "SOC 2"), ("nist_800_53_ref", "NIST"), ("iso_27001_ref", "ISO"), ("cmmc_ref", "CMMC"), ("pci_dss_ref", "PCI"), ("gdpr_ref", "GDPR")],
        signals=[("Failing controls", lambda r, d: r["test_status"] in ("Fail", "Partial")), ("Untested", lambda r, d: r["test_status"] == "Untested")],
    ),
    RecordType(
        "audit", "aud", "Audit", "audit_engagements", "t.audit_code", "t.title", "/api/gov/audits",
        [
            Field("title", "Audit title", required=True, placeholder="FY27 SOC 2 Type II"),
            Field("audit_type", "Type", "select", ["External", "Internal"], default="External"),
            Field("framework", "Framework", "select", ["SOC 2", "NIST 800-53", "ISO 27001", "CMMC", "PCI-DSS", "GDPR", "CCPA/CPRA"], default="SOC 2", edit=False),
            Field("auditor", "Auditor / firm"), Field("start_date", "Start", "date"), Field("target_end_date", "Target end", "date"),
            ASSET, Field("notes", "Notes", "textarea"),
        ],
        lambda r: "High" if r["evidence_overdue"] or (_overdue(r["target_end_date"]) and r["status"] not in ("Completed", "Archived"))
        else ("Medium" if r["evidence_open"] else "Low"),
        "status", ["Planning", "Fieldwork", "Evidence Review", "Completed", "Archived"], frozenset({"Completed", "Archived"}),
        "target_end_date", "Audit end",
        columns=[("framework", "Framework"), ("auditor", "Auditor"), ("evidence_open", "Open requests"), ("target_end_date", "Target end")],
        label_frameworks="framework", has_asset=True,
        extra_select="""(SELECT COUNT(*) FROM audit_evidence_requests e WHERE e.audit_id = t.id) AS evidence_total,
            (SELECT COUNT(*) FROM audit_evidence_requests e WHERE e.audit_id = t.id AND e.status = 'Open') AS evidence_open,
            (SELECT COUNT(*) FROM audit_evidence_requests e WHERE e.audit_id = t.id AND e.status = 'Open'
              AND e.due_date < CURRENT_DATE) AS evidence_overdue""",
        signals=[("With open requests", lambda r, d: r["evidence_open"] > 0), ("With overdue requests", lambda r, d: r["evidence_overdue"] > 0)],
    ),
    RecordType(
        "evidence_request", "aud", "Evidence request", "audit_evidence_requests",
        "(SELECT x.audit_code FROM audit_engagements x WHERE x.id = t.audit_id) || '-E' || t.id", "t.control_ref || ': ' || t.request_title",
        "/api/gov/audits/{parent}/evidence",
        [
            Field("request_title", "Request", required=True), Field("control_ref", "Control", required=True, placeholder="CC6.1"),
            Field("owner", "Owner", default="Analyst"), Field("due_date", "Due", "date"), Field("evidence_notes", "Notes", "textarea"),
        ],
        lambda r: "Low" if r["status"] != "Open" else ("High" if _overdue(r["due_date"]) else "Medium"),
        "status", ["Open", "Collected", "Verified", "Waived"], frozenset({"Collected", "Verified", "Waived"}), "due_date", "Evidence request",
        parent=("audit", "audit_id"),
    ),
    RecordType(
        "bcdr", "bcdr", "BCDR plan", "bcdr_plans", "t.bcdr_code", "t.system_name", "/api/gov/bcdr",
        [
            Field("system_name", "System or service", required=True),
            Field("bia_tier", "BIA tier", "select", ["Tier 0", "Tier 1", "Tier 2", "Tier 3"], default="Tier 1"),
            Field("rto_hours", "RTO target (h)", "int", default=4), Field("rpo_hours", "RPO target (h)", "int", default=1),
            Field("rto_actual_hours", "Tested RTO (h)", "number"), Field("rpo_actual_hours", "Tested RPO (h)", "number"),
            Field("last_dr_test_date", "Last DR test", "date"), Field("next_dr_test_date", "Next DR test", "date"), ASSET,
            Field("notes", "Notes", "textarea"),
        ],
        lambda r: {"Tier 0": "High", "Tier 1": "High", "Tier 2": "Medium"}.get(r["bia_tier"], "Low"),
        "failover_status", ["Pending Test", "Passed", "Partial", "Failed"], frozenset({"Passed"}), "next_dr_test_date", "DR test", frozenset(),
        columns=[("bia_tier", "Tier"), ("rto_hours", "RTO"), ("rto_actual_hours", "Tested RTO"), ("rpo_hours", "RPO"), ("rpo_actual_hours", "Tested RPO"), ("next_dr_test_date", "Next test")],
        conditions=_bcdr_rules, has_asset=True,
        signals=[("Failed tests", lambda r, d: r["failover_status"] == "Failed"),
                 ("Tier 0/1 unvalidated", lambda r, d: r["bia_tier"] in ("Tier 0", "Tier 1") and (r["rto_actual_hours"] is None or r["rpo_actual_hours"] is None))],
    ),
    RecordType(
        "incident", "inc_ai", "Incident", "security_incidents", "t.incident_code", "t.title", "/api/gov/incidents",
        [
            Field("title", "Incident title", required=True),
            Field("incident_type", "Type", "select", ["Internal", "Vendor Breach", "Phishing", "Malware", "Data Exposure"], default="Internal"),
            Field("severity", "Severity", "select", LEVELS[::-1], default="High"), ASSET, Field("linked_vendor_id", "Linked vendor", "vendor"),
            Field("containment_summary", "Containment and response", "textarea"),
        ],
        lambda r: r["severity"], "status", ["Investigating", "Contained", "Eradicated", "Recovered", "Closed"], frozenset({"Closed"}),
        columns=[("incident_type", "Type"), ("severity", "Severity"), ("detected_at", "Detected")],
        conditions=_incident_rules, has_asset=True, vendor_col="linked_vendor_id",
        signals=[("Uncontained", lambda r, d: r["status"] == "Investigating")],
    ),
    RecordType(
        "ai_model", "inc_ai", "AI model", "ai_model_registry", "t.ai_code", "t.model_name", "/api/gov/ai-registry",
        [
            Field("model_name", "Model or agent", required=True), Field("provider", "Provider", default="Local (Ollama)"),
            Field("hosting_mode", "Hosting", "select", ["Air-Gapped Local", "Private VPC", "External SaaS"], default="Air-Gapped Local"),
            Field("owner", "Owner", default="Analyst"), ASSET,
            Field("in_use", "In active use", "bool", default=True),
            Field("allowed_data_classes", "Allowed data classes", "multi", DATA_CLASSES + ["Public"]),
            Field("guardrails_summary", "Guardrails", "textarea"),
        ],
        _ai_impact, "approval_status", ["In Review", "Approved", "Restricted", "Rejected", "Retired"], frozenset({"Approved", "Rejected", "Retired"}),
        columns=[("provider", "Provider"), ("hosting_mode", "Hosting"), ("in_use", "In use"), ("owner", "Owner")],
        conditions=_ai_rules, has_asset=True,
        signals=[("Unapproved in use", lambda r, d: r["in_use"] and r["approval_status"] in ("In Review", "Restricted", "Rejected"))],
    ),
]

TYPES: dict[str, RecordType] = {t.key: t for t in _TYPES}


def module_types(module_key: str, include_children: bool = False) -> list[RecordType]:
    return [t for t in _TYPES if t.module == module_key and (include_children or not t.parent)]


def fetch_rows(cur, rt: RecordType, record_id: Optional[int] = None, parent_id: Optional[int] = None) -> list[dict]:
    clauses, params = [], []
    if record_id is not None:
        clauses.append("t.id = %s")
        params.append(record_id)
    if parent_id is not None and rt.parent:
        clauses.append(f"t.{rt.parent[1]} = %s")
        params.append(parent_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    cur.execute(f"{rt.select()} {where} ORDER BY t.id DESC", params)
    return cur.fetchall()


def score(rt: RecordType, row: dict, today: Optional[date] = None) -> dict:
    """Inherent and residual rating for one record, plus the register conditions behind it."""
    conditions = rt.conditions(row, today or date.today())
    base = rt.base_rating(row)
    inherent = base if rt.key == "risk" else worst(base, *[c.inherent for c in conditions])
    return {
        "inherent_risk": inherent,
        "residual_risk": residual_from(inherent, row.get("compensating_controls"), row.get("control_effectiveness")),
        "conditions": conditions,
    }
