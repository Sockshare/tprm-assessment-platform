import csv
import hashlib
import io
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from db import get_conn

BASE_DIR = Path(__file__).resolve().parent.parent
VAULT_DIR = BASE_DIR / "evidence_vault"
VAULT_DIR.mkdir(parents=True, exist_ok=True)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def next_ticket_code(prefix: str, year: Optional[int] = None) -> str:
    """Atomically generate a standardized ticket code such as FW-2026-0001."""
    clean_prefix = re.sub(r"[^A-Z0-9]", "", prefix.upper())[:8] or "REQ"
    yr = year or date.today().year

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ticket_sequences (prefix, year, last_seq)
            VALUES (%s, %s, 1)
            ON CONFLICT (prefix, year)
            DO UPDATE SET last_seq = ticket_sequences.last_seq + 1
            RETURNING last_seq
            """,
            (clean_prefix, yr),
        )
        seq = cur.fetchone()["last_seq"]
        conn.commit()

    return f"{clean_prefix}-{yr}-{seq:04d}"


def extract_text_from_bytes(filename: str, raw: bytes) -> str:
    """Extract readable text locally from common document formats."""
    ext = Path(filename or "").suffix.lower()

    if ext in {".txt", ".md", ".csv", ".json", ".log", ".yaml", ".yml", ".xml"}:
        return raw.decode("utf-8", errors="replace").strip()

    if ext == ".pdf":
        for mod_name in ("pypdf", "PyPDF2"):
            try:
                mod = __import__(mod_name)
                reader = mod.PdfReader(io.BytesIO(raw))
                pages = [p.extract_text() or "" for p in reader.pages]
                text = "\n".join(pages).strip()
                if text:
                    return text
            except Exception:
                continue
        return ""

    if ext == ".docx":
        try:
            import docx

            doc = docx.Document(io.BytesIO(raw))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()
        except Exception:
            return ""

    return ""


def ingest_binary_document(
    module_key: str,
    filename: str,
    raw: bytes,
    year: Optional[int] = None,
) -> dict[str, Any]:
    """Store raw binary artifact in evidence_vault/ with SHA-256 hash and extract text."""
    yr = year or date.today().year
    safe_mod = re.sub(r"[^a-z0-9_-]", "", module_key.lower()) or "general"
    safe_name = "".join(
        c if c.isalnum() or c in (".", "-", "_") else "_"
        for c in (filename or "artifact.bin")
    )
    digest = sha256_bytes(raw)

    target_dir = VAULT_DIR / safe_mod / str(yr)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{digest[:12]}_{safe_name}"
    target_path.write_bytes(raw)

    return {
        "original_filename": filename or "artifact.bin",
        "stored_path": str(target_path.relative_to(BASE_DIR)),
        "sha256_hash": digest,
        "file_size_bytes": len(raw),
        "evidence_year": yr,
        "extracted_text": extract_text_from_bytes(filename, raw),
    }


def build_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    """Build UTF-8 CSV bytes for downloads across any module."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    return buf.getvalue().encode("utf-8")


def build_markdown_report(
    title: str,
    metadata: dict[str, Any],
    sections: list[tuple[str, str]],
) -> str:
    """Generate a clean, standardized Markdown briefing for leadership or auditors."""
    lines = [
        f"# {title}",
        f"- **Generated:** {datetime.now().isoformat(timespec='seconds')}",
    ]
    for k, v in metadata.items():
        lines.append(f"- **{k}:** {v}")
    lines.append("")
    for heading, body in sections:
        lines.append(f"## {heading}")
        lines.append(body.strip() if body else "_None_")
        lines.append("")
    return "\n".join(lines).strip() + "\n"
