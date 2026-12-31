#!/usr/bin/env python3
"""Validate backend/standards/*.json: schema, official control counts, database limits, no placeholders.

Exits non-zero and lists every problem found.
"""
import json
import re
import sys
from collections import Counter

from catalog_common import (ALL_MODELS, CONTROL_FIELDS, MAX_CLAUSE_TITLE, MAX_CONTROL_ID, MAX_TITLE,
                            SLA_BY_SEVERITY, STANDARDS_DIR)

# Published totals. {tag or family prefix: count} is checked in addition to the overall count.
EXPECTED = {
    "NIST_800_53": (1014, {"Low": 149, "Moderate": 287, "High": 370, "Privacy": 96}),
    "NIST_800_171": (207, {"Rev 2": 110, "Rev 3": 97}),
    "CMMC_L1": (15, {"L1": 15}),
    "CMMC_L2": (110, {"L2": 110}),
    "CMMC_L3": (134, {"L2": 110, "L3": 134}),
    "FEDRAMP": (410, {"Low": 156, "Moderate": 323, "High": 410, "LI-SaaS": 156}),
    "NIST_CSF_2": (106, {"Govern": 31, "Identify": 21, "Protect": 22, "Detect": 11, "Respond": 13, "Recover": 8}),
    "SOC2": (61, {"Security (Common Criteria)": 33, "Availability": 3, "Confidentiality": 2,
                  "Processing Integrity": 5, "Privacy": 18}),
    "ISO_27001": (123, {"ISMS Clauses": 30, "Annex A": 93}),
    "CSA_CCM": (197, {}),
    "CIS_V8": (153, {"IG1": 56, "IG2": 130, "IG3": 153}),
    "PCI_DSS": (280, {}),
    "HIPAA": (163, {}),
    "GDPR": (45, {}),
    "CCPA_CPRA": (112, {}),
    "AI_GOVERNANCE": (151, {"NIST AI RMF": 72, "ISO/IEC 42001": 65, "AI Contract Baseline": 14}),
    "TPRM_BASELINE": (59, {}),
    "PRIVACY": (3, {}),   # original platform baseline, still a default selection for assessments
}
OBJECTIVES = {"CMMC_L1": 59, "CMMC_L2": 320}   # SP 800-171A totals
FAMILIES = {"NIST_800_53": 20, "CSA_CCM": 17, "CIS_V8": 18, "NIST_CSF_2": 22, "PCI_DSS": 15}
CURATED = {"SOC2", "ISO_27001", "CSA_CCM", "CIS_V8", "PCI_DSS", "TPRM_BASELINE"}  # official texts may say "etc."
PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME|lorem ipsum|placeholder text)|\{\{|\}\}|organization-defined value\b|\ufffd", re.I)


def check() -> list:
    errors, total = [], 0
    files = {p.stem.upper(): p for p in STANDARDS_DIR.glob("*.json")}
    for std in sorted(set(EXPECTED) ^ set(files)):
        errors.append(f"{std}: {'file missing' if std in EXPECTED else 'unexpected file'}")
    for std in EXPECTED:
        if std not in files:
            continue
        doc = json.loads(files[std].read_text(encoding="utf-8"))
        controls = doc["controls"]
        total += len(controls)
        err = lambda msg: errors.append(f"{std}: {msg}")  # noqa: E731
        if doc.get("standard_id") != std:
            err("standard_id does not match the file name")
        for key in ("name", "version", "category", "source"):
            if len(doc.get(key) or "") < 2:
                err(f"missing {key}")
        for cid, n in Counter(c["control_id"] for c in controls).items():
            if n > 1:
                err(f"duplicate control_id {cid}")
        for c in controls:
            cid = c.get("control_id")
            if tuple(c) != CONTROL_FIELDS:
                err(f"{cid}: fields are {list(c)}")
                continue
            strings = [c[k] for k in ("control_id", "title", "control_family", "requirement", "suggested_addendum")]
            if not all(isinstance(s, str) and s.strip() for s in strings):
                err(f"{cid}: empty text field")
            if not c["objectives"] or any(not isinstance(o, str) or len(o.split(": ", 1)[-1].strip()) < 5 for o in c["objectives"]):
                err(f"{cid}: missing or empty objective")
            if len(c["requirement"]) < 20:
                err(f"{cid}: requirement is too short: {c['requirement']!r}")
            if SLA_BY_SEVERITY.get(c["default_severity"]) is None or not isinstance(c["sla_days"], int) or c["sla_days"] <= 0:
                err(f"{cid}: bad severity or SLA")
            if not c["delivery_models"] or set(c["delivery_models"]) - set(ALL_MODELS):
                err(f"{cid}: bad delivery_models")
            if len(cid) > MAX_CONTROL_ID or len(c["title"]) > MAX_TITLE or len(f"{cid} — {c['title']}") > MAX_CLAUSE_TITLE:
                err(f"{cid}: id or title exceeds the database column")
            if std in CURATED and any(re.search(r"\betc\b", s) for s in strings + c["objectives"]):
                err(f"{cid}: open-ended 'etc.'")
            for s in strings + c["objectives"]:
                if PLACEHOLDER.search(s):
                    err(f"{cid}: placeholder or unresolved parameter in {s[:80]!r}")
        count, tags = EXPECTED[std]
        if len(controls) != count:
            err(f"{len(controls)} controls, expected {count}")
        have = Counter(t for c in controls for t in c["baseline_tags"])
        for tag, n in tags.items():
            if have[tag] != n:
                err(f"{have[tag]} controls tagged {tag}, expected {n}")
        families = len({c["control_family"] for c in controls})
        if families != FAMILIES.get(std, families):
            err(f"{families} families, expected {FAMILIES[std]}")
        objectives = sum(len(c["objectives"]) for c in controls)
        if objectives != OBJECTIVES.get(std, objectives):
            err(f"{objectives} objectives, expected {OBJECTIVES[std]}")
        print(f"{std:14} {len(controls):5} controls {families:4} families {objectives:6} objectives {files[std].stat().st_size / 1024:8.0f} KB")
    print(f"{'TOTAL':14} {total:5} controls in {len(files)} files")
    return errors


if __name__ == "__main__":
    problems = check()
    print("\n".join(f"ERROR {p}" for p in problems) or "All standards valid.")
    sys.exit(bool(problems))
