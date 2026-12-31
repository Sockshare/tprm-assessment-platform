-- 005_internal_ops_queues.sql
-- Layer 3: Internal App Security (APP), Privacy (PRIV), Change Mgmt (CHG), Firewall (FW), IAM (IAM)

CREATE TABLE IF NOT EXISTS app_security_reviews (
    id SERIAL PRIMARY KEY,
    review_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    review_type TEXT NOT NULL DEFAULT 'Architecture Review',
    frameworks TEXT[] DEFAULT '{}',
    data_flow_documented BOOLEAN NOT NULL DEFAULT FALSE,
    risk_rating TEXT NOT NULL DEFAULT 'Medium',
    status TEXT NOT NULL DEFAULT 'Submitted',
    reviewer TEXT DEFAULT 'Analyst',
    summary TEXT DEFAULT '',
    linked_request_id INTEGER REFERENCES universal_requests(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS privacy_assessments (
    id SERIAL PRIMARY KEY,
    privacy_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    assessment_type TEXT NOT NULL DEFAULT 'DPIA',
    regulations TEXT[] DEFAULT '{}',
    data_subjects TEXT DEFAULT '',
    legal_basis TEXT DEFAULT '',
    cross_border_transfer BOOLEAN NOT NULL DEFAULT FALSE,
    risk_level TEXT NOT NULL DEFAULT 'Medium',
    status TEXT NOT NULL DEFAULT 'Submitted',
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    linked_request_id INTEGER REFERENCES universal_requests(id) ON DELETE SET NULL,
    notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS change_requests (
    id SERIAL PRIMARY KEY,
    change_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    change_type TEXT NOT NULL DEFAULT 'Normal',
    blast_radius TEXT NOT NULL DEFAULT 'Low',
    maintenance_window TEXT DEFAULT '',
    rollback_plan TEXT NOT NULL DEFAULT '',
    cab_approval TEXT NOT NULL DEFAULT 'Pending',
    status TEXT NOT NULL DEFAULT 'Submitted',
    requester TEXT DEFAULT 'Analyst',
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    linked_request_id INTEGER REFERENCES universal_requests(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS firewall_requests (
    id SERIAL PRIMARY KEY,
    fw_code TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    source_cidr TEXT NOT NULL,
    dest_cidr TEXT NOT NULL,
    port TEXT NOT NULL,
    protocol TEXT NOT NULL DEFAULT 'TCP',
    direction TEXT NOT NULL DEFAULT 'Outbound',
    rule_check_status TEXT NOT NULL DEFAULT 'Pending',
    expires_on DATE,
    status TEXT NOT NULL DEFAULT 'Submitted',
    justification TEXT DEFAULT '',
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    linked_request_id INTEGER REFERENCES universal_requests(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS iam_access_requests (
    id SERIAL PRIMARY KEY,
    iam_code TEXT UNIQUE NOT NULL,
    target_user TEXT NOT NULL,
    target_system TEXT NOT NULL,
    access_level TEXT NOT NULL DEFAULT 'Standard',
    justification TEXT NOT NULL DEFAULT '',
    recert_due_date DATE,
    status TEXT NOT NULL DEFAULT 'Submitted',
    approver TEXT DEFAULT '',
    linked_asset_id INTEGER REFERENCES assets_cmdb(id) ON DELETE SET NULL,
    linked_request_id INTEGER REFERENCES universal_requests(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_app_sec_status ON app_security_reviews (status, risk_rating);
CREATE INDEX IF NOT EXISTS idx_privacy_status ON privacy_assessments (status, assessment_type);
CREATE INDEX IF NOT EXISTS idx_change_status ON change_requests (status, change_type);
CREATE INDEX IF NOT EXISTS idx_fw_expires ON firewall_requests (expires_on, status);
CREATE INDEX IF NOT EXISTS idx_iam_recert ON iam_access_requests (recert_due_date, status);
