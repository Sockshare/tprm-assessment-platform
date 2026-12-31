import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import get_conn

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def run_migrations():
    MIGRATIONS_DIR.mkdir(parents=True, exist_ok=True)
    sql_files = sorted(MIGRATIONS_DIR.glob("*.sql"))

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                filename TEXT PRIMARY KEY,
                sha256_hash TEXT NOT NULL,
                applied_at TIMESTAMPTZ DEFAULT NOW()
            );
        """)
        conn.commit()

        cur.execute("SELECT filename FROM schema_migrations")
        applied = {row["filename"] for row in cur.fetchall()}

        for sql_file in sql_files:
            if sql_file.name in applied:
                print(f"SKIP  {sql_file.name} (already applied)")
                continue
            sql_text = sql_file.read_text(encoding="utf-8")
            checksum = hashlib.sha256(sql_text.encode("utf-8")).hexdigest()
            cur.execute(sql_text)
            cur.execute(
                "INSERT INTO schema_migrations (filename, sha256_hash) VALUES (%s, %s)",
                (sql_file.name, checksum),
            )
            conn.commit()
            print(f"APPLY {sql_file.name} ({checksum[:12]})")

    print("Migrations up to date.")


if __name__ == "__main__":
    run_migrations()
