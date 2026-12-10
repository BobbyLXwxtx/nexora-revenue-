-- Verified Composio webhook event inbox.
-- Webhook ingress acknowledges quickly and queues only redacted metadata; a bounded
-- worker processes events separately. webhook-id is stable across Composio retries.

CREATE TABLE composio_webhook_events (
    webhook_id TEXT PRIMARY KEY CHECK (length(webhook_id) BETWEEN 1 AND 240),
    event_type TEXT NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    webhook_version TEXT NOT NULL DEFAULT 'unknown',
    toolkit_slug TEXT,
    trigger_slug TEXT,
    connected_account_id TEXT,
    delivery_attempt SMALLINT CHECK (
        delivery_attempt IS NULL OR delivery_attempt BETWEEN 1 AND 4
    ),
    status TEXT NOT NULL DEFAULT 'received' CHECK (
        status IN ('received', 'processing', 'processed', 'failed', 'needs_review')
    ),
    redacted_metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(redacted_metadata) = 'object'),
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at TIMESTAMPTZ,
    last_error_code TEXT
);

CREATE INDEX composio_webhook_queue_idx
    ON composio_webhook_events (status, received_at)
    WHERE status IN ('received', 'failed');
CREATE INDEX composio_webhook_connection_idx
    ON composio_webhook_events (connected_account_id, received_at DESC);
CREATE INDEX composio_webhook_trigger_idx
    ON composio_webhook_events (trigger_slug, received_at DESC);

COMMENT ON TABLE composio_webhook_events IS
    'Verified Composio webhook inbox; stores redacted metadata only, not raw request payloads, provider tokens, or personal message bodies.';
COMMENT ON COLUMN composio_webhook_events.webhook_id IS
    'Composio webhook-id header, stable across delivery retries and used as the idempotency key.';
