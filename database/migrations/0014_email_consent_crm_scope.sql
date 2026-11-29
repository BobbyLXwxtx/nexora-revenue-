-- Bind email consent and draft requests to a specific CRM lead and owner scope.
ALTER TABLE email_consent_records
    ADD COLUMN lead_id UUID REFERENCES crm_leads(lead_id);

ALTER TABLE email_draft_outbox
    ADD COLUMN lead_id UUID REFERENCES crm_leads(lead_id);

CREATE INDEX idx_email_consent_lead_scope
    ON email_consent_records (lead_id, recipient_email_hmac, purpose, granted_at DESC);

CREATE OR REPLACE FUNCTION require_email_consent_lead_binding() RETURNS trigger AS $$
BEGIN
    IF NEW.lead_id IS NULL THEN
        RAISE EXCEPTION 'email_consent_must_be_bound_to_crm_lead';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER email_consent_lead_binding
BEFORE INSERT ON email_consent_records
FOR EACH ROW EXECUTE FUNCTION require_email_consent_lead_binding();

CREATE OR REPLACE FUNCTION require_email_outbox_lead_binding() RETURNS trigger AS $$
DECLARE
    v_consent_lead_id UUID;
BEGIN
    IF NEW.lead_id IS NULL THEN
        RAISE EXCEPTION 'email_draft_must_be_bound_to_crm_lead';
    END IF;
    SELECT lead_id INTO v_consent_lead_id
      FROM email_consent_records
     WHERE consent_id = NEW.consent_id;
    IF NOT FOUND OR v_consent_lead_id IS DISTINCT FROM NEW.lead_id THEN
        RAISE EXCEPTION 'email_draft_consent_lead_mismatch';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER email_draft_outbox_lead_binding
BEFORE INSERT ON email_draft_outbox
FOR EACH ROW EXECUTE FUNCTION require_email_outbox_lead_binding();

CREATE OR REPLACE FUNCTION guard_email_draft_outbox_update() RETURNS trigger AS $$
BEGIN
    IF NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
       OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint
       OR NEW.template_id IS DISTINCT FROM OLD.template_id
       OR NEW.template_version IS DISTINCT FROM OLD.template_version
       OR NEW.recipient_email_ciphertext IS DISTINCT FROM OLD.recipient_email_ciphertext
       OR NEW.recipient_email_hmac IS DISTINCT FROM OLD.recipient_email_hmac
       OR NEW.consent_id IS DISTINCT FROM OLD.consent_id
       OR NEW.lead_id IS DISTINCT FROM OLD.lead_id
       OR NEW.purpose IS DISTINCT FROM OLD.purpose
       OR NEW.requested_by IS DISTINCT FROM OLD.requested_by
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'email_draft_request_identity_immutable';
    END IF;

    IF NOT (
        (OLD.status = 'pending' AND NEW.status IN ('created', 'reconciliation_required', 'failed'))
        OR (OLD.status = 'reconciliation_required' AND NEW.status IN ('created', 'failed'))
    ) THEN
        RAISE EXCEPTION 'email_draft_status_transition_invalid';
    END IF;

    IF NEW.updated_at <= OLD.updated_at THEN
        RAISE EXCEPTION 'email_draft_updated_at_must_advance';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
