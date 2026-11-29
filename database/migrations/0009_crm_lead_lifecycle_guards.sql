-- Governed CRM lead lifecycle and append-only deletion protections.
ALTER TABLE crm_leads
    ADD COLUMN version BIGINT NOT NULL DEFAULT 1 CHECK (version > 0);

CREATE OR REPLACE FUNCTION guard_crm_lead_update() RETURNS trigger AS $$
BEGIN
    IF NEW.source_system IS DISTINCT FROM OLD.source_system
       OR NEW.source_event_id IS DISTINCT FROM OLD.source_event_id
       OR NEW.source_channel IS DISTINCT FROM OLD.source_channel
       OR NEW.caller_e164_ciphertext IS DISTINCT FROM OLD.caller_e164_ciphertext
       OR NEW.dialed_number_ciphertext IS DISTINCT FROM OLD.dialed_number_ciphertext
       OR NEW.enquiry_text_ciphertext IS DISTINCT FROM OLD.enquiry_text_ciphertext
       OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint
       OR NEW.classification IS DISTINCT FROM OLD.classification
       OR NEW.provenance IS DISTINCT FROM OLD.provenance
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'crm_lead_source_and_personal_data_are_immutable';
    END IF;

    IF NEW.contact_permission_status IS DISTINCT FROM OLD.contact_permission_status THEN
        RAISE EXCEPTION 'contact_permission_requires_consent_evidence_workflow';
    END IF;

    IF NEW.last_verified_at IS DISTINCT FROM OLD.last_verified_at THEN
        RAISE EXCEPTION 'verification_timestamp_requires_verification_workflow';
    END IF;

    IF NEW.owner_id IS NULL OR length(trim(NEW.owner_id)) = 0 OR length(NEW.owner_id) > 128 THEN
        RAISE EXCEPTION 'crm_lead_owner_invalid';
    END IF;

    IF NEW.version <> OLD.version + 1 THEN
        RAISE EXCEPTION 'crm_lead_version_must_increment_once';
    END IF;

    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
        (OLD.status = 'needs_review' AND NEW.status IN ('in_progress', 'closed'))
        OR (OLD.status = 'in_progress' AND NEW.status IN ('qualified', 'closed'))
        OR (OLD.status = 'qualified' AND NEW.status = 'closed')
    ) THEN
        RAISE EXCEPTION 'crm_lead_status_transition_invalid';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER crm_leads_guard_update
BEFORE UPDATE ON crm_leads
FOR EACH ROW EXECUTE FUNCTION guard_crm_lead_update();

CREATE OR REPLACE FUNCTION reject_crm_lead_delete() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'crm_leads_delete_forbidden_use_retention_workflow';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER crm_leads_no_delete
BEFORE DELETE ON crm_leads
FOR EACH ROW EXECUTE FUNCTION reject_crm_lead_delete();

CREATE OR REPLACE FUNCTION reject_crm_truncate() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'crm_history_truncate_forbidden';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER crm_leads_no_truncate
BEFORE TRUNCATE ON crm_leads
FOR EACH STATEMENT EXECUTE FUNCTION reject_crm_truncate();

CREATE TRIGGER crm_lead_events_no_truncate
BEFORE TRUNCATE ON crm_lead_events
FOR EACH STATEMENT EXECUTE FUNCTION reject_crm_truncate();

CREATE TRIGGER twilio_call_events_no_truncate
BEFORE TRUNCATE ON twilio_call_events
FOR EACH STATEMENT EXECUTE FUNCTION reject_crm_truncate();
