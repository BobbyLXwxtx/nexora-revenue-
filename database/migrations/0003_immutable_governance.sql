-- NEXORA immutable governance boundary.
-- Policy versions are append-only. Approved content is never edited in place.
-- An amendment is a new version plus a separately recorded approval/publication.
BEGIN;

CREATE OR REPLACE FUNCTION reject_governance_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is immutable; submit a governed amendment', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS policy_artifacts_no_update_delete ON policy_artifacts;
CREATE TRIGGER policy_artifacts_no_update_delete
BEFORE UPDATE OR DELETE ON policy_artifacts
FOR EACH ROW EXECUTE FUNCTION reject_governance_mutation();

-- A version row records immutable content, not mutable lifecycle state.
-- Publication is represented by a separate append-only activation record.
ALTER TABLE policy_versions
    DROP CONSTRAINT IF EXISTS policy_versions_status_check;
ALTER TABLE policy_versions
    ADD CONSTRAINT policy_versions_status_check
    CHECK (status IN ('draft', 'in_review'));

CREATE TABLE governance_change_proposals (
    proposal_id UUID PRIMARY KEY,
    artifact_id UUID NOT NULL REFERENCES policy_artifacts(artifact_id),
    proposed_version_id UUID NOT NULL UNIQUE REFERENCES policy_versions(policy_version_id),
    prior_version_id UUID REFERENCES policy_versions(policy_version_id),
    requested_by TEXT NOT NULL,
    rationale TEXT NOT NULL CHECK (length(trim(rationale)) > 0),
    impact_assessment JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (prior_version_id IS NULL OR prior_version_id <> proposed_version_id)
);

CREATE TABLE policy_version_activations (
    activation_id UUID PRIMARY KEY,
    proposal_id UUID NOT NULL UNIQUE REFERENCES governance_change_proposals(proposal_id),
    policy_version_id UUID NOT NULL UNIQUE REFERENCES policy_versions(policy_version_id),
    approval_id UUID NOT NULL UNIQUE REFERENCES approval_decisions(approval_id),
    activated_by TEXT NOT NULL,
    effective_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION validate_policy_activation() RETURNS trigger AS $$
DECLARE
    proposal governance_change_proposals%ROWTYPE;
    approval approval_decisions%ROWTYPE;
    version_row policy_versions%ROWTYPE;
BEGIN
    SELECT * INTO STRICT proposal
      FROM governance_change_proposals WHERE proposal_id = NEW.proposal_id;
    SELECT * INTO STRICT approval
      FROM approval_decisions WHERE approval_id = NEW.approval_id;
    SELECT * INTO STRICT version_row
      FROM policy_versions WHERE policy_version_id = NEW.policy_version_id;

    IF proposal.proposed_version_id <> NEW.policy_version_id THEN
        RAISE EXCEPTION 'activation_version_mismatch';
    END IF;
    IF approval.subject_type <> 'governance_change'
       OR approval.subject_id <> proposal.proposal_id::text
       OR approval.decision <> 'approved' THEN
        RAISE EXCEPTION 'valid_governance_approval_required';
    END IF;
    IF approval.requested_by <> proposal.requested_by
       OR approval.decided_by = proposal.requested_by
       OR NEW.activated_by <> approval.decided_by THEN
        RAISE EXCEPTION 'independent_approver_required';
    END IF;
    IF version_row.artifact_id <> proposal.artifact_id
       OR version_row.status NOT IN ('draft', 'in_review') THEN
        RAISE EXCEPTION 'invalid_policy_version_for_activation';
    END IF;
    IF version_row.effective_at IS NOT NULL
       AND NEW.effective_at < version_row.effective_at THEN
        RAISE EXCEPTION 'activation_before_version_effective_date';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER policy_activation_validate
BEFORE INSERT ON policy_version_activations
FOR EACH ROW EXECUTE FUNCTION validate_policy_activation();

CREATE TRIGGER governance_change_proposals_no_update_delete
BEFORE UPDATE OR DELETE ON governance_change_proposals
FOR EACH ROW EXECUTE FUNCTION reject_governance_mutation();

CREATE TRIGGER policy_version_activations_no_update_delete
BEFORE UPDATE OR DELETE ON policy_version_activations
FOR EACH ROW EXECUTE FUNCTION reject_governance_mutation();

CREATE INDEX idx_policy_activations_version
    ON policy_version_activations (policy_version_id, effective_at DESC);

COMMIT;
