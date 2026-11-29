-- NEXORA control-plane baseline schema.
-- Apply only to a disposable/local development database until reviewed.
BEGIN;

CREATE TABLE policy_artifacts (
    artifact_id UUID PRIMARY KEY,
    artifact_type TEXT NOT NULL,
    artifact_key TEXT NOT NULL UNIQUE,
    owner_id TEXT NOT NULL,
    classification TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE policy_versions (
    policy_version_id UUID PRIMARY KEY,
    artifact_id UUID NOT NULL REFERENCES policy_artifacts(artifact_id),
    version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'in_review', 'approved', 'revoked', 'retired')),
    effective_at TIMESTAMPTZ,
    expires_at TIMESTAMPTZ,
    content JSONB NOT NULL,
    checksum_sha256 CHAR(64) NOT NULL,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (artifact_id, version),
    CHECK (expires_at IS NULL OR effective_at IS NULL OR expires_at > effective_at)
);

CREATE TABLE approval_decisions (
    approval_id UUID PRIMARY KEY,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    decided_by TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
    rationale TEXT NOT NULL,
    policy_version_id UUID REFERENCES policy_versions(policy_version_id),
    decided_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (requested_by <> decided_by)
);

CREATE TABLE workflow_definitions (
    workflow_definition_id UUID PRIMARY KEY,
    workflow_key TEXT NOT NULL,
    version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'approved', 'retired')),
    definition JSONB NOT NULL,
    checksum_sha256 CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workflow_key, version)
);

CREATE TABLE workflow_instances (
    workflow_instance_id UUID PRIMARY KEY,
    workflow_definition_id UUID NOT NULL REFERENCES workflow_definitions(workflow_definition_id),
    current_state TEXT NOT NULL,
    version BIGINT NOT NULL DEFAULT 1 CHECK (version > 0),
    subject_id TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE workflow_transition_events (
    transition_id UUID PRIMARY KEY,
    workflow_instance_id UUID NOT NULL REFERENCES workflow_instances(workflow_instance_id),
    from_state TEXT NOT NULL,
    to_state TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    evidence JSONB NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE execution_requests (
    execution_request_id UUID PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    action_key TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    workflow_instance_id UUID NOT NULL REFERENCES workflow_instances(workflow_instance_id),
    approval_id UUID REFERENCES approval_decisions(approval_id),
    request_payload JSONB NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'blocked', 'simulated', 'completed', 'failed', 'reconciliation_required')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE execution_results (
    execution_result_id UUID PRIMARY KEY,
    execution_request_id UUID NOT NULL UNIQUE REFERENCES execution_requests(execution_request_id),
    adapter_key TEXT NOT NULL,
    result_payload JSONB NOT NULL,
    result_checksum_sha256 CHAR(64) NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE audit_events (
    audit_event_id UUID PRIMARY KEY,
    event_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    source_system TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    payload JSONB NOT NULL,
    previous_hash CHAR(64) NOT NULL,
    event_hash CHAR(64) NOT NULL UNIQUE,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_policy_versions_active ON policy_versions (artifact_id, status, effective_at);
CREATE INDEX idx_approval_subject ON approval_decisions (subject_type, subject_id, decided_at DESC);
CREATE INDEX idx_workflow_subject ON workflow_instances (subject_id, created_at DESC);
CREATE INDEX idx_workflow_transitions_instance ON workflow_transition_events (workflow_instance_id, occurred_at);
CREATE INDEX idx_execution_status ON execution_requests (status, created_at);
CREATE INDEX idx_audit_actor_time ON audit_events (actor_id, occurred_at DESC);

-- Append-only intent for application roles. Database owners/superusers can bypass
-- object-level restrictions; production requires separate ownership and retention controls.
CREATE OR REPLACE FUNCTION reject_audit_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_events_no_update
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW EXECUTE FUNCTION reject_audit_mutation();

COMMIT;
