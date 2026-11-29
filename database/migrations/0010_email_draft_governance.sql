-- Governed Microsoft 365 email drafts. There is deliberately no send table or send procedure.
CREATE TABLE approved_email_templates (
    template_id UUID PRIMARY KEY,
    template_key TEXT NOT NULL,
    version TEXT NOT NULL,
    policy_version_id UUID NOT NULL REFERENCES policy_versions(policy_version_id),
    approval_id UUID NOT NULL REFERENCES approval_decisions(approval_id),
    subject_template TEXT NOT NULL,
    body_template TEXT NOT NULL,
    allowed_variables JSONB NOT NULL,
    checksum_sha256 CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (template_key, version)
);

CREATE TABLE email_consent_records (
    consent_id UUID PRIMARY KEY,
    recipient_email_ciphertext BYTEA NOT NULL,
    recipient_email_hmac CHAR(64) NOT NULL,
    purpose TEXT NOT NULL,
    consent_basis TEXT NOT NULL CHECK (consent_basis IN ('express', 'implied')),
    consent_source TEXT NOT NULL,
    evidence_reference TEXT NOT NULL,
    granted_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ,
    captured_by TEXT NOT NULL,
    classification TEXT NOT NULL DEFAULT 'personal' CHECK (classification = 'personal'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (expires_at IS NULL OR expires_at > granted_at)
);

CREATE TABLE email_consent_revocations (
    revocation_id UUID PRIMARY KEY,
    consent_id UUID NOT NULL UNIQUE REFERENCES email_consent_records(consent_id),
    revoked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_by TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE email_suppression_records (
    suppression_id UUID PRIMARY KEY,
    recipient_email_hmac CHAR(64) NOT NULL,
    reason TEXT NOT NULL,
    source TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE email_draft_outbox (
    idempotency_key TEXT PRIMARY KEY,
    request_fingerprint CHAR(64) NOT NULL,
    template_id UUID NOT NULL REFERENCES approved_email_templates(template_id),
    template_version TEXT NOT NULL,
    recipient_email_ciphertext BYTEA NOT NULL,
    recipient_email_hmac CHAR(64) NOT NULL,
    consent_id UUID NOT NULL REFERENCES email_consent_records(consent_id),
    requested_by TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'created', 'reconciliation_required', 'failed')),
    graph_message_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((status = 'created' AND graph_message_id IS NOT NULL)
        OR (status <> 'created' AND graph_message_id IS NULL))
);

CREATE TABLE email_draft_events (
    event_id UUID PRIMARY KEY,
    idempotency_key TEXT NOT NULL REFERENCES email_draft_outbox(idempotency_key),
    event_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    payload JSONB NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_email_consent_lookup
    ON email_consent_records (recipient_email_hmac, purpose, granted_at DESC);
CREATE INDEX idx_email_suppression_lookup
    ON email_suppression_records (recipient_email_hmac);
CREATE INDEX idx_email_draft_outbox_status
    ON email_draft_outbox (status, created_at);

CREATE OR REPLACE FUNCTION guard_approved_email_template() RETURNS trigger AS $$
DECLARE
    v_approval approval_decisions%ROWTYPE;
    v_policy policy_versions%ROWTYPE;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'approved_email_templates_are_immutable';
    END IF;

    SELECT * INTO v_approval
      FROM approval_decisions
     WHERE approval_id = NEW.approval_id
       AND subject_type = 'email_template'
       AND subject_id = NEW.template_id::text
       AND decision = 'approved';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'approved_email_template_approval_required';
    END IF;

    SELECT * INTO v_policy
      FROM policy_versions
     WHERE policy_version_id = NEW.policy_version_id
       AND status = 'approved'
       AND effective_at IS NOT NULL
       AND effective_at <= now()
       AND (expires_at IS NULL OR expires_at > now());
    IF NOT FOUND THEN
        RAISE EXCEPTION 'approved_email_template_policy_not_active';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER approved_email_templates_immutable
BEFORE INSERT OR UPDATE OR DELETE ON approved_email_templates
FOR EACH ROW EXECUTE FUNCTION guard_approved_email_template();

CREATE OR REPLACE FUNCTION guard_email_draft_outbox_update() RETURNS trigger AS $$
BEGIN
    IF NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
       OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint
       OR NEW.template_id IS DISTINCT FROM OLD.template_id
       OR NEW.template_version IS DISTINCT FROM OLD.template_version
       OR NEW.recipient_email_ciphertext IS DISTINCT FROM OLD.recipient_email_ciphertext
       OR NEW.recipient_email_hmac IS DISTINCT FROM OLD.recipient_email_hmac
       OR NEW.consent_id IS DISTINCT FROM OLD.consent_id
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

CREATE TRIGGER email_draft_outbox_guard
BEFORE UPDATE ON email_draft_outbox
FOR EACH ROW EXECUTE FUNCTION guard_email_draft_outbox_update();

CREATE OR REPLACE FUNCTION reject_email_history_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'email_governance_history_is_append_only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER email_consent_records_no_mutation
BEFORE UPDATE OR DELETE ON email_consent_records
FOR EACH ROW EXECUTE FUNCTION reject_email_history_mutation();

CREATE TRIGGER email_consent_revocations_no_mutation
BEFORE UPDATE OR DELETE ON email_consent_revocations
FOR EACH ROW EXECUTE FUNCTION reject_email_history_mutation();

CREATE TRIGGER email_suppression_records_no_mutation
BEFORE UPDATE OR DELETE ON email_suppression_records
FOR EACH ROW EXECUTE FUNCTION reject_email_history_mutation();

CREATE TRIGGER email_draft_events_no_mutation
BEFORE UPDATE OR DELETE ON email_draft_events
FOR EACH ROW EXECUTE FUNCTION reject_email_history_mutation();

CREATE TRIGGER email_consent_records_no_truncate
BEFORE TRUNCATE ON email_consent_records
FOR EACH STATEMENT EXECUTE FUNCTION reject_crm_truncate();

CREATE TRIGGER email_consent_revocations_no_truncate
BEFORE TRUNCATE ON email_consent_revocations
FOR EACH STATEMENT EXECUTE FUNCTION reject_crm_truncate();

CREATE TRIGGER email_suppression_records_no_truncate
BEFORE TRUNCATE ON email_suppression_records
FOR EACH STATEMENT EXECUTE FUNCTION reject_crm_truncate();

CREATE TRIGGER email_draft_events_no_truncate
BEFORE TRUNCATE ON email_draft_events
FOR EACH STATEMENT EXECUTE FUNCTION reject_crm_truncate();
