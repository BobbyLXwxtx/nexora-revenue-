-- One-time normalization of authenticated provider receipts into safe review tasks.
-- This records no executable decision and never infers a release/merge approval.
CREATE TABLE engineering_external_receipt_events (
    event_id UUID PRIMARY KEY,
    receipt_id UUID NOT NULL UNIQUE
        REFERENCES engineering_external_event_receipts(receipt_id),
    from_state TEXT NOT NULL CHECK (from_state = 'new'),
    to_state TEXT NOT NULL CHECK (to_state = 'normalized'),
    actor_id TEXT NOT NULL CHECK (actor_id = 'system:engineering-event-normalizer'),
    evidence_ref TEXT NOT NULL,
    policy_version_id UUID NOT NULL REFERENCES policy_versions(policy_version_id),
    artifact_digest CHAR(64) NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX engineering_external_receipt_events_policy_idx
    ON engineering_external_receipt_events (policy_version_id, created_at DESC);

CREATE OR REPLACE FUNCTION validate_external_receipt_normalization() RETURNS trigger AS $$
DECLARE
    receipt engineering_external_event_receipts%ROWTYPE;
BEGIN
    SELECT * INTO STRICT receipt
      FROM engineering_external_event_receipts
     WHERE receipt_id = NEW.receipt_id;

    IF NEW.from_state <> 'new' OR NEW.to_state <> 'normalized' THEN
        RAISE EXCEPTION 'invalid_external_receipt_normalization_state';
    END IF;
    IF NEW.evidence_ref <> receipt.source_ref
       OR NEW.artifact_digest <> receipt.payload_sha256 THEN
        RAISE EXCEPTION 'external_receipt_normalization_provenance_mismatch';
    END IF;
    IF NOT EXISTS (
        SELECT 1
          FROM policy_version_activations AS activation
          JOIN policy_versions AS version
            ON version.policy_version_id = activation.policy_version_id
          JOIN policy_artifacts AS artifact
            ON artifact.artifact_id = version.artifact_id
         WHERE activation.activation_id = (
               SELECT latest.activation_id
                 FROM policy_version_activations AS latest
                 JOIN policy_versions AS latest_version
                   ON latest_version.policy_version_id = latest.policy_version_id
                 JOIN policy_artifacts AS latest_artifact
                   ON latest_artifact.artifact_id = latest_version.artifact_id
                WHERE latest.effective_at <= NEW.created_at
                  AND latest_artifact.artifact_type = 'engineering_policy'
                  AND latest_artifact.artifact_key = 'NEXORA-ENGINEERING-EXECUTION'
                ORDER BY latest.effective_at DESC, latest.created_at DESC
                LIMIT 1
         )
           AND activation.policy_version_id = NEW.policy_version_id
           AND artifact.artifact_type = 'engineering_policy'
           AND artifact.artifact_key = 'NEXORA-ENGINEERING-EXECUTION'
           AND (version.expires_at IS NULL OR version.expires_at > NEW.created_at)
    ) THEN
        RAISE EXCEPTION 'external_receipt_normalization_requires_active_policy';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER external_receipt_normalization_guard
BEFORE INSERT ON engineering_external_receipt_events
FOR EACH ROW EXECUTE FUNCTION validate_external_receipt_normalization();

CREATE TRIGGER engineering_external_receipt_events_no_update_delete
BEFORE UPDATE OR DELETE ON engineering_external_receipt_events
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER engineering_external_receipt_events_no_truncate
BEFORE TRUNCATE ON engineering_external_receipt_events
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

GRANT SELECT ON engineering_external_event_receipts TO nexora_decision_runtime;
GRANT SELECT (policy_version_id, artifact_id, expires_at) ON policy_versions
    TO nexora_decision_runtime;
GRANT SELECT (artifact_id, artifact_type, artifact_key) ON policy_artifacts
    TO nexora_decision_runtime;
GRANT SELECT (activation_id, policy_version_id, effective_at, created_at)
    ON policy_version_activations TO nexora_decision_runtime;
GRANT SELECT, INSERT ON engineering_external_receipt_events TO nexora_decision_runtime;
REVOKE UPDATE, DELETE, TRUNCATE ON engineering_external_receipt_events
    FROM nexora_decision_runtime;
