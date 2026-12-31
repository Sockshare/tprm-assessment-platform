-- 002_platform_utils.sql
-- Atomic sequence counter for standardized ticket IDs (e.g., TPRA-2026-0001)
CREATE TABLE IF NOT EXISTS ticket_sequences (
    prefix TEXT NOT NULL,
    year INTEGER NOT NULL,
    last_seq INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (prefix, year)
);
