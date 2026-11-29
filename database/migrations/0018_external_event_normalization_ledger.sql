-- One-time normalization of authenticated provider receipts into human/agent review tasks.
-- This records no executable decision and never infers a release/merge approval.
CREATE TABLE engineering_external_receipt_events (
    event_id UUID PRIMARY KEY,
    receipt_id UUID NOT NULL UNIQUE
        REFERENCES engineering_external_event_receipts(receipt_id),
    from_state TEXT NOT NULL CHECK (from_state = 'new'),
    to_state TEXT NOT NULL CHECK (to_state IN ('normalized', 'rejected')),
    actor_id TEXT NOT NULL,
    evidence_ref TEXT NOT NULL,
    policy_version_id UUID NOT NULL REFERENCES policy_versions(policy_version_id),
    artifact_digest CHAR(64) NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX engineering_external_receipt_events_policy_idx
    ON engineering_external_receipt_events (policy_version_id, created_at DESC);

CREATE TRIGGER engineering_external_receipt_events_no_update_delete
BEFORE UPDATE OR DELETE ON engineering_external_receipt_events
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER engineering_external_receipt_events_no_truncate
BEFORE TRUNCATE ON engineering_external_receipt_events
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

DO $normalizer_connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO nexora_decision_runtime',
        current_database()
    );
END
$normalizer_connect$;

GRANT SELECT ON engineering_external_event_receipts TO nexora_decision_runtime;
GRANT SELECT, INSERT ON engineering_external_receipt_events TO nexora_decision_runtime;
REVOKE UPDATE, DELETE, TRUNCATE ON engineering_external_receipt_events
    FROM nexora_decision_runtime;
