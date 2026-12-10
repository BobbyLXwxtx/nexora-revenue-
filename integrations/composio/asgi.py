"""Signed Composio webhook ingress; queue only redacted event metadata."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from integrations.composio.webhooks import (
    ComposioWebhookVerificationError,
    VerifiedComposioEvent,
    verify_composio_webhook,
)


class ComposioWebhookIdReuseError(ValueError):
    """A stable webhook ID was reused for a different signed event."""


class ComposioWebhookDisabledASGI:
    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        await _respond(send, 503, {"error": "composio_webhook_disabled"})


class ComposioWebhookASGI:
    def __init__(
        self,
        *,
        secret: str,
        database_url: str,
        connection_factory: Callable[..., Any] | None = None,
        max_body_bytes: int = 262_144,
        tolerance_seconds: int = 300,
    ) -> None:
        if not secret:
            raise ValueError("composio_webhook_secret_required")
        if not database_url:
            raise ValueError("composio_webhook_database_url_required")
        if not 1 <= max_body_bytes <= 1_048_576:
            raise ValueError("composio_webhook_body_limit_invalid")
        self._secret = secret
        self._database_url = database_url
        self._connection_factory = connection_factory
        self._max_body_bytes = max_body_bytes
        self._tolerance = tolerance_seconds

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        if scope.get("path") != "/webhooks/composio":
            await _respond(send, 404, {"error": "not_found"})
            return
        if scope.get("method") != "POST":
            await _respond(send, 405, {"error": "method_not_allowed"})
            return

        headers = scope.get("headers", [])
        def header_values(name: bytes) -> list[bytes]:
            return [value for key, value in headers if key.lower() == name]

        content_types = header_values(b"content-type")
        if (
            len(content_types) != 1
            or content_types[0].split(b";", 1)[0].strip().lower() != b"application/json"
        ):
            await _respond(send, 415, {"error": "unsupported_media_type"})
            return

        body = await self._read_body(receive)
        if body is None:
            await _respond(send, 413, {"error": "payload_too_large"})
            return

        required_headers = {
            "webhook-id": header_values(b"webhook-id"),
            "webhook-timestamp": header_values(b"webhook-timestamp"),
            "webhook-signature": header_values(b"webhook-signature"),
        }
        if any(len(values) != 1 for values in required_headers.values()):
            await _respond(send, 401, {"error": "webhook_authentication_required"})
            return

        try:
            event = verify_composio_webhook(
                raw_body=body,
                webhook_id=required_headers["webhook-id"][0].decode("ascii"),
                webhook_timestamp=required_headers["webhook-timestamp"][0].decode("ascii"),
                webhook_signature=required_headers["webhook-signature"][0].decode("ascii"),
                secret=self._secret,
                webhook_version=(
                    header_values(b"x-composio-webhook-version")[0].decode("ascii")
                    if len(header_values(b"x-composio-webhook-version")) == 1
                    else "unknown"
                ),
                delivery_attempt=(
                    header_values(b"x-composio-delivery-attempt")[0].decode("ascii")
                    if len(header_values(b"x-composio-delivery-attempt")) == 1
                    else None
                ),
                tolerance_seconds=self._tolerance,
            )
        except (ComposioWebhookVerificationError, UnicodeDecodeError):
            await _respond(send, 401, {"error": "webhook_authentication_failed"})
            return

        try:
            result = await asyncio.to_thread(self._persist_event, event)
        except ComposioWebhookIdReuseError:
            await _respond(send, 409, {"error": "webhook_id_payload_conflict"})
            return
        except Exception:
            # 5xx intentionally asks Composio to redeliver; webhook-id deduplicates retries.
            await _respond(send, 503, {"error": "webhook_queue_unavailable"})
            return

        await _respond(send, 200, {"status": "accepted", "duplicate": result})

    async def _read_body(self, receive) -> bytes | None:
        chunks: list[bytes] = []
        size = 0
        while True:
            message = await receive()
            if message.get("type") != "http.request":
                return None
            chunk = message.get("body", b"")
            if not isinstance(chunk, bytes):
                return None
            size += len(chunk)
            if size > self._max_body_bytes:
                return None
            chunks.append(chunk)
            if not message.get("more_body", False):
                return b"".join(chunks)

    def _connect(self):
        if self._connection_factory is not None:
            return self._connection_factory(self._database_url)
        import psycopg
        return psycopg.connect(
            self._database_url,
            connect_timeout=1,
            options="-c statement_timeout=800 -c lock_timeout=300",
        )

    def _persist_event(self, event: VerifiedComposioEvent) -> bool:
        from psycopg.types.json import Jsonb
        from control_plane.postgres_audit import PostgresAuditSink

        with self._connect() as connection:
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO composio_webhook_events
                            (webhook_id, event_type, payload_sha256, webhook_version,
                             toolkit_slug, trigger_slug, connected_account_id,
                             delivery_attempt, redacted_metadata)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (webhook_id) DO NOTHING
                        RETURNING webhook_id
                        """,
                        (
                            event.webhook_id,
                            event.event_type,
                            event.payload_sha256,
                            event.webhook_version,
                            event.toolkit_slug,
                            event.trigger_slug,
                            event.connected_account_id,
                            event.delivery_attempt,
                            Jsonb(event.redacted_metadata),
                        ),
                    )
                    inserted = cursor.fetchone()
                    if inserted is None:
                        cursor.execute(
                            """
                            SELECT payload_sha256, event_type
                              FROM composio_webhook_events
                             WHERE webhook_id = %s
                            """,
                            (event.webhook_id,),
                        )
                        existing = cursor.fetchone()
                        if existing is None:
                            raise RuntimeError("composio_webhook_duplicate_lookup_failed")
                        if existing[0].strip() != event.payload_sha256 or existing[1] != event.event_type:
                            raise ComposioWebhookIdReuseError(
                                "composio_webhook_id_reused_with_different_payload"
                            )
                        return True

                    audit_id = uuid4()
                    PostgresAuditSink(
                        connection, source_system="composio-webhook-ingress"
                    ).append(
                        event_id=str(audit_id),
                        event_type="composio.webhook.received",
                        actor_id="composio",
                        payload={
                            "webhook_id": event.webhook_id,
                            "event_type": event.event_type,
                            "payload_sha256": event.payload_sha256,
                            "metadata": event.redacted_metadata,
                        },
                    )
                    cursor.execute(
                        """
                        INSERT INTO activity_log
                            (activity_id, audit_event_id, idempotency_key, source_system,
                             actor_type, actor_id, event_type, correlation_id, summary, metadata)
                        VALUES (%s, %s, %s, 'composio', 'composio', 'composio',
                                'composio.webhook.received', %s,
                                'Verified Composio event queued', %s)
                        """,
                        (
                            uuid4(),
                            audit_id,
                            event.webhook_id,
                            event.webhook_id,
                            Jsonb({
                                "event_type": event.event_type,
                                "payload_sha256": event.payload_sha256,
                                **event.redacted_metadata,
                            }),
                        ),
                    )
                    return False


async def _respond(send, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"cache-control", b"no-store"),
                (b"x-content-type-options", b"nosniff"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
