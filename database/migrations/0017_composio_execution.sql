-- Bind governed execution to Composio while preserving the fail-closed control plane.
-- A running or uncertain remote action is never automatically replayed: reconcile first.

ALTER TABLE execution_requests
    DROP CONSTRAINT IF EXISTS execution_requests_status_check;

ALTER TABLE execution_requests
    ADD CONSTRAINT execution_requests_status_check
    CHECK (status IN (
        'pending', 'needs_approval', 'blocked', 'running', 'simulated',
        'completed', 'failed', 'reconciliation_required'
    ));

ALTER TABLE execution_requests
    ADD COLUMN composio_connection_id UUID REFERENCES composio_connections(composio_connection_id),
    ADD COLUMN composio_tool_slug TEXT,
    ADD COLUMN arguments_sha256 CHAR(64),
    ADD COLUMN attempted_at TIMESTAMPTZ,
    ADD COLUMN completed_at TIMESTAMPTZ,
    ADD COLUMN last_error_code TEXT;

ALTER TABLE execution_results
    ADD COLUMN provider_execution_id TEXT,
    ADD COLUMN provider_http_status SMALLINT,
    ADD COLUMN output_redacted BOOLEAN NOT NULL DEFAULT true;

CREATE INDEX execution_requests_composio_status_idx
    ON execution_requests (status, created_at)
    WHERE composio_connection_id IS NOT NULL;

COMMENT ON COLUMN execution_requests.request_payload IS
    'Persist only redacted/minimal action metadata and references. Do not persist OAuth tokens, raw document content, or unnecessary personal data.';
COMMENT ON COLUMN execution_requests.arguments_sha256 IS
    'Digest of the exact arguments sent to Composio; used to reject idempotency-key reuse with changed arguments.';
COMMENT ON COLUMN execution_requests.status IS
    'running and reconciliation_required fail closed. Never replay a timed-out/uncertain provider action automatically.';
COMMENT ON COLUMN execution_results.result_payload IS
    'Persist a redacted provider result summary and external IDs only; never store provider credentials or unnecessary personal content.';
