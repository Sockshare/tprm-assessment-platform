import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx
from dotenv import load_dotenv

load_dotenv()

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
DEFAULT_MODEL = os.getenv("DEFAULT_MODEL", "qwen3:8b")
STANDARDS_DIR = Path(__file__).resolve().parent / "standards"

# Library order in the UI; files not listed here follow alphabetically.
STANDARDS_ORDER = [
    "TPRM_BASELINE", "SOC2", "ISO_27001", "NIST_CSF_2", "NIST_800_53", "NIST_800_171", "CMMC_L1", "CMMC_L2",
    "CMMC_L3", "FEDRAMP", "CSA_CCM", "CIS_V8", "PCI_DSS", "HIPAA", "PRIVACY", "GDPR", "CCPA_CPRA", "AI_GOVERNANCE",
]


def load_standards_catalog() -> Dict[str, Any]:
    """Return {standard_id: standard} for every file in backend/standards. The result is shared: do not modify it.

    The parsed catalog is cached and reloaded only when a file is added, removed or changed.
    """
    files = sorted(STANDARDS_DIR.glob("*.json"))
    return _read_standards(tuple((str(p), p.stat().st_mtime_ns) for p in files))


@lru_cache(maxsize=1)
def _read_standards(files: Tuple[Tuple[str, int], ...]) -> Dict[str, Any]:
    if not files:
        raise RuntimeError(f"No standards found in {STANDARDS_DIR}")
    catalog = {}
    for path, _ in files:
        std = json.loads(Path(path).read_text(encoding="utf-8"))
        catalog[std["standard_id"]] = std
    rank = {std_id: i for i, std_id in enumerate(STANDARDS_ORDER)}
    return dict(sorted(catalog.items(), key=lambda kv: (rank.get(kv[0], len(rank)), kv[0])))


def context_options(prompt_chars: int) -> Dict[str, int]:
    """Ask Ollama for a larger context only when a prompt (e.g. a full legal article) would overflow its default.

    Ollama silently drops the start of an oversized prompt, which would make the verdict unreliable.
    """
    needed = prompt_chars // 3 + 1500  # rough token estimate plus room for the answer
    if needed <= 4096:
        return {}
    return {"num_ctx": 8192 if needed <= 8192 else 16384}


def index_evidence_bundle(documents: List[Dict[str, Any]]) -> str:
    """Formats uploaded evidence documents with filename and line numbers for exact citations."""
    blocks = []
    for doc in documents:
        fname = doc.get("filename", "evidence.txt")
        doc_type = doc.get("doc_type", "Document")
        lines = (doc.get("content_text") or "").splitlines()
        numbered = "\n".join(f"L{idx + 1}: {line}" for idx, line in enumerate(lines))
        blocks.append(f"=== DOCUMENT: {fname} ({doc_type}) ===\n{numbered}")
    return "\n\n".join(blocks)


