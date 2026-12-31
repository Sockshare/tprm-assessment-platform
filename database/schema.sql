-- 1. Vendors & Internal Business Intake
CREATE TABLE IF NOT EXISTS vendors (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    industry VARCHAR(120) DEFAULT '',
    delivery_model VARCHAR(32) NOT NULL DEFAULT 'SaaS', -- SaaS | PaaS | IaaS | AI Application
    lifecycle_status VARCHAR(48) NOT NULL DEFAULT 'Intake', -- Intake | Under Assessment | Conditional Approval | Approved | Annual Review | Offboarding | Retired
    inherent_risk_tier VARCHAR(32) NOT NULL DEFAULT 'Tier 2 - High',

    -- Internal Business Intake
    business_owner VARCHAR(150) NOT NULL DEFAULT '',
    business_purpose TEXT DEFAULT '',
    data_types TEXT[] DEFAULT '{}',             -- PII, PCI, ePHI, Financial, Source Code, Confidential IP, Public
    data_flow_method TEXT DEFAULT '',           -- Bi-directional API, One-way SFTP, Portal Upload, etc.
    system_integration TEXT DEFAULT '',         -- SSO/IdP, VPC Peering, Standalone, Admin Write Access
    communication_style TEXT DEFAULT '',        -- Shared Slack, Ticketing Portal, Email, Dedicated CSM
    exit_strategy TEXT DEFAULT '',
    next_review_date DATE,
    cod_received BOOLEAN DEFAULT FALSE,         -- Certificate of Data Destruction (for Offboarding)
    notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Attached Contacts (External Vendor & Internal Business)
CREATE TABLE IF NOT EXISTS vendor_contacts (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    full_name VARCHAR(150) NOT NULL,
    email VARCHAR(255) DEFAULT '',
    phone VARCHAR(64) DEFAULT '',
    side VARCHAR(32) NOT NULL DEFAULT 'External Vendor', -- External Vendor | Internal Business
    role VARCHAR(120) NOT NULL DEFAULT '',               -- CISO, Security Lead, AE, Legal, Business Sponsor, Tech Lead
    notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 3. 4th-Party Subprocessors
CREATE TABLE IF NOT EXISTS subprocessors (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL,
    purpose VARCHAR(255) DEFAULT '',
    data_shared VARCHAR(255) DEFAULT '',
    region VARCHAR(100) DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Ad-Hoc Trigger Events (Breaches, Acquisitions, Scope Changes)
CREATE TABLE IF NOT EXISTS trigger_events (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    event_type VARCHAR(64) NOT NULL,            -- Public Breach | M&A / Acquisition | Scope Expansion | SLA Failure
    description TEXT NOT NULL,
    requires_reassessment BOOLEAN DEFAULT TRUE,
    resolved BOOLEAN DEFAULT FALSE,
    event_date DATE DEFAULT CURRENT_DATE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 5. Versioned Assessments & Governance Sign-Off
CREATE TABLE IF NOT EXISTS assessments (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    version_label VARCHAR(120) NOT NULL DEFAULT 'v1 - Onboarding',
    standards_selected TEXT[] NOT NULL,
    model_used VARCHAR(100) NOT NULL,
    overall_score NUMERIC(5,2) DEFAULT 0,
    residual_risk VARCHAR(32) DEFAULT 'Pending', -- Low | Medium | High | Critical
    analyst_summary TEXT DEFAULT '',

    -- Final Governance Sign-Off (Go / No-Go Gate)
    decision VARCHAR(48) DEFAULT 'Pending',      -- Pending | Approved | Approved with Conditions | Rejected
    decision_rationale TEXT DEFAULT '',
    analyst_signoff VARCHAR(150) DEFAULT '',
    sponsor_signoff VARCHAR(150) DEFAULT '',
    finalized_at TIMESTAMPTZ,
    report_hash VARCHAR(64),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- 6. Multi-Document Evidence Bundles (with Expiration & Bridge Letter Tracking)
CREATE TABLE IF NOT EXISTS evidence_documents (
    id SERIAL PRIMARY KEY,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    filename VARCHAR(255) NOT NULL,
    doc_type VARCHAR(64) DEFAULT 'Security Policy', -- SOC 2 Type II | PCI AoC | SIG/CAIQ | Pen Test | DPA | Security Policy
    content_text TEXT NOT NULL,
    evidence_date DATE,
    expiration_date DATE,
    bridge_letter_required BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 7. Findings (AI First-Pass + HITL Overrides + SLA + Risk Exceptions)
CREATE TABLE IF NOT EXISTS findings (
    id SERIAL PRIMARY KEY,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    standard_id VARCHAR(64) NOT NULL,
    control_id VARCHAR(64) NOT NULL,
    control_title VARCHAR(255) NOT NULL,
    severity VARCHAR(32) NOT NULL,              -- Critical | High | Medium | Low

    -- Original AI Evaluation (Immutable for Auditability)
    ai_verdict VARCHAR(32) NOT NULL,            -- Met | Partial | Gap | N/A
    ai_location VARCHAR(255) DEFAULT '',
    ai_evidence_quote TEXT DEFAULT '',
    ai_violation_explanation TEXT DEFAULT '',

    -- Human-in-the-Loop (HITL) / Out-of-Band Evidence Override
    final_verdict VARCHAR(32) NOT NULL,
    evidence_present BOOLEAN DEFAULT FALSE,
    evidence_source_type VARCHAR(64) DEFAULT 'Uploaded Document', -- Uploaded Document | Phone Call / Verbal Attestation | Live Screen-Share | Follow-Up Email
    analyst_explanation TEXT DEFAULT '',
    attested_by_contact_id INTEGER REFERENCES vendor_contacts(id) ON DELETE SET NULL,
    overridden_by VARCHAR(120),
    overridden_at TIMESTAMPTZ,

    -- Remediation SLA Tracking
    remediation_sla_days INTEGER DEFAULT 60,
    target_fix_date DATE,

    -- Risk Exception / Acceptance
    exception_approved BOOLEAN DEFAULT FALSE,
    exception_owner VARCHAR(120) DEFAULT '',
    compensating_control TEXT DEFAULT '',
    exception_expires_at DATE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 8. Follow-Ups & POA&M Tracker (Vendor vs. Internal Business Owner)
CREATE TABLE IF NOT EXISTS follow_ups (
    id SERIAL PRIMARY KEY,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    finding_id INTEGER REFERENCES findings(id) ON DELETE SET NULL,
    owner_side VARCHAR(32) NOT NULL DEFAULT 'External Vendor', -- External Vendor | Internal Business
    assigned_contact_id INTEGER REFERENCES vendor_contacts(id) ON DELETE SET NULL,
    question TEXT NOT NULL,
    required_artifact VARCHAR(255) DEFAULT '',
    status VARCHAR(32) DEFAULT 'Open',          -- Open | Pending Vendor | Pending Business | Resolved
    due_date DATE,
    next_followup_date DATE,
    response_notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 9. Contract Addendums (Legal / Procurement Handoff)
CREATE TABLE IF NOT EXISTS contract_addendums (
    id SERIAL PRIMARY KEY,
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    clause_title VARCHAR(255) NOT NULL,
    rationale TEXT NOT NULL,
    priority VARCHAR(32) DEFAULT 'High',        -- Critical | High | Medium
    status VARCHAR(32) DEFAULT 'Required',      -- Required | Sent to Legal | Executed
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 10. Auto-Updating Living Context Documents (for Local Ollama AI Insights)
CREATE TABLE IF NOT EXISTS living_contexts (
    id SERIAL PRIMARY KEY,
    scope VARCHAR(32) NOT NULL,                 -- global | vendor
    vendor_id INTEGER REFERENCES vendors(id) ON DELETE CASCADE,
    content_md TEXT NOT NULL,
    token_estimate INTEGER DEFAULT 0,
    sha256_hash VARCHAR(64) NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (scope, vendor_id)
);

-- 11. Immutable SHA-256 Audit Ledger
CREATE TABLE IF NOT EXISTS audit_logs (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER REFERENCES vendors(id) ON DELETE CASCADE,
    assessment_id INTEGER REFERENCES assessments(id) ON DELETE CASCADE,
    actor VARCHAR(120) NOT NULL,
    event_type VARCHAR(64) NOT NULL,            -- VENDOR_CREATED | ASSESSMENT_RUN | FINDING_OVERRIDE | EXCEPTION_GRANTED | GOVERNANCE_SIGNOFF | LIVING_DOC_UPDATED | REPORT_EXPORTED
    before_state JSONB,
    after_state JSONB,
    reason TEXT DEFAULT '',
    sha256_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 12. Company Questionnaires (migration 001 builds on these)
CREATE TABLE IF NOT EXISTS questionnaire_templates (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    client_org TEXT DEFAULT '',
    questionnaire_type TEXT NOT NULL DEFAULT 'External Vendor',
    mapped_standards TEXT[] NOT NULL DEFAULT '{}',
    description TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS questionnaire_questions (
    id SERIAL PRIMARY KEY,
    template_id INTEGER NOT NULL REFERENCES questionnaire_templates(id) ON DELETE CASCADE,
    section TEXT DEFAULT 'General',
    question_number TEXT DEFAULT '',
    question_text TEXT NOT NULL,
    response_type TEXT NOT NULL DEFAULT 'Yes/No/Partial',
    mapped_standard_id TEXT DEFAULT '',
    mapped_control_id TEXT DEFAULT '',
    expected_evidence TEXT DEFAULT '',
    severity TEXT NOT NULL DEFAULT 'Medium',
    sort_order INTEGER NOT NULL DEFAULT 0,
    evidence_required BOOLEAN DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS questionnaire_responses (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    template_id INTEGER NOT NULL REFERENCES questionnaire_templates(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questionnaire_questions(id) ON DELETE CASCADE,
    assessment_id INTEGER REFERENCES assessments(id) ON DELETE SET NULL,
    answer_status TEXT DEFAULT 'Pending',
    answer_text TEXT DEFAULT '',
    evidence_notes TEXT DEFAULT '',
    responded_by TEXT DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (vendor_id, template_id, question_id)
);

-- 13. Evidence Search Index (hybrid vector and full-text)
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS document_chunks (
    id SERIAL PRIMARY KEY,
    vendor_id INTEGER,
    evidence_id INTEGER,
    filename TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    chunk_text TEXT NOT NULL,
    embedding vector(768) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_doc_chunks_embedding ON document_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_doc_chunks_fts ON document_chunks USING gin (to_tsvector('english', chunk_text));
CREATE INDEX IF NOT EXISTS idx_doc_chunks_vendor ON document_chunks (vendor_id);
