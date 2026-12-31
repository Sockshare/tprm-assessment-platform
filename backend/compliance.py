"""Universal framework/control tagging, validated against the standards library in backend/standards."""
import re
from typing import Any, Iterable, Optional

from fastapi import HTTPException
from pydantic import BaseModel

from engine import load_standards_catalog

# Shown first in pickers; every other standard in the library is supported too.
PRIMARY_STANDARDS = ["SOC2", "NIST_800_53", "ISO_27001", "CMMC_L2", "PCI_DSS", "GDPR", "CCPA_CPRA"]

SHORT_NAMES = {
    "SOC2": "SOC 2", "NIST_800_53": "NIST 800-53", "ISO_27001": "ISO 27001", "CMMC_L1": "CMMC L1", "CMMC_L2": "CMMC L2",
    "CMMC_L3": "CMMC L3", "PCI_DSS": "PCI-DSS", "GDPR": "GDPR", "CCPA_CPRA": "CCPA/CPRA", "HIPAA": "HIPAA",
    "NIST_CSF_2": "NIST CSF 2.0", "NIST_800_171": "NIST 800-171", "FEDRAMP": "FedRAMP", "CSA_CCM": "CSA CCM",
    "CIS_V8": "CIS v8", "PRIVACY": "Privacy Baseline", "AI_GOVERNANCE": "AI Governance", "TPRM_BASELINE": "TPRM Baseline",
}

# Labels the original forms store in frameworks[] / regulations[] / framework.
_LABELS = {re.sub(r"[^a-z0-9]", "", name.lower()): std for std, name in SHORT_NAMES.items()}
_LABELS.update({"cmmc": "CMMC_L2", "ccpa": "CCPA_CPRA", "cpra": "CCPA_CPRA", "pcidss": "PCI_DSS", "soc2typeii": "SOC2"})

CROSSWALK_COLUMNS = {
    "soc2_ref": ("SOC2",), "nist_800_53_ref": ("NIST_800_53", "FEDRAMP"), "iso_27001_ref": ("ISO_27001",),
    "cmmc_ref": ("CMMC_L1", "CMMC_L2", "CMMC_L3"), "pci_dss_ref": ("PCI_DSS",), "gdpr_ref": ("GDPR",),
    "ccpa_ref": ("CCPA_CPRA",),
}


class MappingIn(BaseModel):
    standard_id: str
    control_ref: str = ""


def short_name(standard_id: str) -> str:
    return SHORT_NAMES.get(standard_id, standard_id)


def standard_from_label(label: str) -> Optional[str]:
    if label in load_standards_catalog():
        return label
    return _LABELS.get(re.sub(r"[^a-z0-9]", "", (label or "").lower()))


def resolve(standard_id: str, control_ref: str = "") -> tuple[str, str]:
    """Return the canonical (standard, control) pair, or raise 400 if the library does not have it."""
    std = standard_from_label(standard_id)
    if not std:
        raise HTTPException(status_code=400, detail=f"Unknown compliance framework: {standard_id}")
    ref = (control_ref or "").strip()
    if not ref:
        return std, ""
    for ctrl in load_standards_catalog()[std]["controls"]:
        if ctrl["control_id"].lower() == ref.lower():
            return std, ctrl["control_id"]
    raise HTTPException(status_code=400, detail=f"{short_name(std)} has no control '{ref}' in the standards library")


def add_mappings(
    cur, module_key: str, record_type: str, record_id: int, pairs: Iterable[tuple[str, str]],
    origin: str = "analyst", actor: str = "Analyst",
) -> list[tuple[str, str]]:
    added = []
    for std, ref in dict.fromkeys(pairs):
        cur.execute(
            """
            INSERT INTO compliance_mappings (module_key, record_type, record_id, standard_id, control_ref, origin, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (record_type, record_id, standard_id, control_ref) DO NOTHING
            RETURNING id
            """,
            (module_key, record_type, record_id, std, ref, origin, actor),
        )
        if cur.fetchone():
            added.append((std, ref))
    return added


def _split_refs(text: Optional[str]) -> set[str]:
    return {part.strip().lower() for part in re.split(r"[,;\n]+", text or "") if part.strip()}


def crosswalk_refs(row: dict) -> list[tuple[str, str]]:
    """The library controls one crosswalk row points at. Free text the library does not know is skipped."""
    found = []
    for col, standards in CROSSWALK_COLUMNS.items():
        for ref in _split_refs(row.get(col)):
            for std in standards:
                match = next((c["control_id"] for c in load_standards_catalog()[std]["controls"] if c["control_id"].lower() == ref), None)
                if match:
                    found.append((std, match))
                    break
    return found


def load_crosswalk(cur) -> dict[tuple[str, str], list[dict]]:
    """Index crosswalk entries by every (standard, control) they reference."""
    cur.execute("SELECT * FROM control_crosswalk")
    index: dict[tuple[str, str], list[dict]] = {}
    for row in cur.fetchall():
        entry = {k: row[k] for k in ("id", "control_code", "control_title", "test_status")}
        for col, standards in CROSSWALK_COLUMNS.items():
            for ref in _split_refs(row.get(col)):
                for std in standards:
                    index.setdefault((std, ref), []).append(entry)
    return index


def load_mappings(cur, record_type: Optional[str] = None, record_id: Optional[int] = None) -> dict[tuple[str, int], list[dict]]:
    """Mappings grouped by record, each joined to the crosswalk controls that cover it."""
    clauses, params = [], []  # type: list[str], list[Any]
    if record_type:
        clauses.append("record_type = %s")
        params.append(record_type)
    if record_id is not None:
        clauses.append("record_id = %s")
        params.append(record_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    crosswalk = load_crosswalk(cur)
    cur.execute(f"SELECT * FROM compliance_mappings {where} ORDER BY standard_id, control_ref", params)
    grouped: dict[tuple[str, int], list[dict]] = {}
    for m in cur.fetchall():
        grouped.setdefault((m["record_type"], m["record_id"]), []).append({
            "id": m["id"], "standard_id": m["standard_id"], "standard_name": short_name(m["standard_id"]),
            "control_ref": m["control_ref"], "origin": m["origin"],
            "crosswalk": crosswalk.get((m["standard_id"], m["control_ref"].lower()), []) if m["control_ref"] else [],
        })
    return grouped
