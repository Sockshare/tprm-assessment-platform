-- 007_unified_risk_compliance.sql
-- Unified risk aggregation, universal compliance mappings, shared evidence, and a hash-chained activity ledger.
-- Idempotent: safe to run more than once.

-- ---------- 1. Risk register: traceability, scoring, sync state ----------
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS source_record_type TEXT NOT NULL DEFAULT '';
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS source_record_id INTEGER;
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS source_code TEXT NOT NULL DEFAULT '';
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS source_key TEXT NOT NULL DEFAULT '';
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS source_active BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS risk_drivers JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS compliance_refs JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS description TEXT NOT NULL DEFAULT '';
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS inherent_risk TEXT;
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS residual_risk TEXT;
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS control_effectiveness TEXT NOT NULL DEFAULT 'None';
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS decision_source TEXT NOT NULL DEFAULT 'analyst';
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS last_synced_at TIMESTAMPTZ;
ALTER TABLE risk_register_items ADD COLUMN IF NOT EXISTS closed_at TIMESTAMPTZ;

UPDATE risk_register_items SET inherent_risk = severity WHERE inherent_risk IS NULL;
UPDATE risk_register_items SET residual_risk = severity WHERE residual_risk IS NULL;
ALTER TABLE risk_register_items ALTER COLUMN inherent_risk SET DEFAULT 'Medium';
ALTER TABLE risk_register_items ALTER COLUMN residual_risk SET DEFAULT 'Medium';

-- One register row per source record. The record type matters: incidents and AI models share the
-- inc_ai module but live in separate tables whose ids overlap.
CREATE UNIQUE INDEX IF NOT EXISTS uq_risk_source_record
    ON risk_register_items (source_module, source_record_type, source_record_id)
    WHERE source_record_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_risk_residual ON risk_register_items (status, residual_risk);

-- ---------- 2. Universal compliance mappings ----------
CREATE TABLE IF NOT EXISTS compliance_mappings (
    id SERIAL PRIMARY KEY,
    module_key TEXT NOT NULL,
    record_type TEXT NOT NULL,
    record_id INTEGER NOT NULL,
    standard_id TEXT NOT NULL,
    control_ref TEXT NOT NULL DEFAULT '',
    origin TEXT NOT NULL DEFAULT 'analyst',
    created_by TEXT NOT NULL DEFAULT 'Analyst',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (record_type, record_id, standard_id, control_ref)
);
CREATE INDEX IF NOT EXISTS idx_compliance_standard ON compliance_mappings (standard_id, control_ref);

-- ---------- 3. Shared evidence (files live in evidence_vault/) ----------
CREATE TABLE IF NOT EXISTS module_evidence (
    id SERIAL PRIMARY KEY,
    module_key TEXT NOT NULL,
    record_type TEXT NOT NULL,
    record_id INTEGER NOT NULL,
    original_filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    sha256_hash TEXT NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    category TEXT NOT NULL DEFAULT 'General Evidence',
    description TEXT NOT NULL DEFAULT '',
    expiration_date DATE,
    origin TEXT NOT NULL DEFAULT 'upload',
    uploaded_by TEXT NOT NULL DEFAULT 'Analyst',
    uploaded_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (record_type, record_id, sha256_hash)
);
CREATE INDEX IF NOT EXISTS idx_module_evidence_expiry ON module_evidence (expiration_date);

-- ---------- 4. Hash-chained platform activity ledger (append-only) ----------
CREATE TABLE IF NOT EXISTS platform_activity_log (
    id BIGSERIAL PRIMARY KEY,
    module_key TEXT NOT NULL,
    record_type TEXT NOT NULL,
    record_id INTEGER NOT NULL,
    record_code TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT 'Analyst',
    action TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    before_state JSONB,
    after_state JSONB,
    created_at TIMESTAMPTZ NOT NULL,
    prev_hash TEXT NOT NULL,
    sha256_hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activity_record ON platform_activity_log (record_type, record_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_activity_module ON platform_activity_log (module_key);

CREATE OR REPLACE FUNCTION platform_activity_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'platform_activity_log is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_activity_append_only ON platform_activity_log;
CREATE TRIGGER trg_activity_append_only
    BEFORE UPDATE OR DELETE OR TRUNCATE ON platform_activity_log
    FOR EACH STATEMENT EXECUTE FUNCTION platform_activity_append_only();

-- ---------- 5. Mitigation fields used for residual scoring ----------
DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'intake_triage_records', 'assets_cmdb', 'universal_requests', 'global_notes',
        'contract_reviews', 'contract_redlines',
        'app_security_reviews', 'privacy_assessments', 'change_requests', 'firewall_requests', 'iam_access_requests',
        'policy_documents', 'control_crosswalk', 'audit_engagements', 'audit_evidence_requests',
        'bcdr_plans', 'security_incidents', 'ai_model_registry']
    LOOP
        EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS compensating_controls TEXT NOT NULL DEFAULT ''''', t);
        EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS control_effectiveness TEXT NOT NULL DEFAULT ''None''', t);
        EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW()', t);
    END LOOP;
END $$;

-- ---------- 6. Module-specific fields the risk rules need ----------
ALTER TABLE intake_triage_records ADD COLUMN IF NOT EXISTS linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL;
ALTER TABLE contract_reviews ADD COLUMN IF NOT EXISTS linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL;
ALTER TABLE audit_engagements ADD COLUMN IF NOT EXISTS linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL;
ALTER TABLE ai_model_registry ADD COLUMN IF NOT EXISTS linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL;

ALTER TABLE assets_cmdb ADD COLUMN IF NOT EXISTS next_review_date DATE;
ALTER TABLE global_notes ADD COLUMN IF NOT EXISTS risk_rating TEXT NOT NULL DEFAULT 'Low';

ALTER TABLE privacy_assessments ADD COLUMN IF NOT EXISTS transfer_mechanism TEXT NOT NULL DEFAULT '';
ALTER TABLE privacy_assessments ADD COLUMN IF NOT EXISTS transfer_approved BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE bcdr_plans ADD COLUMN IF NOT EXISTS rto_actual_hours NUMERIC(8,2);
ALTER TABLE bcdr_plans ADD COLUMN IF NOT EXISTS rpo_actual_hours NUMERIC(8,2);

ALTER TABLE ai_model_registry ADD COLUMN IF NOT EXISTS in_use BOOLEAN NOT NULL DEFAULT TRUE;

ALTER TABLE control_crosswalk ADD COLUMN IF NOT EXISTS pci_dss_ref TEXT DEFAULT '';
ALTER TABLE control_crosswalk ADD COLUMN IF NOT EXISTS gdpr_ref TEXT DEFAULT '';
ALTER TABLE control_crosswalk ADD COLUMN IF NOT EXISTS ccpa_ref TEXT DEFAULT '';
