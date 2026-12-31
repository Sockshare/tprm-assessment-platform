#!/usr/bin/env python3
"""Fetch official catalogs and convert them into backend/standards/*.json.

Covers the standards whose text is published by governments and may be reproduced:
NIST_800_53, NIST_800_171, FEDRAMP, CMMC_L1/L2/L3, NIST_CSF_2, HIPAA, GDPR, CCPA_CPRA and the
NIST AI RMF part of AI_GOVERNANCE. Every other file in backend/standards/ is maintained by hand
and is never touched by this script.

    python backend/scripts/import_official_catalogs.py                 # everything
    python backend/scripts/import_official_catalogs.py --only HIPAA    # one standard
    python backend/scripts/import_official_catalogs.py --cache DIR     # keep/reuse downloads

Needs `pdftotext` (poppler-utils) for the CMMC practice names and the CCPA texts.
default_severity, sla_days, delivery_models and suggested_addendum are this platform's own
triage metadata; they are not part of the source publications.
"""
import argparse
import html
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import httpx

from catalog_common import ALL_MODELS, STANDARDS_DIR, clean, make_control, write_standard

NIST = "https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov"
# GSA/fedramp-automation was withdrawn from GitHub; the OSCAL Foundation maintains the baselines.
FEDRAMP = "https://raw.githubusercontent.com/OSCAL-Foundation/fedramp-resources/main/baselines/rev5/json"
CSRC = "https://csrc.nist.gov/files/pubs/sp/800"
ECFR = "https://www.ecfr.gov/api/versioner/v1"
CPPA = "https://cppa.ca.gov/regulations/pdf"

SOURCES = {
    "53.json": f"{NIST}/SP800-53/rev5/json/NIST_SP-800-53_rev5_catalog.json",
    **{f"53_{b}.json": f"{NIST}/SP800-53/rev5/json/NIST_SP-800-53_rev5_{b}-baseline_profile.json"
       for b in ("LOW", "MODERATE", "HIGH", "PRIVACY")},
    **{f"fr_{b}.json": f"{FEDRAMP}/FedRAMP_rev5_{b}-baseline-resolved-profile_catalog.json"
       for b in ("LOW", "MODERATE", "HIGH", "LI-SaaS")},
    "171r3.json": f"{NIST}/SP800-171/rev3/json/NIST_SP800-171_rev3_catalog.json",
    "csf.json": f"{NIST}/CSF/v2.0/json/NIST_CSF_v2.0_catalog.json",
    "airmf.json": f"{NIST}/AI100-1/ver1/json/NIST_AI-RMF_v1_catalog.json",
    "171a.xlsx": f"{CSRC}/171/a/final/docs/sp800-171a-assessment-procedures.xlsx",
    "172a.xlsx": f"{CSRC}/172/a/final/docs/sp800-172a-assessment-procedures.xlsx",
    "cmmcl2.pdf": "https://dodcio.defense.gov/Portals/0/Documents/CMMC/AssessmentGuideL2v2.pdf",
    "titles.json": f"{ECFR}/titles.json",
    "hipaa.xml": f"{ECFR}/full/{{45}}/title-45.xml?part=164",
    "cmmc.xml": f"{ECFR}/full/{{32}}/title-32.xml?part=170",
    "far.xml": f"{ECFR}/full/{{48}}/title-48.xml?part=52&section=52.204-21",
    "gdpr.xhtml": "https://publications.europa.eu/resource/celex/02016R0679-20160504",
    "ccpa.pdf": f"{CPPA}/20270101_ccpa_statute.pdf",
    "regs.pdf": f"{CPPA}/ccpa_regs_coic.pdf",
}
NEEDS = {
    "NIST_800_53": ["53.json", "53_LOW.json", "53_MODERATE.json", "53_HIGH.json", "53_PRIVACY.json"],
    "NIST_800_171": ["171a.xlsx", "171r3.json", "cmmcl2.pdf", "cmmc.xml"],
    "CMMC_L1": ["far.xml", "171a.xlsx", "cmmc.xml"],
    "CMMC_L2": ["171a.xlsx", "cmmcl2.pdf", "cmmc.xml"],
    "CMMC_L3": ["171a.xlsx", "172a.xlsx", "cmmcl2.pdf", "cmmc.xml"],
    "FEDRAMP": ["53.json", "fr_LOW.json", "fr_MODERATE.json", "fr_HIGH.json", "fr_LI-SaaS.json"],
    "NIST_CSF_2": ["csf.json"],
    "HIPAA": ["hipaa.xml"],
    "GDPR": ["gdpr.xhtml"],
    "CCPA_CPRA": ["ccpa.pdf", "regs.pdf"],
    "AI_GOVERNANCE": ["airmf.json"],
}


# ---------------------------------------------------------------- download

def fetch_all(names: List[str], cache: Path) -> None:
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) standards-importer"}
    with httpx.Client(follow_redirects=True, timeout=60, headers=headers) as client:
        def get(name: str, dates: Dict[str, str]) -> None:
            dest = cache / name
            if dest.exists() and dest.stat().st_size:
                return
            url = SOURCES[name]
            for title, day in dates.items():
                url = url.replace("{" + title + "}", day)
            extra = {}
            if name == "gdpr.xhtml":
                extra = {"Accept": "application/xhtml+xml", "Accept-Language": "eng"}
            for attempt in range(3):
                try:
                    resp = client.get(url, headers=extra)
                    resp.raise_for_status()
                    break
                except httpx.HTTPError as exc:
                    if attempt == 2:
                        raise SystemExit(f"Could not download {name} from {url}: {exc}")
            partial = dest.with_name(dest.name + ".part")
            partial.write_bytes(resp.content)
            partial.replace(dest)

        dates: Dict[str, str] = {}
        if any(SOURCES[n].startswith(ECFR) for n in names):
            get("titles.json", {})
            titles = json.loads((cache / "titles.json").read_text())["titles"]
            dates = {str(t["number"]): t["up_to_date_as_of"] for t in titles if t["up_to_date_as_of"]}
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda n: get(n, dates), names))


def pdf_text(path: Path) -> str:
    try:
        return subprocess.run(["pdftotext", "-layout", str(path), "-"], check=True,
                              capture_output=True).stdout.decode("utf-8")
    except FileNotFoundError:
        raise SystemExit("pdftotext not found: install poppler-utils")


def xlsx_rows(path: Path) -> List[List[str]]:
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        shared = ["".join(t.text or "" for t in si.iter(f"{ns}t"))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        best: List[List[str]] = []
        for name in z.namelist():
            if not re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name):
                continue
            rows = []
            for row in ET.fromstring(z.read(name)).iter(f"{ns}row"):
                cells = [""] * 7
                for c in row.iter(f"{ns}c"):
                    col = ord(c.get("r", "A")[0]) - 65
                    v = c.find(f"{ns}v")
                    if v is not None and col < 7:
                        cells[col] = shared[int(v.text)] if c.get("t") == "s" else (v.text or "")
                rows.append(cells)
            if len(rows) > len(best):
                best = rows
    return best


# ---------------------------------------------------------------- platform metadata

