"""Shared schema, metadata defaults and I/O for the standards catalog scripts."""
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

STANDARDS_DIR = Path(__file__).resolve().parent.parent / "standards"

ALL_MODELS = ["SaaS", "PaaS", "IaaS", "AI Application"]
SLA_BY_SEVERITY = {"Critical": 30, "High": 60, "Medium": 90, "Low": 180}

# Limits imposed by database/schema.sql (findings / contract_addendums).
MAX_CONTROL_ID = 64
MAX_TITLE = 255
MAX_CLAUSE_TITLE = 255  # stored as "<control_id> — <title>"

CONTROL_FIELDS = (
    "control_id", "title", "control_family", "requirement", "objectives", "baseline_tags",
    "default_severity", "sla_days", "delivery_models", "suggested_addendum",
)


def clean(text: str) -> str:
    """Collapse runs of spaces while keeping intentional line breaks."""
    text = text.replace("\u00a0", " ").replace("\r", "")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    text = "\n".join(ln for ln in lines if ln)
    return re.sub(r" +([,;.])(?=\s|$)", r"\1", text)


def make_control(
    control_id: str,
    title: str,
    family: str,
    requirement: str,
    objectives: Iterable[str],
    severity: str,
    addendum: str,
    tags: Optional[List[str]] = None,
    models: Optional[List[str]] = None,
    sla_days: Optional[int] = None,
) -> Dict[str, Any]:
    return {
        "control_id": control_id,
        "title": clean(title),
        "control_family": family,
        "requirement": clean(requirement),
        "objectives": [clean(o) for o in objectives],
        "baseline_tags": list(tags or []),
        "default_severity": severity,
        "sla_days": sla_days or SLA_BY_SEVERITY[severity],
        "delivery_models": list(models or ALL_MODELS),
        "suggested_addendum": clean(addendum),
    }


def write_standard(std_id: str, name: str, version: str, category: str, source: str,
                   controls: List[Dict[str, Any]], out_dir: Path = STANDARDS_DIR) -> Path:
    """Write one standard atomically, so an interrupted run never leaves a truncated file."""
    doc = {
        "standard_id": std_id, "name": name, "version": version, "category": category,
        "source": source, "controls": controls,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{std_id.lower()}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path
