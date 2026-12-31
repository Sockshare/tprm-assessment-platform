-- 001_workbench_baseline.sql
-- Idempotent baseline for the Analyst Workbench tables
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS tags TEXT[] DEFAULT '{}';
ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS prev_hash TEXT DEFAULT '';

CREATE TABLE IF NOT EXISTS analyst_notes (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    category TEXT DEFAULT 'General',
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    tags TEXT[] DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS vendor_lineage (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    event_date DATE DEFAULT CURRENT_DATE,
    event_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    contact_name TEXT DEFAULT '',
    contact_email TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evidence_vault_files (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    assessment_id INTEGER REFERENCES assessments(id) ON DELETE SET NULL,
    original_filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    sha256_hash TEXT NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    doc_category TEXT DEFAULT 'General Evidence',
    evidence_year INTEGER DEFAULT EXTRACT(YEAR FROM CURRENT_DATE),
    expiration_date DATE,
    uploaded_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS questionnaire_snapshots (
    id SERIAL PRIMARY KEY,
    template_id INTEGER NOT NULL REFERENCES questionnaire_templates(id) ON DELETE CASCADE,
    version_tag TEXT NOT NULL,
    snapshot_json JSONB NOT NULL,
    sha256_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