FAMILY_CLAUSE = {
    "Access Control": "Require least-privilege, uniquely attributable access with documented approval, periodic review and prompt revocation",
    "Awareness and Training": "Require role-based security and privacy training at hire and annually, with completion records available on request",
    "Audit and Accountability": "Require protected, time-synchronized audit logs, defined retention and log availability for investigations",
    "Assessment, Authorization, and Monitoring": "Require independent annual assessment, delivery of results and tracked remediation of findings",
    "Security Assessment": "Require independent annual assessment, delivery of results and tracked remediation of findings",
    "Security Assessment and Monitoring": "Require independent annual assessment, delivery of results and tracked remediation of findings",
    "Configuration Management": "Require hardened baselines, controlled changes and a maintained component inventory",
    "Contingency Planning": "Require tested backup, recovery and continuity plans that meet agreed RTO and RPO",
    "Identification and Authentication": "Require unique identities, phishing-resistant MFA and managed authenticators",
    "Incident Response": "Require a tested incident response plan, contractual notification deadlines and cooperation with investigations",
    "Maintenance": "Require authorized, supervised and logged maintenance, including remote sessions",
    "Media Protection": "Require protection, tracking and certified sanitization of media holding client data",
    "Physical and Environmental Protection": "Require controlled, logged facility access and environmental safeguards, including at hosting providers",
    "Physical Protection": "Require controlled, logged facility access and environmental safeguards, including at hosting providers",
    "Planning": "Require a maintained system security plan and rules of behavior, available for review",
    "Program Management": "Require a governed, resourced security and privacy program with a named accountable owner",
    "Personnel Security": "Require screening before access, same-day revocation at termination and flow-down to contractors",
    "Personally Identifiable Information Processing and Transparency": "Limit personal data processing to documented purposes and authorities, with notice and consent support",
    "Risk Assessment": "Require recurring risk assessment and vulnerability management with severity-based remediation deadlines",
    "System and Services Acquisition": "Require secure development, developer testing and supported components throughout the service life cycle",
    "System and Communications Protection": "Require boundary protection, isolation and validated encryption in transit and at rest",
    "System and Information Integrity": "Require timely flaw remediation, malicious code protection and continuous monitoring",
    "Supply Chain Risk Management": "Require supply chain risk management, provenance records and flow-down to subcontractors",
}

# Existing contract language carried over from the original sample catalog.
NIST_ADDENDUM = {
    "AC-3": "Require quarterly RBAC access reviews for accounts touching client environments.",
    "AU-2": "Specify 12-month immutable audit log retention and SIEM export availability.",
    "SR-3": "Require SBOM availability and third-party vulnerability disclosure commitments.",
}
NIST_CRITICAL = {
    "AC-2", "AC-3", "AC-6", "AC-17", "IA-2", "IA-2(1)", "IA-2(2)", "IA-5", "IR-4", "IR-6", "RA-5",
    "SC-7", "SC-8", "SC-8(1)", "SC-12", "SC-13", "SC-28", "SC-28(1)", "SI-2", "SI-3", "SI-4", "CP-9",
}
# Facility, hardware and media controls are operated by whoever runs the infrastructure.
INFRA_FAMILIES = {"Physical and Environmental Protection", "Physical Protection", "Media Protection", "Maintenance"}


def models_for(family: str) -> List[str]:
    return ["SaaS", "PaaS", "IaaS"] if family in INFRA_FAMILIES else list(ALL_MODELS)


def clause(family: str, reference: str) -> str:
    return f"{FAMILY_CLAUSE[family]}, consistent with {reference}."


# ---------------------------------------------------------------- OSCAL helpers

def walk(node: Dict[str, Any], family: str = "") -> Iterator[Tuple[str, Dict[str, Any]]]:
    for g in node.get("groups", []):
        yield from walk(g, g["title"])
    for c in node.get("controls", []):
        yield family, c
        yield from walk(c, family)


def prop(node: Dict[str, Any], name: str, cls: Optional[str] = None) -> str:
    for p in node.get("props", []):
        if p["name"] == name and p.get("class") == cls:
            return p["value"]
    return ""


def withdrawn(c: Dict[str, Any]) -> bool:
    return prop(c, "status").lower() == "withdrawn"


INSERT = re.compile(r"\{\{\s*insert:\s*param,\s*([^}\s]+)\s*\}\}")


class Params:
    """Renders OSCAL parameter insertions as NIST-style [Assignment]/[Selection] text."""

    def __init__(self, params: List[Dict[str, Any]], values: Optional[Dict[str, str]] = None,
                 shared: Optional[Dict[str, Dict[str, Any]]] = None):
        # A few enhancements (e.g. IA-13(3)) insert a parameter that belongs to another control.
        self.by_id = {**(shared or {}), **{p["id"]: p for p in params}}
        self.values = values or {}
        self.used: set = set()

    def fill(self, text: str) -> str:
        return INSERT.sub(lambda m: self.render(m.group(1)), text)

    def render(self, pid: str) -> str:
        p = self.by_id[pid]
        parts = [x["value"] for x in p.get("props", []) if x["name"] == "aggregates"]
        if pid in self.values:
            self.used.add(pid)
            return f"[FedRAMP Assignment: {self.fill(self.values[pid])}]"
        assigned = [q for q in parts if q in self.values]
        if assigned:
            self.used.update(assigned)
            return "[FedRAMP Assignment: " + "; ".join(
                f"{self.by_id[q].get('label', q)}: {self.values[q]}" for q in assigned) + "]"
        if "select" in p:
            sel = p["select"]
            many = " (one or more)" if sel.get("how-many") == "one-or-more" else ""
            return f"[Selection{many}: " + "; ".join(self.fill(c) for c in sel.get("choice", [])) + "]"
        label = re.sub(r"^organization-defined\s+", "", p.get("label", "value"))
        return f"[Assignment: organization-defined {label}]"


def statement_text(part: Dict[str, Any], fill: Callable[[str], str], depth: int = 0) -> str:
    label = prop(part, "label")
    label = re.sub(r"^SR-[\d.]+\.?(.*)$", lambda m: (m.group(1).split(".")[-1] + ".") if m.group(1) else "", label)
    line = f"{label} {fill(part.get('prose', ''))}".strip()
    children = [statement_text(p, fill, depth + 1) for p in part.get("parts", []) if p["name"] in ("item", "statement")]
    return "\n".join(x for x in [line, *children] if x)


def objective_list(c: Dict[str, Any], fill: Callable[[str], str]) -> List[str]:
    """Every SP 800-53A determination statement: ODP definitions, then the objectives themselves."""
    out: List[str] = []
    for p in c.get("params", []):
        label = prop(p, "label", "sp800-53a") or prop(p, "label")
        if "ODP" not in label:
            continue
        if "select" in p:
            out.append(f"{label}: one or more of the following is selected: " + "; ".join(fill(x) for x in p["select"].get("choice", [])))
        for g in p.get("guidelines", []):
            out.append(f"{label}: {fill(g['prose'])}")

    def visit(part: Dict[str, Any]) -> None:
        label = prop(part, "label", "sp800-53a")
        if not label and part.get("id", "").startswith("assessment-objective_DS-"):
            label = re.sub(r"\.(\d+)$", r"[\1]", part["id"].split("DS-")[1]) if re.search(r"[a-z]\.\d+$|\d\d\.\d\d\.\d\d\.\d+$", part["id"]) else part["id"].split("DS-")[1]
        if part.get("prose"):
            out.append(f"{label}: {fill(part['prose'])}" if label else fill(part["prose"]))
        for q in part.get("parts", []):
            if q["name"] == "assessment-objective":
                visit(q)

    objs = [p for p in c.get("parts", []) if p["name"] == "assessment-objective"]
    for part in sorted(objs, key=lambda p: p.get("id", "")) if len(objs) > 1 else objs:
        visit(part)
    return out


def load_catalog(cache: Path, name: str) -> Dict[str, Any]:
    return json.loads((cache / name).read_text(encoding="utf-8"))["catalog"]


# ---------------------------------------------------------------- NIST SP 800-53 / FedRAMP

