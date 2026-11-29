-- Authenticated GitHub webhook receipts. The raw webhook body is never persisted.
CREATE TABLE engineering_external_event_receipts (
    receipt_id UUID PRIMARY KEY,
    delivery_id UUID NOT NULL UNIQUE,
    provider TEXT NOT NULL CHECK (provider = 'github'),
    repository_full_name TEXT NOT NULL,
    provider_event TEXT NOT NULL,
    provider_action TEXT NOT NULL,
    engineering_event_type TEXT NOT NULL CHECK (
        engineering_event_type IN (
            'engineering.story.created',
            'engineering.implementation.started',
            'engineering.pr.created',
            'engineering.code.reviewed',
            'engineering.test.completed',
            'engineering.build.completed'
        )
    ),
    object_kind TEXT NOT NULL CHECK (
        object_kind IN ('ref', 'issue', 'pull_request', 'review', 'check_run', 'workflow_run')
    ),
    object_number BIGINT CHECK (object_number IS NULL OR object_number > 0),
    source_ref TEXT NOT NULL,
    commit_sha TEXT CHECK (
        commit_sha IS NULL OR commit_sha ~ '^(?:[0-9a-f]{40}|[0-9a-f]{64})$'
    ),
    outcome TEXT,
    payload_sha256 CHAR(64) NOT NULL UNIQUE CHECK (payload_sha256 ~ '^[0-9a-f]{64}
    sanitized_payload JSONB NOT NULL CHECK (jsonb_typeof(sanitized_payload) = 'object'),
    received_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX engineering_external_receipts_created_idx
    ON engineering_external_event_receipts (received_at ASC, receipt_id);

CREATE TRIGGER engineering_external_receipts_no_update_delete
BEFORE UPDATE OR DELETE ON engineering_external_event_receipts
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER engineering_external_receipts_no_truncate
BEFORE TRUNCATE ON engineering_external_event_receipts
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

DO $ingress_role$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_event_ingress') THEN
        CREATE ROLE nexora_event_ingress NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
END
$ingress_role$;

ALTER ROLE nexora_event_ingress NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
DO $ingress_connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO nexora_event_ingress',
        current_database()
    );
END
$ingress_connect$;
GRANT USAGE ON SCHEMA public TO nexora_event_ingress;
GRANT SELECT, INSERT ON engineering_external_event_receipts TO nexora_event_ingress;
GRANT SELECT, INSERT ON audit_events TO nexora_event_ingress;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq TO nexora_event_ingress;
REVOKE UPDATE, DELETE, TRUNCATE ON engineering_external_event_receipts, audit_events
    FROM nexora_event_ingress;
REVOKE CREATE ON SCHEMA public FROM nexora_event_ingress;
),
    sanitized_payload JSONB NOT NULL CHECK (jsonb_typeof(sanitized_payload) = 'object'),
    received_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX engineering_external_receipts_created_idx
    ON engineering_external_event_receipts (received_at ASC, receipt_id);

CREATE TRIGGER engineering_external_receipts_no_update_delete
BEFORE UPDATE OR DELETE ON engineering_external_event_receipts
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER engineering_external_receipts_no_truncate
BEFORE TRUNCATE ON engineering_external_event_receipts
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

DO $ingress_role$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_event_ingress') THEN
        CREATE ROLE nexora_event_ingress NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
END
$ingress_role$;

ALTER ROLE nexora_event_ingress NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
DO $ingress_connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO nexora_event_ingress',
        current_database()
    );
END
$ingress_connect$;
GRANT USAGE ON SCHEMA public TO nexora_event_ingress;
GRANT SELECT, INSERT ON engineering_external_event_receipts TO nexora_event_ingress;
GRANT SELECT, INSERT ON audit_events TO nexora_event_ingress;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq TO nexora_event_ingress;
REVOKE UPDATE, DELETE, TRUNCATE ON engineering_external_event_receipts, audit_events
    FROM nexora_event_ingress;
REVOKE CREATE ON SCHEMA public FROM nexora_event_ingress;
