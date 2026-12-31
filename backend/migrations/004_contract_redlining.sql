-- 004_contract_redlining.sql
-- Layer 2: Contract & Security Addendum Redlining (CONT)

CREATE TABLE IF NOT EXISTS contract_reviews (
    id SERIAL PRIMARY KEY,
    contract_code TEXT UNIQUE NOT NULL,
    vendor_id INTEGER REFERENCES vendors(id) ON DELETE SET NULL,
    vendor_name TEXT NOT NULL,
    doc_type TEXT NOT NULL DEFAULT 'DPA',
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'In Review',
    legal_signoff TEXT NOT NULL DEFAULT 'Pending',
    effective_date DATE,
    renewal_date DATE,
    original_filename TEXT DEFAULT '',
    stored_path TEXT DEFAULT '',
    sha256_hash TEXT DEFAULT '',
    extracted_text TEXT DEFAULT '',
    linked_request_id INTEGER REFERENCES universal_requests(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS contract_redlines (
    id SERIAL PRIMARY KEY,
    contract_id INTEGER NOT NULL REFERENCES contract_reviews(id) ON DELETE CASCADE,
    clause_category TEXT NOT NULL,
    risk_level TEXT NOT NULL DEFAULT 'Medium',
    vendor_language TEXT NOT NULL,
    fallback_clause TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Open',
    analyst_notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_contract_reviews_vendor ON contract_reviews (vendor_id, status);
CREATE INDEX IF NOT EXISTS idx_contract_reviews_renewal ON contract_reviews (renewal_date);
CREATE INDEX IF NOT EXISTS idx_contract_redlines_contract ON contract_redlines (contract_id, status);