def build_800_53(cache: Path) -> None:
    baselines: Dict[str, List[str]] = {}
    for key, tag in (("LOW", "Low"), ("MODERATE", "Moderate"), ("HIGH", "High"), ("PRIVACY", "Privacy")):
        profile = json.loads((cache / f"53_{key}.json").read_text())["profile"]
        for imp in profile["imports"]:
            for inc in imp.get("include-controls", []):
                for cid in inc["with-ids"]:
                    baselines.setdefault(cid, []).append(tag)

    catalog = load_catalog(cache, "53.json")
    titles = {c["id"]: c["title"] for _, c in walk(catalog)}
    shared = {p["id"]: p for _, c in walk(catalog) for p in c.get("params", [])}
    controls = []
    for family, c in walk(catalog):
        if withdrawn(c):
            continue
        cid, tags = prop(c, "label"), baselines.get(c["id"], [])
        params = Params(c.get("params", []), shared=shared)
        title = c["title"]
        if "." in c["id"]:
            title = f"{titles[c['id'].split('.')[0]]} | {title}"
        if cid in NIST_CRITICAL:
            severity = "Critical"
        elif cid.endswith("-1") or not {"Low", "Moderate"} & set(tags):
            severity = "Medium" if tags else "Low"
        else:
            severity = "High" if "Low" in tags else "Medium"
        controls.append(make_control(
            cid, title, family,
            "\n".join(statement_text(p, params.fill) for p in c["parts"] if p["name"] == "statement"),
            objective_list(c, params.fill), severity,
            NIST_ADDENDUM.get(cid) or clause(family, f"NIST SP 800-53 Rev. 5 {cid}"),
            tags, models_for(family)))
    write_standard(
        "NIST_800_53", "NIST SP 800-53 Security and Privacy Controls",
        f"Rev. 5 (Release {catalog['metadata']['version']})", "Federal & Enterprise Security",
        "NIST OSCAL content (usnistgov/oscal-content), including SP 800-53A objectives and SP 800-53B baselines.",
        controls)


def build_fedramp(cache: Path) -> None:
    order = [("LOW", "Low"), ("MODERATE", "Moderate"), ("HIGH", "High"), ("LI-SaaS", "LI-SaaS")]
    found: Dict[str, Dict[str, Dict[str, Any]]] = {}
    families: Dict[str, str] = {}
    for key, tag in order:
        for family, c in walk(load_catalog(cache, f"fr_{key}.json")):
            found.setdefault(c["id"], {})[tag] = c
            families[c["id"]] = family
    titles = {cid: next(iter(v.values()))["title"] for cid, v in found.items()}
    nist = {p["id"]: p for _, c in walk(load_catalog(cache, "53.json")) for p in c.get("params", [])}

    def merge(per_tag: Dict[str, str]) -> str:
        """One value when the baselines agree, otherwise each value labelled with its baselines."""
        if len(set(per_tag.values())) == 1:
            return next(iter(per_tag.values()))
        groups: Dict[str, List[str]] = {}
        for tag, value in per_tag.items():
            groups.setdefault(value, []).append(tag)
        return "; ".join(f"{'/'.join(t)}: {v}" for v, t in groups.items())

    controls = []
    for oid in sorted(found, key=lambda i: [int(x) if x.isdigit() else x for x in re.split(r"[-.]", i)]):
        versions = found[oid]
        base = next(versions[t] for t in ("High", "Moderate", "Low", "LI-SaaS") if t in versions)
        cid, family = prop(base, "label"), families[oid]

        assigned: Dict[str, Dict[str, str]] = {}
        extras: Dict[str, Dict[str, str]] = {}
        for tag, c in versions.items():
            for p in c.get("params", []):
                # The LI-SaaS profile repeats the Low constraint, so drop duplicates.
                text = "; ".join(dict.fromkeys(clean(k["description"]) for k in p.get("constraints", []) if k.get("description")))
                if text:
                    assigned.setdefault(p["id"], {})[tag] = text
            own = Params(c.get("params", []))
            for part in c.get("parts", []):
                if part["name"] == "item":
                    def flat(q: Dict[str, Any]) -> None:
                        if q.get("prose"):
                            label = prop(q, "label") or ("Guidance:" if q["name"] == "guidance" else "Requirement:")
                            extras.setdefault(clean(f"{label} {own.fill(q['prose'])}"), {})[tag] = ""
                        for r in q.get("parts", []):
                            flat(r)
                    flat(part)
        present = list(versions)
        values = {}
        for pid, per in assigned.items():
            full = {t: per.get(t, "no FedRAMP value assigned") for t in present}
            values[pid] = merge(full)
        params = Params(base.get("params", []), {k: v for k, v in values.items() if k in {p["id"] for p in base.get("params", [])}})
        text = "\n".join(statement_text(p, params.fill) for p in base["parts"] if p["name"] == "statement")
        # A constraint on a parameter the statement never inserts still has to be visible.
        rest = [f"{pid}: {v}" for pid, v in values.items() if pid not in params.used]
        if rest:
            text += "\nOther FedRAMP parameter assignments:\n" + "\n".join(rest)
        if extras:
            text += "\nAdditional FedRAMP Requirements and Guidance:\n" + "\n".join(
                note if len(tags) == len(present) else f"({'/'.join(tags)}) {note}" for note, tags in extras.items())
        methods = sorted({p["value"] for p in versions.get("LI-SaaS", {}).get("props", [])
                          if p["name"] == "method" and p.get("class") == "FedRAMP-Tailored-LI-SaaS"})
        if methods:
            text += f"\nLI-SaaS tailoring: {', '.join(methods)}"

        title = base["title"]
        if "." in oid and oid.split(".")[0] in titles:
            title = f"{titles[oid.split('.')[0]]} | {title}"
        tags = [t for _, t in order if t in versions]
        severity = ("Critical" if cid in NIST_CRITICAL else "Medium" if cid.endswith("-1") or "Low" not in tags else "High")
        # FedRAMP drops a parameter's label or choices when it sets a value; the objectives still need them.
        whole = {**base, "params": [p if "label" in p or "select" in p else {**nist.get(p["id"], {}), **p}
                                    for p in base.get("params", [])]}
        plain = Params(whole["params"])
        controls.append(make_control(
            cid, title, family, text, objective_list(whole, plain.fill), severity,
            NIST_ADDENDUM.get(cid) or clause(family, f"FedRAMP Rev. 5 {cid}"), tags, models_for(family)))
    write_standard(
        "FEDRAMP", "FedRAMP Security Controls Baselines", "Rev. 5 (Low, Moderate, High, LI-SaaS)",
        "Federal Cloud Authorization",
        "FedRAMP Rev. 5 OSCAL resolved baselines, maintained at OSCAL-Foundation/fedramp-resources.", controls)


# ---------------------------------------------------------------- SP 800-171 / CMMC

def assessment_workbook(path: Path) -> Dict[str, Dict[str, Any]]:
    """SP 800-171A / 800-172A workbook -> {requirement id: family, text, objectives}."""
    out: Dict[str, Dict[str, Any]] = {}
    family, current = "", None
    for row in xlsx_rows(path)[1:]:
        fam, ident, _, text, objective = (" ".join(clean(x).split()) for x in row[:5])
        family = fam or family
        if re.fullmatch(r"3\.\d+\.\d+e?", ident):
            current = out.setdefault(ident, {
                "family": family.replace("Incident and Response", "Incident Response"), "text": text, "objectives": []})
            # A requirement with a single objective states it on its own row: "Determine if <objective>".
            single = re.sub(r"^determine if:?\s*", "", objective, flags=re.I)
            if single:
                current["objectives"].append(f"{ident}: {single}")
        elif re.match(r"3\.\d+\.\d+e?(_ODP)?\.?\s*\[", ident) and current is not None and objective:
            current["objectives"].append(f"{ident.replace(' ', '').replace('.[', '[')}: {objective}")
    if "3.13.12" in out and not out["3.13.12"]["text"]:  # blank in the workbook; text from SP 800-171 Rev. 2
        out["3.13.12"]["text"] = ("Prohibit remote activation of collaborative computing devices and provide "
                                  "indication of devices in use to users present at the device.")
    for ident, d in out.items():  # 3.1.22 has stray text on its heading row in addition to [a]-[e]
        if len(d["objectives"]) > 1:
            d["objectives"] = [o for o in d["objectives"] if not o.startswith(f"{ident}: ")]
    return out


