-- Trusted authority registry and approval-time authority validation.
-- Grants/revocations are append-only; authority is evaluated at the decision timestamp.
ALTER TABLE approval_decisions
    ADD COLUMN authority_grant_id UUID;

CREATE TABLE governance_authority_grants (
    authority_grant_id UUID PRIMARY KEY,
    principal_id TEXT NOT NULL,
    authority_key TEXT NOT NULL,
    scope_key TEXT NOT NULL,
    granted_by TEXT NOT NULL,
    independently_approved_by TEXT NOT NULL,
    valid_from TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (granted_by <> independently_approved_by),
    CHECK (principal_id <> granted_by),
    CHECK (expires_at IS NULL OR expires_at > valid_from)
);

CREATE TABLE governance_authority_revocations (
    revocation_id UUID PRIMARY KEY,
    authority_grant_id UUID NOT NULL UNIQUE
        REFERENCES governance_authority_grants(authority_grant_id),
    revoked_by TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    revoked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION reject_authority_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only; issue a new grant or revocation event', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER authority_grants_no_update_delete
BEFORE UPDATE OR DELETE ON governance_authority_grants
FOR EACH ROW EXECUTE FUNCTION reject_authority_mutation();

CREATE TRIGGER authority_revocations_no_update_delete
BEFORE UPDATE OR DELETE ON governance_authority_revocations
FOR EACH ROW EXECUTE FUNCTION reject_authority_mutation();

CREATE OR REPLACE FUNCTION validate_approval_authority() RETURNS trigger AS $$
DECLARE
    grant_row governance_authority_grants%ROWTYPE;
    v_revoked_at TIMESTAMPTZ;
BEGIN
    IF NEW.authority_grant_id IS NULL THEN
        RAISE EXCEPTION 'trusted_authority_grant_required';
    END IF;

    SELECT * INTO STRICT grant_row
      FROM governance_authority_grants
     WHERE authority_grant_id = NEW.authority_grant_id;

    IF grant_row.principal_id <> NEW.decided_by THEN
        RAISE EXCEPTION 'approver_identity_does_not_match_grant';
    END IF;
    IF grant_row.scope_key <> NEW.subject_type
       AND grant_row.scope_key <> '*' THEN
        RAISE EXCEPTION 'approval_scope_not_authorized';
    END IF;
    IF grant_row.valid_from > NEW.decided_at
       OR (grant_row.expires_at IS NOT NULL AND grant_row.expires_at <= NEW.decided_at) THEN
        RAISE EXCEPTION 'authority_not_valid_at_decision_time';
    END IF;

    SELECT revocation.revoked_at INTO v_revoked_at
      FROM governance_authority_revocations AS revocation
     WHERE revocation.authority_grant_id = NEW.authority_grant_id;
    IF v_revoked_at IS NOT NULL AND v_revoked_at <= NEW.decided_at THEN
        RAISE EXCEPTION 'authority_revoked_at_decision_time';
    END IF;
    IF NEW.requested_by = NEW.decided_by THEN
        RAISE EXCEPTION 'self_approval_forbidden';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER approval_authority_validate
BEFORE INSERT ON approval_decisions
FOR EACH ROW EXECUTE FUNCTION validate_approval_authority();

CREATE INDEX idx_authority_grants_principal_scope
    ON governance_authority_grants (principal_id, scope_key, valid_from DESC);
