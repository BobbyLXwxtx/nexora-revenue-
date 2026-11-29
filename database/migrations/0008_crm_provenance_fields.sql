-- Explicit provenance ownership and verification state for CRM master records.
ALTER TABLE crm_leads
    ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'sales-operations-queue',
    ADD COLUMN last_verified_at TIMESTAMPTZ;

COMMENT ON COLUMN crm_leads.last_verified_at IS
    'NULL until a trusted human or source-system verification event is recorded.';