def cmmc_titles(cache: Path) -> Dict[str, str]:
    text = pdf_text(cache / "cmmcl2.pdf")
    out: Dict[str, str] = {}
    for m in re.finditer(r"([A-Z]{2}\.L2-3\.\d+\.\d+)\s+[–-]\s+(.+?)(?:\s*\[(?:CUI|FCI)[^\]]*\])?\s*\.{3,}", text):
        out.setdefault(m.group(1), " ".join(m.group(2).split()))
    return out


def cmmc_rule(cache: Path) -> str:
    raw = (cache / "cmmc.xml").read_text(encoding="utf-8")
    return html.unescape(re.sub(r"<[^>]+>", "", raw))


def dod_points(rule: str) -> Dict[str, int]:
    """Point values from the CMMC scoring methodology, 32 CFR 170.24(c)(2)."""
    body = rule[rule.index("(1) For NIST SP 800-171 R2 basic and derived"):]
    five = body[:body.index("(2) For basic and derived")]
    three = body[len(five):body.index("(3) All remaining derived")]
    points = {}
    for value, chunk in ((5, five), (3, three)):
        for req in re.findall(r"L2-\s?(3\.\d+\.\d+)", chunk):
            points[req] = value
    points["3.5.3"] = points["3.13.11"] = 5  # partial credit possible; worst case is 5
    points["3.12.4"] = 5                     # without an SSP no assessment can be completed
    return points


SEVERITY_BY_POINTS = {5: "Critical", 3: "High", 1: "Medium"}


def level2(cache: Path) -> List[Dict[str, Any]]:
    reqs, titles = assessment_workbook(cache / "171a.xlsx"), cmmc_titles(cache)
    points = dod_points(cmmc_rule(cache))
    by_req = {k.split("-", 1)[1]: (k, v) for k, v in titles.items()}
    return [{"req": r, "id": by_req[r][0], "title": by_req[r][1], "points": points.get(r, 1), **d}
            for r, d in reqs.items()]


def build_800_171(cache: Path) -> None:
    controls = []
    points = {}
    for r in level2(cache):
        points[r["req"]] = r["points"]
        controls.append(make_control(
            r["req"], r["title"], r["family"], r["text"], r["objectives"], SEVERITY_BY_POINTS[r["points"]],
            clause(r["family"], f"NIST SP 800-171 Rev. 2 {r['req']}"), ["Rev 2"], models_for(r["family"])))
    catalog = load_catalog(cache, "171r3.json")
    for family, c in walk(catalog):
        if withdrawn(c):
            continue
        cid = prop(c, "sort-id")
        params = Params(c.get("params", []))
        legacy = ".".join(str(int(x)) for x in cid.split("."))
        severity = SEVERITY_BY_POINTS[points.get(legacy, 1)]
        controls.append(make_control(
            cid, c["title"], family,
            "\n".join(statement_text(p, params.fill) for p in c["parts"] if p["name"] == "statement"),
            objective_list(c, params.fill), severity,
            clause(family, f"NIST SP 800-171 Rev. 3 {cid}"), ["Rev 3"], models_for(family)))
    write_standard(
        "NIST_800_171", "NIST SP 800-171 Protecting CUI in Nonfederal Systems", "Rev. 2 and Rev. 3",
        "Controlled Unclassified Information",
        "SP 800-171 Rev. 2 with SP 800-171A objectives (NIST CSRC workbook); Rev. 3 with SP 800-171A Rev. 3 objectives "
        "(NIST OSCAL content). Rev. 2 short titles are the CMMC practice names.", controls)


L1_TITLES = {
    "i": "Authorized Access Control", "ii": "Transaction & Function Control", "iii": "External Connections",
    "iv": "Control Public Information", "v": "Identification", "vi": "Authentication", "vii": "Media Disposal",
    "viii": "Limit Physical Access", "ix": "Manage Visitors & Physical Access", "x": "Boundary Protection",
    "xi": "Public-Access System Separation", "xii": "Flaw Remediation", "xiii": "Malicious Code Protection",
    "xiv": "Update Malicious Code Protection", "xv": "System & File Scanning",
}


def build_cmmc_l1(cache: Path) -> None:
    reqs = assessment_workbook(cache / "171a.xlsx")
    far = html.unescape(re.sub(r"<[^>]+>", "", (cache / "far.xml").read_text(encoding="utf-8")))
    practices = dict(re.findall(r"^\(([ivx]+)\)\s+(.+)$", far[far.index("(b)"):far.index("(2) Other requirements")], re.M))
    rule = cmmc_rule(cache)
    table = rule[rule.index("Table 2 to § 170.15(c)(1)(ii)"):rule.index("* Three of the 48 CFR")]
    mapping: Dict[str, List[str]] = {}
    domains: Dict[str, str] = {}
    for dom, num, req in re.findall(r"([A-Z]{2})\.L1-b\.1\.([ivx]+)[^\n]*\n\s*(3\.\d+\.\d+)", table):
        mapping.setdefault(num, []).append(req)
        domains[num] = dom
    controls = []
    for num, title in L1_TITLES.items():
        family = reqs[mapping[num][0]]["family"]
        objectives = [re.sub(r"\bCUI\b", "FCI", o) for r in mapping[num] for o in reqs[r]["objectives"]]
        severity = "Critical" if num in ("i", "ii", "v", "vi", "x", "xii", "xiii") else "High"
        controls.append(make_control(
            f"{domains[num]}.L1-b.1.{num}", title, family, practices[num], objectives, severity,
            clause(family, f"FAR 52.204-21(b)(1)({num})"), ["L1"], models_for(family)))
    write_standard(
        "CMMC_L1", "CMMC Level 1 (Foundational)", "CMMC 2.0 (32 CFR Part 170)", "Defense Industrial Base",
        "FAR 52.204-21(b)(1) via eCFR; objectives from SP 800-171A as mapped by 32 CFR 170.15, with FCI substituted for CUI.",
        controls)


def cmmc_l2_controls(cache: Path) -> List[Dict[str, Any]]:
    l1 = {r for r in re.findall(r"\n\s*(3\.\d+\.\d+)\s*\n", (lambda t: t[t.index("Table 2 to § 170.15(c)(1)(ii)"):t.index("* Three of the 48 CFR")])(cmmc_rule(cache)))}
    return [make_control(
        r["id"], r["title"], r["family"], r["text"], r["objectives"], SEVERITY_BY_POINTS[r["points"]],
        clause(r["family"], f"CMMC practice {r['id']}"), (["L1"] if r["req"] in l1 else []) + ["L2"],
        models_for(r["family"])) for r in level2(cache)]


def build_cmmc_l2(cache: Path) -> None:
    write_standard(
        "CMMC_L2", "CMMC Level 2 (Advanced)", "CMMC 2.0 (32 CFR Part 170)", "Defense Industrial Base",
        "SP 800-171 Rev. 2 requirements and SP 800-171A objectives; practice names from the DoD CMMC Level 2 Assessment "
        "Guide; severity follows the 5/3/1 point values in 32 CFR 170.24.", cmmc_l2_controls(cache))


L3_TITLES = {
    "3.1.2e": "Organizationally Controlled Assets", "3.1.3e": "Secured Information Transfer",
    "3.2.1e": "Advanced Threat Awareness", "3.2.2e": "Practical Training Exercises",
    "3.4.1e": "Authoritative Repository", "3.4.2e": "Automated Detection & Remediation",
    "3.4.3e": "Automated Inventory", "3.5.1e": "Bidirectional Authentication",
    "3.5.3e": "Block Untrusted Assets", "3.6.1e": "Security Operations Center",
    "3.6.2e": "Cyber Incident Response Team", "3.9.2e": "Adverse Information",
    "3.11.1e": "Threat-Informed Risk Assessment", "3.11.2e": "Threat Hunting",
    "3.11.3e": "Advanced Risk Identification", "3.11.4e": "Security Solution Rationale",
    "3.11.5e": "Security Solution Effectiveness", "3.11.6e": "Supply Chain Risk Response",
    "3.11.7e": "Supply Chain Risk Plan", "3.12.1e": "Penetration Testing",
    "3.13.4e": "Isolation", "3.14.1e": "Integrity Verification",
    "3.14.3e": "Specialized Asset Security", "3.14.6e": "Threat-Guided Intrusion Detection",
}


