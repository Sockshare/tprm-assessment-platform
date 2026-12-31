import hashlib
import io
from fastapi import APIRouter, File, HTTPException, UploadFile
from pypdf import PdfReader
from docx import Document
import openpyxl

router = APIRouter(prefix="/api/evidence", tags=["evidence"])


def _guess_doc_type(filename: str) -> str:
    fn = filename.lower()
    if "soc" in fn:
        return "SOC 2 Type II"
    if "pci" in fn or "aoc" in fn:
        return "PCI AoC"
    if "sig" in fn or "caiq" in fn or fn.endswith(".xlsx") or fn.endswith(".csv"):
        return "SIG / CAIQ"
    if "dpa" in fn or "privacy" in fn:
        return "DPA"
    if "pen" in fn or "pentest" in fn:
        return "Pen Test"
    return "Security Policy"


@router.post("/parse")
async def parse_evidence_file(file: UploadFile = File(...)):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    filename = file.filename or "evidence.txt"
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else "txt"
    sha256_hash = hashlib.sha256(raw).hexdigest()

    try:
        if ext == "pdf":
            reader = PdfReader(io.BytesIO(raw))
            pages = []
            for idx, page in enumerate(reader.pages, start=1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    pages.append(f"--- Page {idx} ---\n{txt}")
            content_text = "\n\n".join(pages)

        elif ext == "docx":
            doc = Document(io.BytesIO(raw))
            parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
            content_text = "\n".join(parts)

        elif ext == "xlsx":
            wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
            sheets = []
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows = []
                for row in ws.iter_rows(values_only=True):
                    vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                    if vals:
                        rows.append(" | ".join(vals))
                if rows:
                    sheets.append(f"=== Sheet: {sheet_name} ===\n" + "\n".join(rows))
            content_text = "\n\n".join(sheets)

        elif ext in ("txt", "md", "csv", "json"):
            content_text = raw.decode("utf-8", errors="replace")

        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '.{ext}'. Supported: PDF, DOCX, XLSX, CSV, TXT, MD.",
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Failed to parse {filename}: {exc}")

    return {
        "filename": filename,
        "doc_type": _guess_doc_type(filename),
        "sha256_hash": sha256_hash,
        "char_count": len(content_text),
        "content_text": content_text,
    }