def _strip_think_tags(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()


def _extract_json_object(raw: str) -> Dict[str, Any]:
    cleaned = _strip_think_tags(raw)
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(cleaned[start : end + 1])
    raise ValueError("No valid JSON object found in model output")


async def evaluate_control_with_ollama(
    vendor: Dict[str, Any],
    standard_id: str,
    control: Dict[str, Any],
    indexed_evidence: str,
    model: str = DEFAULT_MODEL,
) -> Dict[str, Any]:
    """Evaluates a single compliance control against the evidence bundle + internal business intake."""
    system_prompt = (
        "You are an enterprise Third-Party Risk Management (TPRM) & Compliance Auditor. "
        "Evaluate the vendor's evidence against the specified control AND the internal business usage context. "
        "If the evidence violates the control or omits required proof, pinpoint the exact filename and line numbers. "
        "Return ONLY valid JSON with these exact keys:\n"
        '{\n'
        '  "verdict": "Met" | "Partial" | "Gap" | "N/A",\n'
        '  "location": "filename — Lines X-Y (or \'No supporting evidence found in uploaded corpus\')",\n'
        '  "evidence_quote": "verbatim quote from evidence or empty string",\n'
        '  "violation_explanation": "concise explanation of how evidence satisfies or violates the control (include any mismatch with internal business data flow)",\n'
        '  "follow_up_question": "specific question to send the vendor if Partial or Gap, else empty string"\n'
        '}'
    )

    user_prompt = (
        f"## Internal Business Intake Context\n"
        f"- Vendor: {vendor.get('name')} ({vendor.get('delivery_model')})\n"
        f"- Business Purpose: {vendor.get('business_purpose')}\n"
        f"- Data Types Sent: {', '.join(vendor.get('data_types') or [])}\n"
        f"- Data Flow Method: {vendor.get('data_flow_method')}\n"
        f"- System Integration: {vendor.get('system_integration')}\n"
        f"- Communication Style: {vendor.get('communication_style')}\n\n"
        f"## Control Under Assessment\n"
        f"- Framework: {standard_id}\n"
        f"- Control ID: {control['control_id']} — {control['title']}\n"
        f"- Requirement: {control['requirement']}\n\n"
        f"## Indexed Vendor Evidence Bundle\n"
        f"{indexed_evidence[:14000]}\n"
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False, "think": False,
        "options": {"temperature": 0, **context_options(len(system_prompt) + len(user_prompt))},
    }

    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            resp = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
            resp.raise_for_status()
            content = resp.json().get("message", {}).get("content", "")
            parsed = _extract_json_object(content)
            verdict = parsed.get("verdict", "Gap")
            if verdict not in {"Met", "Partial", "Gap", "N/A"}:
                verdict = "Gap"
            return {
                "verdict": verdict,
                "location": str(parsed.get("location", "No supporting evidence found in uploaded corpus"))[:250],
                "evidence_quote": str(parsed.get("evidence_quote", "")),
                "violation_explanation": str(parsed.get("violation_explanation", "")),
                "follow_up_question": str(parsed.get("follow_up_question", "")),
            }
    except Exception as exc:
        return {
            "verdict": "Gap",
            "location": "Evaluation Error / Manual Review Required",
            "evidence_quote": "",
            "violation_explanation": f"Local Ollama evaluation failed ({exc}). Please review manually or re-run.",
            "follow_up_question": f"Please provide evidence demonstrating compliance with {control['control_id']}: {control['title']}.",
        }


def calculate_assessment_metrics(findings: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Calculates overall compliance score and residual risk rating from final_verdict values."""
    applicable = [f for f in findings if f.get("final_verdict") != "N/A"]
    if not applicable:
        return {"overall_score": 100.0, "residual_risk": "Low"}

    points = 0.0
    open_critical = 0
    open_high = 0
    open_medium = 0

    for f in applicable:
        v = f.get("final_verdict")
        sev = f.get("severity", "Medium")
        accepted = bool(f.get("exception_approved"))

        if v == "Met":
            points += 1.0
        elif v == "Partial":
            points += 0.5
            if not accepted:
                if sev == "Critical":
                    open_critical += 1
                elif sev == "High":
                    open_high += 1
                elif sev == "Medium":
                    open_medium += 1
        elif v == "Gap" and not accepted:
            if sev == "Critical":
                open_critical += 1
            elif sev == "High":
                open_high += 1
            elif sev == "Medium":
                open_medium += 1

    score = round((points / len(applicable)) * 100.0, 2)

    if open_critical > 0:
        residual = "Critical"
    elif open_high >= 2 or score < 60:
        residual = "High"
    elif open_high == 1 or open_medium >= 2 or score < 85:
        residual = "Medium"
    else:
        residual = "Low"

    return {"overall_score": score, "residual_risk": residual}


async def chat_ai_insights(
    prompt: str,
    living_context_md: str,
    model: str = DEFAULT_MODEL,
) -> str:
    """Answers analyst questions grounded strictly in the auto-updating Living Context Document."""
    system_prompt = (
        "You are an expert TPRM & InfoSec GRC Copilot. "
        "Answer the analyst's question using ONLY the grounded Living Context Document provided below. "
        "Be concise, cite specific vendor names, control IDs, dates, and contacts where relevant. "
        "If a detail is not in the context, state that clearly.\n\n"
        f"{living_context_md}"
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "stream": False, "think": False,
        "options": {"temperature": 0.2},
    }

    async with httpx.AsyncClient(timeout=300.0) as client:
        resp = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
        resp.raise_for_status()
        content = resp.json().get("message", {}).get("content", "")
        return _strip_think_tags(content)
