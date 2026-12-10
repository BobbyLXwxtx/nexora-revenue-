from __future__ import annotations

import base64
import hashlib
import hmac
import json

import pytest

from integrations.composio.webhooks import (
    ComposioWebhookVerificationError,
    verify_composio_webhook,
)


def signed_event(secret: str, webhook_id: str, timestamp: str, payload: dict):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    signing_input = webhook_id.encode() + b"." + timestamp.encode() + b"." + raw
    digest = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    signature = "v1," + base64.b64encode(digest).decode()
    return raw, signature


def test_composio_webhook_signature_and_redaction() -> None:
    secret = "test-webhook-secret"
    webhook_id = "msg_123"
    timestamp = "1800000000"
    payload = {
        "id": webhook_id,
        "type": "composio.trigger.message",
        "data": {"message": "PRIVATE EMAIL BODY", "connected_account_id": "ca_123"},
        "metadata": {"toolkit_slug": "gmail", "trigger_slug": "GMAIL_NEW_MESSAGE"},
        "timestamp": "2027-01-15T00:00:00Z",
    }
    raw, signature = signed_event(secret, webhook_id, timestamp, payload)

    event = verify_composio_webhook(
        raw_body=raw,
        webhook_id=webhook_id,
        webhook_timestamp=timestamp,
        webhook_signature=signature,
        secret=secret,
        webhook_version="V3",
        delivery_attempt="1",
        now_seconds=1_800_000_000,
    )

    assert event.webhook_id == webhook_id
    assert event.event_type == "composio.trigger.message"
    assert event.toolkit_slug == "gmail"
    assert event.trigger_slug == "GMAIL_NEW_MESSAGE"
    assert event.connected_account_id == "ca_123"
    assert "PRIVATE EMAIL BODY" not in json.dumps(event.redacted_metadata)


def test_composio_webhook_rejects_wrong_secret_and_stale_timestamp() -> None:
    raw, signature = signed_event(
        "right-secret",
        "msg_456",
        "1800000000",
        {"id": "msg_456", "type": "composio.trigger.message"},
    )
    with pytest.raises(ComposioWebhookVerificationError, match="signature_invalid"):
        verify_composio_webhook(
            raw_body=raw,
            webhook_id="msg_456",
            webhook_timestamp="1800000000",
            webhook_signature=signature,
            secret="wrong-secret",
            now_seconds=1_800_000_000,
        )

    with pytest.raises(ComposioWebhookVerificationError, match="outside_tolerance"):
        verify_composio_webhook(
            raw_body=raw,
            webhook_id="msg_456",
            webhook_timestamp="1800000000",
            webhook_signature=signature,
            secret="right-secret",
            now_seconds=1_800_000_301,
        )


def test_composio_webhook_rejects_reused_id_with_mismatched_body() -> None:
    raw, signature = signed_event(
        "right-secret", "msg_789", "1800000000",
        {"id": "some-other-id", "type": "composio.trigger.message"}
    )
    with pytest.raises(ComposioWebhookVerificationError, match="id_mismatch"):
        verify_composio_webhook(
            raw_body=raw,
            webhook_id="msg_789",
            webhook_timestamp="1800000000",
            webhook_signature=signature,
            secret="right-secret",
            now_seconds=1_800_000_000,
        )



def test_composio_webhook_accepts_signature_without_version_prefix() -> None:
    secret = "test-webhook-secret"
    webhook_id = "msg_unprefixed"
    timestamp = "1800000000"
    raw, signature = signed_event(
        secret,
        webhook_id,
        timestamp,
        {"id": webhook_id, "type": "composio.trigger.message"},
    )
    event = verify_composio_webhook(
        raw_body=raw,
        webhook_id=webhook_id,
        webhook_timestamp=timestamp,
        webhook_signature=signature.removeprefix("v1,"),
        secret=secret,
        now_seconds=1_800_000_000,
    )
    assert event.webhook_id == webhook_id


def test_composio_webhook_rejects_overlong_identifier() -> None:
    webhook_id = "x" * 241
    raw, signature = signed_event(
        "secret",
        webhook_id,
        "1800000000",
        {"id": webhook_id, "type": "composio.trigger.message"},
    )
    with pytest.raises(ComposioWebhookVerificationError, match="id_too_long"):
        verify_composio_webhook(
            raw_body=raw,
            webhook_id=webhook_id,
            webhook_timestamp="1800000000",
            webhook_signature=signature,
            secret="secret",
            now_seconds=1_800_000_000,
        )
