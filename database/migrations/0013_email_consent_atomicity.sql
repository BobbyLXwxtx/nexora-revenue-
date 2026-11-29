-- Serialize email draft reservation against consent revocation and suppression changes.
ALTER TABLE email_draft_outbox
    ADD COLUMN purpose TEXT NOT NULL DEFAULT 'legacy_unknown';
ALTER TABLE email_draft_outbox
    ALTER COLUMN purpose DROP DEFAULT;

CREATE OR REPLACE FUNCTION guard_email_draft_outbox_update() RETURNS trigger AS $$
BEGIN
    IF NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
       OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint
       OR NEW.template_id IS DISTINCT FROM OLD.template_id
       OR NEW.template_version IS DISTINCT FROM OLD.template_version
       OR NEW.recipient_email_ciphertext IS DISTINCT FROM OLD.recipient_email_ciphertext
       OR NEW.recipient_email_hmac IS DISTINCT FROM OLD.recipient_email_hmac
       OR NEW.consent_id IS DISTINCT FROM OLD.consent_id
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

CREATE OR REPLACE FUNCTION lock_email_recipient_on_consent_insert() RETURNS trigger AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.recipient_email_hmac, 0));
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER email_consent_insert_recipient_lock
BEFORE INSERT ON email_consent_records
FOR EACH ROW EXECUTE FUNCTION lock_email_recipient_on_consent_insert();

CREATE OR REPLACE FUNCTION lock_email_recipient_on_suppression_insert() RETURNS trigger AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.recipient_email_hmac, 0));
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER email_suppression_insert_recipient_lock
BEFORE INSERT ON email_suppression_records
FOR EACH ROW EXECUTE FUNCTION lock_email_recipient_on_suppression_insert();

CREATE OR REPLACE FUNCTION lock_email_recipient_on_revocation() RETURNS trigger AS $$
DECLARE
    v_recipient_hash CHAR(64);
BEGIN
    SELECT recipient_email_hmac INTO v_recipient_hash
      FROM email_consent_records
     WHERE consent_id = NEW.consent_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'email_consent_record_missing_for_revocation';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(v_recipient_hash, 0));
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER email_consent_revocation_recipient_lock
BEFORE INSERT ON email_consent_revocations
FOR EACH ROW EXECUTE FUNCTION lock_email_recipient_on_revocation();
