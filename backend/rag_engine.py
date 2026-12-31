import os
import re
import requests
from db import get_conn

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text")


def chunk_markdown(text: str, max_chars: int = 1200, overlap: int = 180) -> list[str]:
    """Split text on Markdown headings/paragraphs while preserving context overlap."""
    text = (text or "").strip()
    if not text:
        return []

    sections = re.split(r"\n(?=#{1,3}\s)", text)
    chunks: list[str] = []
    current = ""

    for sec in sections:
        sec = sec.strip()
        if not sec:
            continue
        if len(current) + len(sec) + 2 <= max_chars:
            current = f"{current}\n\n{sec}".strip()
        else:
            if current:
                chunks.append(current)
            if len(sec) <= max_chars:
                current = sec
            else:
                # Hard-split oversized sections with overlap
                start = 0
                while start < len(sec):
                    end = min(len(sec), start + max_chars)
                    chunks.append(sec[start:end].strip())
                    if end == len(sec):
                        break
                    start = max(0, end - overlap)
                current = ""

    if current:
        chunks.append(current)
    return chunks


def embed_text(text: str) -> list[float]:
    """Generate a 768-dim embedding locally via Ollama."""
    resp = requests.post(
        f"{OLLAMA_URL}/api/embeddings",
        json={"model": EMBED_MODEL, "prompt": text},
        timeout=60,
    )
    resp.raise_for_status()
    vec = resp.json().get("embedding")
    if not vec:
        raise RuntimeError("Ollama returned an empty embedding")
    return vec


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


def index_document(vendor_id: int | None, evidence_id: int | None, filename: str, text: str) -> int:
    """Chunk, embed, and store a document's text in document_chunks."""
    chunks = chunk_markdown(text)
    if not chunks:
        return 0

    with get_conn() as conn, conn.cursor() as cur:
        if evidence_id is not None:
            cur.execute("DELETE FROM document_chunks WHERE evidence_id = %s", (evidence_id,))
        for idx, chunk in enumerate(chunks):
            vec = _vec_literal(embed_text(chunk))
            cur.execute(
                """
                INSERT INTO document_chunks (vendor_id, evidence_id, filename, chunk_index, chunk_text, embedding)
                VALUES (%s, %s, %s, %s, %s, %s::vector)
                """,
                (vendor_id, evidence_id, filename, idx, chunk, vec),
            )
        conn.commit()
    return len(chunks)


def hybrid_search(query: str, vendor_id: int | None = None, top_k: int = 6) -> list[dict]:
    """Combine pgvector cosine similarity + PostgreSQL full-text search via RRF."""
    query = (query or "").strip()
    if not query:
        return []

    try:
        q_vec = _vec_literal(embed_text(query))
    except Exception:
        return []

    where_clause = "WHERE vendor_id = %s" if vendor_id is not None else ""
    params_vec = (q_vec, vendor_id, top_k * 2) if vendor_id is not None else (q_vec, top_k * 2)
    params_fts = (query, vendor_id, query, top_k * 2) if vendor_id is not None else (query, query, top_k * 2)

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT id, vendor_id, evidence_id, filename, chunk_index, chunk_text
            FROM document_chunks
            {where_clause}
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (vendor_id, q_vec, top_k * 2) if vendor_id is not None else (q_vec, top_k * 2),
        )
        vec_rows = cur.fetchall()

        cur.execute(
            f"""
            SELECT id, vendor_id, evidence_id, filename, chunk_index, chunk_text
            FROM document_chunks
            {where_clause}
            {"AND" if where_clause else "WHERE"} to_tsvector('english', chunk_text) @@ plainto_tsquery('english', %s)
            ORDER BY ts_rank(to_tsvector('english', chunk_text), plainto_tsquery('english', %s)) DESC
            LIMIT %s
            """,
            (vendor_id, query, query, top_k * 2) if vendor_id is not None else (query, query, top_k * 2),
        )
        fts_rows = cur.fetchall()

    # Reciprocal Rank Fusion (k=60)
    scores: dict[int, float] = {}
    by_id: dict[int, dict] = {}

    for rank, row in enumerate(vec_rows, start=1):
        rid = row["id"]
        by_id[rid] = dict(row)
        scores[rid] = scores.get(rid, 0.0) + 1.0 / (60 + rank)

    for rank, row in enumerate(fts_rows, start=1):
        rid = row["id"]
        by_id[rid] = dict(row)
        scores[rid] = scores.get(rid, 0.0) + 1.0 / (60 + rank)

    ranked_ids = sorted(scores.keys(), key=lambda i: scores[i], reverse=True)[:top_k]
    return [by_id[i] for i in ranked_ids]


def reindex_all_evidence() -> dict:
    """Backfill all existing evidence_documents into document_chunks."""
    indexed_files = 0
    total_chunks = 0

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT e.id, a.vendor_id, e.filename, e.content_text
            FROM evidence_documents e
            LEFT JOIN assessments a ON a.id = e.assessment_id
            WHERE e.content_text IS NOT NULL AND LENGTH(TRIM(e.content_text)) > 0
        """)
        rows = cur.fetchall()

    for r in rows:
        total_chunks += index_document(r["vendor_id"], r["id"], r["filename"], r["content_text"])
        indexed_files += 1

    return {"indexed_files": indexed_files, "total_chunks": total_chunks}
