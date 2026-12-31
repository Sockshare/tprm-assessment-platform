-- 006_governance_risk_audit.sql
-- Layer 4: Risk Register (RISK), Policy & Crosswalk (POL), Audit (AUD), BCDR (BCDR), Incidents & AI Gov (INC/AI)

CREATE TABLE IF NOT EXISTS risk_register_items (
    id SERIAL PRIMARY KEY,
    risk_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    source_module TEXT NOT NULL DEFAULT 'risk',
    severity TEXT NOT NULL DEFAULT 'Medium',
    likelihood TEXT NOT NULL DEFAULT 'Medium',
    treatment TEXT NOT NULL DEFAULT 'Mitigate',
    compensating_controls TEXT DEFAULT '',
    exception_expires_on DATE,
    status TEXT NOT NULL DEFAULT 'Open',
    owner TEXT DEFAULT 'Analyst',
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    linked_vendor_id INTEGER REFERENCES vendors(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS policy_documents (
    id SERIAL PRIMARY KEY,
    policy_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    version TEXT NOT NULL DEFAULT '1.0',
    category TEXT NOT NULL DEFAULT 'Security Policy',
    owner TEXT DEFAULT 'GRC',
    status TEXT NOT NULL DEFAULT 'Draft',
    next_review_date DATE,
    summary TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS control_crosswalk (
    id SERIAL PRIMARY KEY,
    control_code TEXT UNIQUE NOT NULL,
    control_title TEXT NOT NULL,
    policy_id INTEGER REFERENCES policy_documents(id) ON DELETE SET NULL,
    soc2_ref TEXT DEFAULT '',
    nist_800_53_ref TEXT DEFAULT '',
    iso_27001_ref TEXT DEFAULT '',
    cmmc_ref TEXT DEFAULT '',
    test_status TEXT NOT NULL DEFAULT 'Untested',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_engagements (
    id SERIAL PRIMARY KEY,
    audit_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    audit_type TEXT NOT NULL DEFAULT 'External',
    framework TEXT NOT NULL DEFAULT 'SOC 2',
    auditor TEXT DEFAULT '',
    start_date DATE,
    target_end_date DATE,
    status TEXT NOT NULL DEFAULT 'Planning',
    notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_evidence_requests (
    id SERIAL PRIMARY KEY,
    audit_id INTEGER NOT NULL REFERENCES audit_engagements(id) ON DELETE CASCADE,
    control_ref TEXT NOT NULL,
    request_title TEXT NOT NULL,
    owner TEXT DEFAULT 'Analyst',
    due_date DATE,
    status TEXT NOT NULL DEFAULT 'Open',
    evidence_notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS bcdr_plans (
    id SERIAL PRIMARY KEY,
    bcdr_code TEXT UNIQUE NOT NULL,
    system_name TEXT NOT NULL,
    bia_tier TEXT NOT NULL DEFAULT 'Tier 1',
    rto_hours INTEGER NOT NULL DEFAULT 4,
    rpo_hours INTEGER NOT NULL DEFAULT 1,
    last_dr_test_date DATE,
    next_dr_test_date DATE,
    failover_status TEXT NOT NULL DEFAULT 'Pending Test',
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS security_incidents (
    id SERIAL PRIMARY KEY,
    incident_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    incident_type TEXT NOT NULL DEFAULT 'Internal',
    severity TEXT NOT NULL DEFAULT 'Medium',
    status TEXT NOT NULL DEFAULT 'Investigating',
    detected_at TIMESTAMPTZ DEFAULT NOW(),
    containment_summary TEXT DEFAULT '',
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    linked_vendor_id INTEGER REFERENCES vendors(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ai_model_registry (
    id SERIAL PRIMARY KEY,
    ai_code TEXT UNIQUE NOT NULL,
    model_name TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'Local (Ollama)',
    hosting_mode TEXT NOT NULL DEFAULT 'Air-Gapped Local',
    allowed_data_classes TEXT[] DEFAULT '{}',
    guardrails_summary TEXT DEFAULT '',
    approval_status TEXT NOT NULL DEFAULT 'In Review',
    owner TEXT DEFAULT 'Analyst',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_risk_register_status ON risk_register_items (status, exception_expires_on);
CREATE INDEX IF NOT EXISTS idx_policy_review ON policy_documents (next_review_date, status);
CREATE INDEX IF NOT EXISTS idx_audit_status ON audit_engagements (status, target_end_date);
CREATE INDEX IF NOT EXISTS idx_bcdr_next_test ON bcdr_plans (next_dr_test_date, bia_tier);
CREATE INDEX IF NOT EXISTS idx_incidents_status ON security_incidents (status, severity);
CREATE INDEX IF NOT EXISTS idx_ai_registry_status ON ai_model_registry (approval_status);