def build_cmmc_l3(cache: Path) -> None:
    enhanced = assessment_workbook(cache / "172a.xlsx")
    rule = cmmc_rule(cache)
    table = rule[rule.index("Table 1 to § 170.14(c)(4)"):rule.index("* Roman numerals in parentheses")]
    controls = cmmc_l2_controls(cache)
    for c in controls:
        c["baseline_tags"].append("L3")
    for cid, req, text in re.findall(r"\)\s+([A-Z]{2}\.L3-(3\.\d+\.\d+e))\s*\n\s*(.+)", table):
        d = enhanced[req]
        severity = "Critical" if req in ("3.5.1e", "3.6.1e", "3.6.2e", "3.11.2e", "3.12.1e", "3.13.4e") else "High"
        controls.append(make_control(
            cid, L3_TITLES[req], d["family"], text, d["objectives"], severity,
            clause(d["family"], f"CMMC practice {cid}"), ["L3"], models_for(d["family"])))
    write_standard(
        "CMMC_L3", "CMMC Level 3 (Expert)", "CMMC 2.0 (32 CFR Part 170)", "Defense Industrial Base",
        "All Level 2 practices plus the 24 SP 800-172 requirements selected in 32 CFR 170.14(c)(4), with DoD-assigned "
        "parameters and SP 800-172A objectives.", controls)


# ---------------------------------------------------------------- CSF 2.0 / AI RMF

CSF_SEVERITY = {"GV": "Medium", "ID": "Medium", "PR": "High", "DE": "High", "RS": "High", "RC": "High"}
CSF_CRITICAL = {"PR.AA-01", "PR.AA-03", "PR.AA-05", "PR.DS-01", "PR.DS-02", "PR.DS-11", "PR.PS-02", "RS.MA-01", "RS.CO-02", "DE.CM-01", "ID.RA-01", "GV.SC-05"}
CSF_CLAUSE = {
    "GV": "Require a governed cybersecurity risk program with assigned roles, policy and supplier oversight",
    "ID": "Require maintained asset, risk and vulnerability records and tracked improvement actions",
    "PR": "Require documented safeguards for identity, data, platforms and staff",
    "DE": "Require continuous monitoring and timely analysis of adverse events",
    "RS": "Require incident handling, notification and mitigation within agreed deadlines",
    "RC": "Require tested recovery plans and recovery status communication to the client",
}


def build_csf(cache: Path) -> None:
    catalog = load_catalog(cache, "csf.json")
    controls = []
    for fn in catalog["groups"]:
        for cat in fn["controls"]:
            if withdrawn(cat):
                continue
            family = f"{fn['title'].title()} — {cat['title']} ({cat['id']})"
            outcome = next(p["prose"] for p in cat["parts"] if p["name"] == "statement")
            for sub in cat.get("controls", []):
                if withdrawn(sub):
                    continue
                text = next(p["prose"] for p in sub["parts"] if p["name"] == "statement")
                examples = [p["prose"] for p in sub["parts"] if p.get("class") == "example"]
                title = text if len(text) <= 120 else text[:text.rfind(" ", 0, 118)].rstrip(" ,-(") + "…"
                controls.append(make_control(
                    sub["id"], title, family, f"{text}.\nCategory outcome: {outcome}.",
                    [f"Implementation example: {e}" for e in examples] or [f"Evidence demonstrates the outcome: {text}"],
                    "Critical" if sub["id"] in CSF_CRITICAL else CSF_SEVERITY[fn["id"]],
                    f"{CSF_CLAUSE[fn['id']]}, consistent with NIST CSF 2.0 {sub['id']}.", [fn["title"].title()]))
    write_standard("NIST_CSF_2", "NIST Cybersecurity Framework", "2.0", "Cybersecurity Risk Management",
                   "NIST OSCAL content, including the NIST CSF 2.0 implementation examples.", controls)


RMF_FAMILY = "NIST AI RMF — "
RMF_CLAUSE = {
    "GOVERN": "Require documented AI governance, accountability and third-party AI risk policies",
    "MAP": "Require documented intended use, context, limitations and impact analysis for each AI system",
    "MEASURE": "Require testing and monitoring evidence for AI validity, safety, security, privacy and bias",
    "MANAGE": "Require prioritized AI risk treatment, incident communication and the ability to disengage AI systems",
}


def rmf_actions(sub: Dict[str, Any]) -> List[str]:
    """Playbook actions, with sub-bullets (ids ending -1.2) folded into the action that introduces them."""
    out: List[str] = []
    nested = False
    for part in sub["parts"]:
        for q in part.get("parts", []) if part.get("class") == "suggested_action" else []:
            prose = q["prose"].replace('\\"', '"')
            if re.search(r"-\d+\.\d+$", q["id"]) and out:
                out[-1] = f"{out[-1].rstrip('.')}{'; ' if nested else ' '}{prose.rstrip('.')}"
                nested = True
            else:
                out.append(prose)
                nested = False
    # NIST's file puts the MANAGE 4.2 actions under "about", after one explanatory paragraph.
    return out or [p["prose"] for p in sub["parts"] if p.get("class") == "about"][1:]


def build_ai_rmf(cache: Path) -> None:
    """Refresh only the NIST AI RMF controls; the hand-maintained ones in the file are kept."""
    catalog = load_catalog(cache, "airmf.json")
    groups = {g["id"]: g for g in catalog["groups"]}
    rmf = []
    for fn in ("GOVERN", "MAP", "MEASURE", "MANAGE"):
        for cat in groups[fn]["controls"]:
            family = f"{RMF_FAMILY}{fn.title()}"
            for sub in cat["controls"]:
                text = next(p["prose"] for p in sub["parts"] if p["name"] == "overview")
                actions = rmf_actions(sub)
                short = text if len(text) <= 230 else text[:text.rfind(" ", 0, 230)].rstrip(" ,-(") + "…"  # full text is in the requirement
                cat_text = next(p["prose"] for p in cat["parts"] if p["name"] == "statement")
                severity = "High" if fn in ("MEASURE", "MANAGE") or sub["title"] in ("GOVERN 1.1", "GOVERN 6.1", "GOVERN 6.2") else "Medium"
                rmf.append(make_control(
                    sub["title"].replace(" ", "-"), short.rstrip("."), family, f"{text}\nCategory outcome: {cat_text}",
                    actions, severity, f"{RMF_CLAUSE[fn]}, consistent with NIST AI RMF {sub['title']}.",
                    ["NIST AI RMF"], ["AI Application", "SaaS", "PaaS"]))
    path = STANDARDS_DIR / "ai_governance.json"
    kept = []
    if path.exists():
        kept = [c for c in json.loads(path.read_text(encoding="utf-8"))["controls"] if not c["control_family"].startswith(RMF_FAMILY)]
    write_standard(
        "AI_GOVERNANCE", "AI Governance (NIST AI RMF 1.0 / ISO/IEC 42001 / AI Contract Terms)", "2026.1",
        "AI & LLM Security",
        "NIST AI RMF 1.0 and Playbook actions from NIST OSCAL content. ISO/IEC 42001:2023 entries are original summaries, "
        "not the ISO text. AI-xx entries are platform baseline clauses.", kept + rmf)


# ---------------------------------------------------------------- legal texts

def load_objectives(std_id: str) -> Dict[str, Any]:
    """Assessment objectives written for this platform; the laws themselves do not define any."""
    path = Path(__file__).resolve().parent / "legal_objectives.json"
    return json.loads(path.read_text(encoding="utf-8"))[std_id]


