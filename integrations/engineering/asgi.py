"""Minimal ASGI endpoint for authenticated, sanitized GitHub engineering webhooks."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from typing import Any

from integrations.engineering.github_webhooks import (
    GitHubWebhookVerifier,
    PostgresGitHubReceiptRepository,
    ReceiptConflict,
    WebhookRejected,
    parse_signed_github_event,
)

ASGISend = Callable[[dict[str, object]], Awaitable[None]]
ASGIReceive = Callable[[], Awaitable[dict[str, object]]]
ReceiptFactory = Callable[[], AbstractContextManager[PostgresGitHubReceiptRepository]]


class GitHubWebhookDisabledASGI:
    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        await _respond(send, 503, {"error": "engineering_webhook_disabled"})


class GitHubEngineeringWebhookASGI:
    def __init__(
        self,
        *,
        secret: str,
        repository_full_name: str,
        receipt_factory: ReceiptFactory,
        path: str = "/webhooks/engineering/github",
        max_body_bytes: int = 65_536,
    ) -> None:
        if not path.startswith("/") or max_body_bytes < 1:
            raise ValueError("github_webhook_path_and_body_limit_invalid")
        if not repository_full_name or "/" not in repository_full_name:
            raise ValueError("github_repository_allowlist_required")
        self._verifier = GitHubWebhookVerifier(secret)
        self._repository = repository_full_name
        self._receipt_factory = receipt_factory
        self._path = path
        self._max_body_bytes = min(max_body_bytes, 65_536)

    async def __call__(
        self, scope: dict[str, object], receive: ASGIReceive, send: ASGISend
    ) -> None:
        if scope.get("type") != "http":
            return
        if scope.get("path") != self._path:
            await _respond(send, 404, {"error": "not_found"})
            return
        if scope.get("method") != "POST":
            await _respond(send, 405, {"error": "method_not_allowed"})
            return
        if scope.get("query_string", b""):
            await _respond(send, 400, {"error": "query_not_allowed"})
            return

        headers = scope.get("headers", [])
        names = (
            b"content-type",
            b"x-hub-signature-256",
            b"x-github-delivery",
            b"x-github-event",
        )
        values: dict[bytes, list[bytes]] = {
            name: [value for key, value in headers if key.lower() == name]
            for name in names
        }
        if any(len(values[name]) != 1 for name in names):
            await _respond(send, 400, {"error": "webhook_headers_invalid"})
            return
        content_type = values[b"content-type"][0].split(b";", 1)[0].strip().lower()
        if content_type != b"application/json":
            await _respond(send, 415, {"error": "unsupported_media_type"})
            return
        signature = values[b"x-hub-signature-256"][0].decode("ascii", errors="ignore")
        delivery_id = values[b"x-github-delivery"][0].decode("ascii", errors="ignore")
        event_name = values[b"x-github-event"][0].decode("ascii", errors="ignore")
        body = await self._read_body(receive)
        if body is None:
            await _respond(send, 413, {"error": "payload_too_large_or_invalid"})
            return

        status, payload = await asyncio.to_thread(
            self._dispatch, body, signature, delivery_id, event_name
        )
        await _respond(send, status, payload)

    def _dispatch(
        self, body: bytes, signature: str, delivery_id: str, event_name: str
    ) -> tuple[int, dict[str, object]]:
        try:
            event = parse_signed_github_event(
                raw_body=body,
                signature=signature,
                delivery_id=delivery_id,
                provider_event=event_name,
                verifier=self._verifier,
                expected_repository=self._repository,
            )
            with self._receipt_factory() as repository:
                inserted = repository.record(event=event, raw_body=body)
            return 202, {
                "status": "accepted" if inserted else "duplicate",
                "delivery_id": delivery_id,
            }
        except ReceiptConflict:
            return 409, {"error": "delivery_id_conflict"}
        except WebhookRejected as exc:
            reason = str(exc)
            if reason == "github_signature_invalid":
                return 401, {"error": "unauthorized"}
            if reason == "github_repository_not_allowlisted":
                return 403, {"error": "repository_not_allowed"}
            return 400, {"error": "webhook_rejected", "reason": reason}
        except PermissionError:
            return 503, {"error": "event_ingress_identity_unavailable"}
        except Exception:
            return 503, {"error": "event_ingress_unavailable"}

    async def _read_body(self, receive: ASGIReceive) -> bytes | None:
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


async def _respond(
    send: ASGISend, status: int, payload: dict[str, object]
) -> None:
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
