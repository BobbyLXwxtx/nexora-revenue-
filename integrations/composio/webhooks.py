"""Composio webhook verification and data-minimized event parsing."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any


class ComposioWebhookVerificationError(ValueError):
    """Raised when a Composio webhook cannot be authenticated or parsed."""


@dataclass(frozen=True, slots=True)
class VerifiedComposioEvent:
    webhook_id: str
    event_type: str
    payload_sha256: str
    webhook_version: str
    delivery_attempt: int | None
    toolkit_slug: str | None
    trigger_slug: str | None
    connected_account_id: str | None
    redacted_metadata: dict[str, Any]


def verify_composio_webhook(
    *,
    raw_body: bytes,
    webhook_id: str,
    webhook_timestamp: str,
    webhook_signature: str,
    secret: str,
    webhook_version: str = "unknown",
    delivery_attempt: str | None = None,
    tolerance_seconds: int = 300,
    now_seconds: int | None = None,
) -> VerifiedComposioEvent:
    """Verify HMAC-SHA256 over id.timestamp.raw_body using constant-time comparison."""
    if not all((raw_body, webhook_id, webhook_timestamp, webhook_signature, secret)):
        raise ComposioWebhookVerificationError("composio_webhook_headers_or_secret_missing")
    if len(webhook_id) > 240:
        raise ComposioWebhookVerificationError("composio_webhook_id_too_long")
    if tolerance_seconds <= 0:
        raise ValueError("composio_webhook_tolerance_must_be_positive")

    try:
        timestamp = int(webhook_timestamp)
    except (TypeError, ValueError):
        raise ComposioWebhookVerificationError("composio_webhook_timestamp_invalid") from None
    current = int(time.time()) if now_seconds is None else int(now_seconds)
    if abs(current - timestamp) > tolerance_seconds:
        raise ComposioWebhookVerificationError("composio_webhook_timestamp_outside_tolerance")

    signature_parts = webhook_signature.split(",", 1)
    if len(signature_parts) == 2:
        signature_version, encoded_signature = signature_parts
        if signature_version.strip() != "v1":
            raise ComposioWebhookVerificationError("composio_webhook_signature_version_invalid")
    else:
        encoded_signature = signature_parts[0]
    encoded_signature = encoded_signature.strip()
    try:
        supplied_digest = base64.b64decode(encoded_signature, validate=True)
    except (ValueError, TypeError):
        raise ComposioWebhookVerificationError("composio_webhook_signature_invalid") from None

    signing_input = webhook_id.encode("utf-8") + b"." + webhook_timestamp.encode("ascii") + b"." + raw_body
    expected_digest = hmac.new(
        secret.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    if not hmac.compare_digest(supplied_digest, expected_digest):
        raise ComposioWebhookVerificationError("composio_webhook_signature_invalid")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ComposioWebhookVerificationError("composio_webhook_json_invalid") from None
    if not isinstance(payload, dict):
        raise ComposioWebhookVerificationError("composio_webhook_object_required")
    if payload.get("id") != webhook_id:
        raise ComposioWebhookVerificationError("composio_webhook_id_mismatch")

    event_type = payload.get("type")
    if not isinstance(event_type, str) or not event_type:
        raise ComposioWebhookVerificationError("composio_webhook_event_type_missing")
    if len(event_type) > 160:
        raise ComposioWebhookVerificationError("composio_webhook_event_type_too_long")

    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}

    def first_string(*values: Any) -> str | None:
        for value in values:
            if isinstance(value, str) and value:
                return value[:240]
        return None

    connected_account = data.get("connected_account")
    if not isinstance(connected_account, dict):
        connected_account = data.get("connectedAccount")
    if not isinstance(connected_account, dict):
        connected_account = {}

    toolkit_slug = first_string(
        metadata.get("toolkit_slug"), metadata.get("toolkit"),
        data.get("toolkit_slug"), data.get("toolkit"),
    )
    trigger_slug = first_string(
        metadata.get("trigger_slug"), data.get("trigger_slug"),
    )
    connected_account_id = first_string(
        data.get("connected_account_id"),
        data.get("connectedAccountId"),
        connected_account.get("id"),
        connected_account.get("connected_account_id"),
    )

    try:
        attempt = int(delivery_attempt) if delivery_attempt is not None else None
    except (ValueError, TypeError):
        attempt = None
    if attempt is not None and not 1 <= attempt <= 4:
        attempt = None

    safe_metadata = {
        key: value
        for key, value in {
            "trigger_slug": trigger_slug,
            "toolkit_slug": toolkit_slug,
            "connected_account_id": connected_account_id,
            "webhook_version": webhook_version[:40],
        }.items()
        if value is not None
    }

    return VerifiedComposioEvent(
        webhook_id=webhook_id,
        event_type=event_type,
        payload_sha256=hashlib.sha256(raw_body).hexdigest(),
        webhook_version=webhook_version[:40] or "unknown",
        delivery_attempt=attempt,
        toolkit_slug=toolkit_slug,
        trigger_slug=trigger_slug,
        connected_account_id=connected_account_id,
        redacted_metadata=safe_metadata,
    )