ROMAN = r"(?:x{0,3}(?:ix|iv|v?i{0,3}))"


def ecfr_section(xml: str, num: str) -> Tuple[str, List[str]]:
    start = xml.index(f'<DIV8 N="{num}"')
    block = xml[start:xml.index("</DIV8>", start)]
    head = html.unescape(re.search(r"<HEAD>(.*?)</HEAD>", block, re.S).group(1))
    title = re.sub(r"^§\s*[\d.]+\s*", "", head).rstrip(".")
    dash = lambda p: p.replace("&#x2014;", "—").replace("&#x2013;", "–")  # noqa: E731
    return title, [" ".join(dash(p).split()) for p in re.findall(r"<P>(.*?)</P>", block, re.S)]


def plain(fragment: str) -> str:
    return clean(html.unescape(re.sub(r"<[^>]+>", "", fragment)))


HIPAA_LEVELS = [r"[a-z]", r"\d+", ROMAN, r"[A-Z]", r"\d+", ROMAN]


def split_paragraphs(paras: List[str]) -> List[Tuple[List[str], str]]:
    """Attach the full CFR paragraph path, e.g. ['a','1','ii','A'], to each paragraph."""
    path: List[Tuple[int, str]] = []
    out = []
    for raw in paras:
        rest = raw
        while True:
            m = re.match(r"\s*\(([A-Za-z]{1,5}|\d{1,2})\)\s*", rest)
            if not m:
                break
            label = m.group(1)
            path = next_path(path, label)
            rest = rest[m.end():]
            # "(a) <I>Standard: X</I> (1) <I>Y</I>" carries several labels in one paragraph.
            inner = re.match(r"(<I>[^<]*</I>\s*(?:[—-]\s*)?)(\([\w]{1,5}\)\s.*)$", rest, re.S)
            if inner and not re.match(r"\s*\(", rest):
                out.append(([p for _, p in path], inner.group(1)))
                rest = inner.group(2)
        out.append(([p for _, p in path], rest))
    return out


def next_path(path: List[Tuple[int, str]], label: str) -> List[Tuple[int, str]]:
    """Place a paragraph label in the CFR hierarchy (a)(1)(i)(A)(1)(i); levels may be skipped."""
    def follows(prev: str, cur: str, level: int) -> bool:
        if not re.fullmatch(HIPAA_LEVELS[level], cur):
            return False
        if level in (0, 3):
            return ord(cur) == ord(prev) + 1
        if level in (1, 4):
            return int(cur) == int(prev) + 1
        return cur in ROMANS and prev in ROMANS and ROMANS.index(cur) == ROMANS.index(prev) + 1

    first = ["a", "1", "i", "A", "1", "i"]
    deepest = path[-1][0] if path else -1
    if deepest < 5 and label == first[deepest + 1]:         # opens the next level
        return path + [(deepest + 1, label)]
    for i in range(len(path) - 1, -1, -1):                  # continues this or an outer level
        level, prev = path[i]
        if follows(prev, label, level):
            return path[:i] + [(level, label)]
    for level in range(deepest + 2, 6):                     # opens a deeper level, skipping one
        if label == first[level]:
            return path + [(level, label)]
    if deepest == 0 and label == "2":                       # the source omits the "(1)" label
        return path + [(1, label)]
    if path and re.fullmatch("[a-z]", label) and label > path[0][1]:  # follows a [Reserved] range
        return [(0, label)]
    raise ValueError(f"Cannot place paragraph ({label}) after {path}")


ROMANS = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv", "xvi"]

HIPAA_SECURITY = ["164.306", "164.308", "164.310", "164.312", "164.314", "164.316"]
HIPAA_BREACH = ["164.402", "164.404", "164.406", "164.408", "164.410", "164.412", "164.414"]
HIPAA_PRIVACY = ["164.502", "164.504", "164.506", "164.508", "164.509", "164.510", "164.512", "164.514", "164.520",
                 "164.522", "164.524", "164.526", "164.528", "164.530"]
HIPAA_ADDENDUM = {
    "164.308(b)": "Execute HIPAA Business Associate Agreement (BAA) before onboarding or ePHI transmission.",
    "164.312(b)": "Mandate ePHI access audit logging and 6-year HIPAA documentation retention.",
}


def build_hipaa(cache: Path) -> None:
    xml = (cache / "hipaa.xml").read_text(encoding="utf-8")
    objectives = load_objectives("HIPAA")
    used = set()
    missing: List[str] = []
    controls = []

    # Security Rule: one control per standard, one per implementation specification.
    for num in HIPAA_SECURITY:
        section, paras = ecfr_section(xml, num)
        items = split_paragraphs(paras)
        family = f"Security Rule — {section} (§ {num})"
        groups: List[Dict[str, Any]] = []
        spec_depth = 0
        for path, raw in items:
            if not path:
                continue
            text = plain(raw)
            named = re.match(r"\s*<I>(.*?)</I>", raw, re.S)
            name = plain(named.group(1)).rstrip(".—: ") if named else ""
            cite = num + "".join(f"({p})" for p in path)
            # 164.308(b)(1) is a standard, although the regulation does not label it as one.
            if name.startswith("Standard") or cite == "164.308(b)(1)":
                groups.append({"cite": cite, "title": name.split(":", 1)[-1].strip(), "lines": [text], "tag": "Required", "path": path})
            elif re.match(r"Implementation specifications?$|Implementation specifications? \(Required\)$", name) and not re.search(r"\w{4}", text[len(plain(named.group(0))):]):
                continue
            elif num in ("164.306",) and len(path) == 1:
                groups.append({"cite": cite, "title": name or section, "lines": [text], "tag": "Required", "path": path})
            elif re.search(r"\((Required|Addressable)\)", name) and num != "164.314":
                title = re.sub(r"^Implementation specifications?:\s*", "", name)
                tag = "Addressable" if "Addressable" in name else "Required"
                groups.append({"cite": cite, "title": re.sub(r"\s*\((?:Required|Addressable)\)", "", title), "lines": [text], "tag": tag, "path": path})
            elif groups:  # otherwise it is the section's introductory sentence
                label = "".join(f"({p})" for p in path[-1:])
                groups[-1]["lines"].append(f"{label} {text}")
        for g in groups:
            # Cite the standard by its paragraph: 164.308(a)(1)(i) is commonly 164.308(a)(1).
            cite = g["cite"]
            key = cite
            used.add(key)
            if key not in objectives:
                missing.append(f"{key} ({g['title']})")
                continue
            short = re.sub(r"^(164\.\d+\(\w\)).*", r"\1", cite)
            severity = "High" if g["tag"] == "Required" else "Medium"
            if key in HIPAA_CRITICAL:
                severity = "Critical"
            infra = num == "164.310"
            addendum = HIPAA_ADDENDUM.get(short) if g["path"][-1:] and (short, len(g["path"])) in (("164.308(b)", 2), ("164.312(b)", 1)) else None
            controls.append(make_control(
                cite, g["title"], family, "\n".join(g["lines"]), objectives[key], severity,
                addendum or f"Require the vendor, as business associate, to implement and evidence {g['title'][0].lower() + g['title'][1:]} under 45 CFR {cite}.",
                ["Security Rule", g["tag"]], ["SaaS", "PaaS", "IaaS"] if infra else None))

    # Breach Notification and Privacy Rules: one control per top-level paragraph.
    for rule, sections in (("Breach Notification Rule", HIPAA_BREACH), ("Privacy Rule", HIPAA_PRIVACY)):
        for num in sections:
            section, paras = ecfr_section(xml, num)
            family = f"{rule} — {section} (§ {num})"
            tops: Dict[str, Dict[str, Any]] = {}
            intro = []
            for path, raw in split_paragraphs(paras) if num != "164.402" else []:
                text = plain(raw)
                if not path:
                    intro.append(text)
                    continue
                if "[Reserved]" in text:
                    continue
                g = tops.setdefault(path[0], {"lines": [], "name": ""})
                named = re.match(r"\s*<I>(.*?)</I>", raw, re.S)
                if named and not g["name"].strip():
                    g["name"] = re.sub(r"^(Standards?|Implementation specifications?)\s*[:—]\s*", "", plain(named.group(1)).rstrip(".—: "))
                deeper = "".join(f"({p})" for p in path[1:])
                g["lines"].append(f"{deeper} {text}".strip())
            if num == "164.402":
                full = [plain(p) for p in paras]
                tops = {"": {"name": "Breach definition and risk assessment", "lines": full}}
            for top, g in tops.items():
                cite = f"{num}({top})" if top else num
                body = "\n".join(intro + g["lines"])
                title = g["name"] if g["name"] and g["name"] not in ("Standard", "Standards") else section
                if title != section:
                    title = f"{section} | {title[0].upper() + title[1:]}"
                severity = "Critical" if cite in HIPAA_CRITICAL else "High" if rule.startswith("Breach") or num in ("164.502", "164.504", "164.530") else "Medium"
                used.add(cite)
                if cite not in objectives:
                    missing.append(f"{cite} ({title})")
                    continue
                controls.append(make_control(
                    cite, title, family, body, objectives[cite], severity,
                    f"Reflect 45 CFR {cite} ({title.split(' | ')[-1].lower()}) in the Business Associate Agreement where the vendor performs or supports this obligation.",
                    [rule]))
    if missing:
        raise SystemExit("legal_objectives.json has no HIPAA entry for:\n  " + "\n  ".join(missing))
    unused = set(objectives) - used
    if unused:
        raise SystemExit(f"legal_objectives.json has HIPAA entries with no matching provision: {sorted(unused)}")
    write_standard(
        "HIPAA", "HIPAA Security, Privacy and Breach Notification Rules",
        f"45 CFR Part 164 (eCFR as of {json.loads((cache / 'titles.json').read_text())['titles'][44]['up_to_date_as_of']})",
        "Healthcare Privacy & Security",
        "Regulation text from eCFR; objectives are written for this platform. Re-import after 2027-01-19, when the Privacy Rule amendments at 91 FR 74848 take effect.",
        controls)


