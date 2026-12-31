-- 003_shared_platform_core.sql
-- Layer 1: Local CMDB, Universal Request Engine, Global Notes, and Security Intake Triage

CREATE TABLE IF NOT EXISTS assets_cmdb (
    id SERIAL PRIMARY KEY,
    asset_code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    asset_type TEXT NOT NULL DEFAULT 'Application',
    data_classification TEXT[] DEFAULT '{}',
    criticality_tier TEXT NOT NULL DEFAULT 'Tier 2',
    owner TEXT DEFAULT '',
    environment TEXT DEFAULT 'Production',
    description TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Active',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS asset_relationships (
    id SERIAL PRIMARY KEY,
    parent_asset_id INTEGER NOT NULL REFERENCES assets_cmdb(id) ON DELETE CASCADE,
    child_asset_id INTEGER NOT NULL REFERENCES assets_cmdb(id) ON DELETE CASCADE,
    relationship_type TEXT NOT NULL DEFAULT 'depends_on',
    notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (parent_asset_id, child_asset_id, relationship_type)
);

CREATE TABLE IF NOT EXISTS universal_requests (
    id SERIAL PRIMARY KEY,
    ticket_code TEXT UNIQUE NOT NULL,
    module_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT DEFAULT '',
    state TEXT NOT NULL DEFAULT 'Submitted',
    priority TEXT NOT NULL DEFAULT 'Medium',
    requester TEXT DEFAULT '',
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    linked_vendor_id INTEGER REFERENCES vendors(id) ON DELETE SET NULL,
    sla_due_date DATE,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS request_activity_log (
    id SERIAL PRIMARY KEY,
    request_id INTEGER NOT NULL REFERENCES universal_requests(id) ON DELETE CASCADE,
    actor TEXT NOT NULL DEFAULT 'Analyst',
    action TEXT NOT NULL,
    details TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS global_notes (
    id SERIAL PRIMARY KEY,
    note_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'General',
    tags TEXT[] DEFAULT '{}',
    entity_type TEXT NOT NULL DEFAULT 'standalone',
    entity_id INTEGER,
    pinned BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS intake_triage_records (
    id SERIAL PRIMARY KEY,
    intake_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    requester TEXT DEFAULT '',
    scope_type TEXT NOT NULL DEFAULT 'Internal',
    touches_company_data BOOLEAN NOT NULL DEFAULT TRUE,
    data_classifications TEXT[] DEFAULT '{}',
    uses_ai BOOLEAN NOT NULL DEFAULT FALSE,
    summary TEXT DEFAULT '',
    routed_modules TEXT[] DEFAULT '{}',
    spawned_tickets TEXT[] DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'Triaged',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_universal_requests_module_state ON universal_requests (module_key, state);
CREATE INDEX IF NOT EXISTS idx_universal_requests_sla ON universal_requests (sla_due_date);
CREATE INDEX IF NOT EXISTS idx_global_notes_entity ON global_notes (entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_assets_cmdb_tier ON assets_cmdb (criticality_tier, status);
