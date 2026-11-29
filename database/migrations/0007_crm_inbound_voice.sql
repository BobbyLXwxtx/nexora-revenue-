-- Internal CRM inbound voice lead intake. No payment or outbound-contact schema.
CREATE TABLE crm_leads (
    lead_id UUID PRIMARY KEY,
    source_system TEXT NOT NULL CHECK (source_system = 'twilio'),
    source_event_id TEXT NOT NULL,
    source_channel TEXT NOT NULL CHECK (source_channel = 'inbound_voice'),
    caller_e164_ciphertext BYTEA NOT NULL,
    dialed_number_ciphertext BYTEA NOT NULL,
    enquiry_text_ciphertext BYTEA NOT NULL,
    request_fingerprint CHAR(64) NOT NULL,
    classification TEXT NOT NULL CHECK (classification = 'personal'),
    provenance JSONB NOT NULL,
    contact_permission_status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (contact_permission_status IN ('unknown', 'permitted', 'prohibited')),
    status TEXT NOT NULL DEFAULT 'needs_review'
        CHECK (status IN ('needs_review', 'in_progress', 'qualified', 'closed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_system, source_event_id)
);

CREATE TABLE crm_follow_up_tasks (
    task_id UUID PRIMARY KEY,
    lead_id UUID NOT NULL UNIQUE REFERENCES crm_leads(lead_id),
    task_type TEXT NOT NULL CHECK (task_type = 'staff_review'),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'claimed', 'completed', 'cancelled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE crm_lead_events (
    event_id UUID PRIMARY KEY,
    lead_id UUID NOT NULL REFERENCES crm_leads(lead_id),
    event_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    payload JSONB NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE twilio_call_events (
    event_id UUID PRIMARY KEY,
    provider_event_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    outcome TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (provider_event_id, event_type, outcome)
);

CREATE INDEX idx_crm_leads_review_queue
    ON crm_leads (status, created_at) WHERE status = 'needs_review';
CREATE INDEX idx_crm_tasks_open
    ON crm_follow_up_tasks (status, created_at) WHERE status = 'open';
CREATE INDEX idx_crm_lead_events_lead
    ON crm_lead_events (lead_id, occurred_at);
CREATE INDEX idx_twilio_call_events_call
    ON twilio_call_events (provider_event_id, created_at);

CREATE OR REPLACE FUNCTION reject_crm_event_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'CRM event history is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER crm_lead_events_no_mutation
BEFORE UPDATE OR DELETE ON crm_lead_events
FOR EACH ROW EXECUTE FUNCTION reject_crm_event_mutation();

CREATE TRIGGER twilio_call_events_no_mutation
BEFORE UPDATE OR DELETE ON twilio_call_events
FOR EACH ROW EXECUTE FUNCTION reject_crm_event_mutation();