HIPAA_CRITICAL = {
    "164.308(a)(1)(i)", "164.308(a)(1)(ii)(A)", "164.308(a)(1)(ii)(B)", "164.308(a)(6)(ii)", "164.308(b)(1)", "164.308(b)(3)",
    "164.312(a)(1)", "164.312(a)(2)(iv)", "164.312(d)", "164.312(e)(1)", "164.312(e)(2)(ii)", "164.314(a)(1)",
    "164.404(a)", "164.404(b)", "164.410(a)", "164.410(b)", "164.502(a)", "164.502(e)", "164.504(e)",
}

GDPR_CHAPTERS = [
    (5, 11, "Chapter II — Principles"), (12, 23, "Chapter III — Rights of the Data Subject"),
    (24, 43, "Chapter IV — Controller and Processor"), (44, 49, "Chapter V — Transfers to Third Countries"),
]
GDPR_CRITICAL = {5, 6, 9, 28, 32, 33, 44, 46}
GDPR_HIGH = {7, 12, 13, 15, 16, 17, 21, 22, 24, 25, 26, 29, 30, 34, 35, 45, 48, 49}
GDPR_ADDENDUM = {
    28: "Execute Standard DPA with EU SCCs and California CPRA 'Service Provider / No Sale' addendum.",
    12: "Add 15-day Vendor DSR Assistance SLA to DPA to meet 30/45-day statutory deadlines.",
    32: "Prohibit use of live production PII in staging/dev environments and set explicit retention limits.",
    33: "Require processor breach notice without undue delay and within 24 to 48 hours, so the controller can meet its 72-hour deadline.",
    46: "Incorporate the EU Standard Contractual Clauses (Decision 2021/914), the correct module, and a transfer impact assessment.",
}


def build_gdpr(cache: Path) -> None:
    root = ET.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", (cache / "gdpr.xhtml").read_text(encoding="utf-8"), count=1))
    objectives = load_objectives("GDPR")
    x = "{http://www.w3.org/1999/xhtml}"
    articles = {e.get("id"): e for e in root.iter() if re.fullmatch(r"art_\d+", e.get("id") or "")}
    controls = []
    for lo, hi, family in GDPR_CHAPTERS:
        for n in range(lo, hi + 1):
            el = articles[f"art_{n}"]
            title = clean("".join(next(e for e in el.iter(f"{x}p") if "stitle" in (e.get("class") or "")).itertext()))
            lines: List[str] = []

            def visit(node: ET.Element) -> None:
                cls = node.get("class") or ""
                if "title" in cls:
                    return
                if node.tag == f"{x}p" or (node.tag in (f"{x}span", f"{x}div") and not len(node)):
                    text = " ".join("".join(node.itertext()).split())
                    if text:
                        lines.append(text)
                    return
                if node.text and node.text.strip():
                    lines.append(" ".join(node.text.split()))
                for child in node:
                    if child.tag in (f"{x}a", f"{x}span") and child.tag != f"{x}span":
                        lines.append(" ".join("".join(child.itertext()).split()))
                    else:
                        visit(child)
                    if child.tail and child.tail.strip():
                        lines.append(" ".join(child.tail.split()))

            visit(el)
            merged: List[str] = []
            for ln in lines:  # join a lone "1." or "(a)" label to the text that follows it
                if merged and re.fullmatch(r"\d+\.|\([a-z]{1,4}\)", merged[-1]):
                    merged[-1] += " " + ln
                else:
                    merged.append(ln)
            severity = "Critical" if n in GDPR_CRITICAL else "High" if n in GDPR_HIGH else "Medium"
            controls.append(make_control(
                f"Art. {n}", title, family, "\n".join(merged), objectives[str(n)], severity,
                GDPR_ADDENDUM.get(n) or f"Address GDPR Art. {n} ({title}) in the DPA, including vendor assistance where the client is the controller.",
                [family.split(" — ")[0]]))
    write_standard("GDPR", "EU General Data Protection Regulation", "Regulation (EU) 2016/679, consolidated 2016-05-04",
                   "Privacy & Data Protection",
                   "Consolidated text from the EU Publications Office (© European Union, reuse permitted). Objectives are written for this platform.",
                   controls)


CCPA_STATUTE = {
    "1798.100": ("Business Duties & Data Minimization", None),
    "1798.105": ("Consumer Rights", None), "1798.106": ("Consumer Rights", None), "1798.110": ("Consumer Rights", None),
    "1798.115": ("Consumer Rights", None), "1798.120": ("Consumer Rights", None), "1798.121": ("Consumer Rights", None),
    "1798.125": ("Consumer Rights", None), "1798.130": ("Notices & Request Handling", None),
    "1798.135": ("Notices & Request Handling", None), "1798.136": ("Notices & Request Handling", None),
    "1798.140": ("Service Provider, Contractor & Third-Party Obligations", ("e", "h", "j", "ag", "ai")),
    "1798.145": ("Service Provider, Contractor & Third-Party Obligations", ("i",)),
    "1798.150": ("Security & Breach", None), "1798.155": ("Enforcement & Accountability", None),
    "1798.190": ("Enforcement & Accountability", None), "1798.192": ("Enforcement & Accountability", None),
}
CCPA_REGS = {
    "Business Duties & Data Minimization": ["7002", "7003", "7004"],
    "Notices & Request Handling": ["7010", "7011", "7012", "7013", "7014", "7015", "7016", "7020", "7021", "7022", "7023",
                                   "7024", "7025", "7026", "7027", "7028", "7060", "7061", "7062", "7063"],
    "Service Provider, Contractor & Third-Party Obligations": ["7050", "7051", "7052", "7053"],
    "Consumers Under 16": ["7070", "7071", "7072"],
    "Non-Discrimination": ["7080", "7081"],
    "Training & Record-Keeping": ["7100", "7101", "7102"],
    "Security & Breach": ["7120", "7121", "7122", "7123", "7124"],
    "Risk Assessments": ["7150", "7151", "7152", "7153", "7154", "7155", "7156", "7157"],
    "Automated Decisionmaking Technology": ["7200", "7220", "7221", "7222"],
    "Enforcement & Accountability": ["7300", "7301", "7302", "7303", "7304"],
}
CCPA_CRITICAL = {"1798.100(d)", "1798.100(e)", "1798.150(a)", "1798.140(ag)", "§ 7051", "§ 7050"}


def pdf_sections(text: str, heading: str) -> Dict[str, Tuple[str, List[str]]]:
    """Split pdftotext output into {number: (title, lines)}, dropping page furniture and the contents page."""
    lines = [ln for ln in text.split("\n")
             if not re.fullmatch(r"\s*(Page \d+ of \d+.*|\d+|CPPA)\s*|\x0c?\s*Page \d+ of \d+.*", ln)]
    out: Dict[str, Tuple[str, List[str]]] = {}
    number, title, body, in_title = None, "", [], False
    for ln in lines + ["\x00"]:
        ln = ln.replace("\x0c", "")
        m = re.match(heading, ln)
        if (m and "....." not in ln) or ln == "\x00":
            if number:
                out[number] = (title.strip().rstrip("."), body)
            if ln == "\x00":
                break
            number, title, body = m.group(1), m.group(2).strip(), []
            in_title = bool(title) and not title.endswith(".")
        elif number:
            if in_title:
                if not ln.strip() or re.match(r"\s*\(a\)", ln):
                    in_title = False
                else:
                    title += " " + ln.strip()
                    in_title = not ln.strip().endswith(".") and len(ln.strip()) > 55
                    continue
            body.append(ln)
    return out


LABEL = r"\((?:[a-z]{1,2}|\d{1,2}|[A-Z]|[ivx]{1,4})\)"


def reflow(lines: List[str]) -> List[str]:
    """Join wrapped PDF lines back into one line per labelled provision."""
    out: List[str] = []
    for ln in lines:
        s = " ".join(ln.split())
        if not s or re.match(r"(ARTICLE|Article) \d+\.|Note: Authority cited|Note:|\* Pursuant to Civil Code|Please see updated amount", s):
            if re.match(r"Note:|Note: Authority", s):
                break
            continue
        if re.match(rf"{LABEL}(\s|$)", s) and (not out or not re.search(r"(subdivisions?|subsections?|paragraphs?|subparagraphs?|sections?|Sections?|or|and|to|of|\d|\)),?$", out[-1])):
            out.append(s)
        elif out:
            out[-1] += ("" if out[-1].endswith("-") and not out[-1].endswith(" -") else " ") + s
        else:
            out.append(s)
    return out


def subdivisions(lines: List[str]) -> Dict[str, List[str]]:
    """Group reflowed lines under their top-level (a), (b) ... (z), (aa) ... labels."""
    seq = [chr(97 + i) for i in range(26)] + ["a" + chr(97 + i) for i in range(26)]
    out: Dict[str, List[str]] = {}
    want = 0
    for ln in lines:
        m = re.match(r"\(([a-z]{1,2})\)", ln)
        if m and want < len(seq) and m.group(1) == seq[want]:
            out[m.group(1)] = [ln[m.end():].strip()]
            want += 1
        elif out:
            out[seq[want - 1]].append(ln)
        else:
            out.setdefault("", []).append(ln)
    return out


def build_ccpa(cache: Path) -> None:
    controls = []
    objectives = load_objectives("CCPA_CPRA")

    def add(cid: str, title: str, family: str, lines: List[str], tag: str) -> None:
        entry = objectives.pop(cid, None)
        if entry is None:
            raise SystemExit(f"legal_objectives.json has no CCPA_CPRA entry for {cid} ({title})")
        title = entry["title"] or title
        if cid in CCPA_CRITICAL:
            severity = "Critical"
        elif family in ("Enforcement & Accountability",) or title.startswith("Definition:"):
            severity = "Low"
        elif family in ("Consumer Rights", "Security & Breach", "Service Provider, Contractor & Third-Party Obligations",
                        "Business Duties & Data Minimization", "Risk Assessments"):
            severity = "High"
        else:
            severity = "Medium"
        models = ["AI Application", "SaaS", "PaaS"] if family.startswith("Automated") else None
        controls.append(make_control(
            cid, title, family, "\n".join(lines), entry["objectives"], severity,
            CCPA_ADDENDUM.get(cid) or f"Include CCPA/CPRA terms covering {cid} ({title.split(' | ')[-1].lower()}) and require vendor assistance where it applies.",
            [tag], models))

    statute = pdf_sections(pdf_text(cache / "ccpa.pdf"), r"(1798\.\d+(?:\.\d+)?)\.\s*(.*)$")
    for num, (family, only) in CCPA_STATUTE.items():
        title, body = statute[num]
        subs = subdivisions(reflow(body))
        if "a" not in subs or num == "1798.136":
            add(num, title or num, family, reflow(body), "Statute")
            continue
        for letter, lines in subs.items():
            if letter and (only is None or letter in only):
                add(f"{num}({letter})", title or num, family, lines, "Statute")

    regs = pdf_sections(pdf_text(cache / "regs.pdf"), r"\s*§ ?(7\d{3})\.\s*(.*)$")
    for family, numbers in CCPA_REGS.items():
        for num in numbers:
            title, body = regs[num]
            add(f"§ {num}", title, family, reflow(body), "Regulations")
    if objectives:
        raise SystemExit(f"legal_objectives.json has CCPA_CPRA entries with no matching provision: {sorted(objectives)}")
    write_standard("CCPA_CPRA", "California Consumer Privacy Act (as amended by CPRA) and CCPA Regulations",
                   "Civ. Code § 1798.100 et seq. effective 2027-01-01; 11 CCR § 7000 et seq. (current)",
                   "Privacy & Data Protection",
                   "Statute and regulation text published by the California Privacy Protection Agency. Objectives are written for this platform.",
                   controls)


CCPA_ADDENDUM = {
    "1798.100(d)": "Execute Standard DPA with EU SCCs and California CPRA 'Service Provider / No Sale' addendum.",
    "1798.105(c)": "Add 15-day Vendor DSR Assistance SLA to DPA to meet 30/45-day statutory deadlines.",
    "§ 7051": "Include every service provider/contractor term required by 11 CCR § 7051(a), with specific business purposes and annual assessment rights.",
}

BUILDERS: Dict[str, Callable[[Path], None]] = {
    "NIST_800_53": build_800_53, "NIST_800_171": build_800_171, "FEDRAMP": build_fedramp,
    "CMMC_L1": build_cmmc_l1, "CMMC_L2": build_cmmc_l2, "CMMC_L3": build_cmmc_l3,
    "NIST_CSF_2": build_csf, "HIPAA": build_hipaa, "GDPR": build_gdpr, "CCPA_CPRA": build_ccpa,
    "AI_GOVERNANCE": build_ai_rmf,
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="+", choices=sorted(BUILDERS), default=list(BUILDERS))
    ap.add_argument("--cache", type=Path, help="directory for downloads (default: a temporary one)")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        cache = args.cache or Path(tmp)
        cache.mkdir(parents=True, exist_ok=True)
        fetch_all(sorted({n for s in args.only for n in NEEDS[s]}), cache)
        for std in args.only:
            BUILDERS[std](cache)
            data = json.loads((STANDARDS_DIR / f"{std.lower()}.json").read_text(encoding="utf-8"))
            print(f"{std:14} {len(data['controls']):5} controls  {sum(len(c['objectives']) for c in data['controls']):6} objectives")


if __name__ == "__main__":
    sys.exit(main())
