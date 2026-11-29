"""Authenticated Outlook draft-only API; no send endpoint exists."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from typing import Protocol

from integrations.crm.service import CRMActor
from integrations.microsoft365.drafts import (
    EmailDraftError,
    EmailDraftInProgress,
    EmailDraftReconciliationRequired,
    OutlookDraftService,
)


class ActorResolver(Protocol):
    def resolve(self, authorization: str) -> CRMActor: ...


ASGISend = Callable[[dict[str, object]], Awaitable[None]]
ASGIReceive = Callable[[], Awaitable[dict[str, object]]]


class OutlookDraftASGI:
    def __init__(
        self,
        *,
        actor_resolver: ActorResolver,
        service_factory: Callable[[], AbstractContextManager[OutlookDraftService]],
        max_body_bytes: int = 16_384,
    ) -> None:
        self._actor_resolver = actor_resolver
        self._service_factory = service_factory
        self._max_body_bytes = max_body_bytes

    async def __call__(
        self, scope: dict[str, object], receive: ASGIReceive, send: ASGISend
    ) -> None:
        if scope.get("type") != "http":
            return
        if scope.get("path") != "/crm/email-drafts":
            await self._respond(send, 404, {"error": "not_found"})
            return
        if scope.get("method") != "POST":
            await self._respond(send, 405, {"error": "method_not_allowed"})
            return
        headers = scope.get("headers", [])
        auth = [value for key, value in headers if key.lower() == b"authorization"]
        content_types = [value for key, value in headers if key.lower() == b"content-type"]
        if len(auth) != 1:
            await self._respond(send, 401, {"error": "unauthorized"})
            return
        if (
            len(content_types) != 1
            or content_types[0].split(b";", 1)[0].strip().lower() != b"application/json"
        ):
            await self._respond(send, 415, {"error": "unsupported_media_type"})
            return
        body = await self._read_body(receive)
        if body is None:
            await self._respond(send, 413, {"error": "payload_too_large"})
            return
        authorization = auth[0].decode("ascii", errors="ignore")
        result = await asyncio.to_thread(self._dispatch, authorization, body)
        await self._respond(send, result[0], result[1])

    def _dispatch(self, authorization: str, body: bytes) -> tuple[int, dict[str, object]]:
        try:
            actor = self._actor_resolver.resolve(authorization)
        except PermissionError:
            return 401, {"error": "unauthorized"}
        try:
            payload = self._parse_json(body)
            required = {
                "recipient",
                "purpose",
                "lead_id",
                "template_key",
                "template_version",
                "variables",
                "idempotency_key",
            }
            if set(payload) != required:
                return 400, {"error": "request_fields_invalid"}
            if not all(isinstance(payload[key], str) for key in required - {"variables"}):
                return 400, {"error": "request_field_type_invalid"}
            variables = payload["variables"]
            if not isinstance(variables, dict) or not all(
                isinstance(key, str) and isinstance(value, str)
                for key, value in variables.items()
            ):
                return 400, {"error": "template_variables_invalid"}

            with self._service_factory() as service:
                result = service.create_draft(
                    actor=actor,
                    recipient=payload["recipient"],
                    purpose=payload["purpose"],
                    lead_id=payload["lead_id"],
                    template_key=payload["template_key"],
                    template_version=payload["template_version"],
                    variables=variables,
                    idempotency_key=payload["idempotency_key"],
                )
            return 201, {
                "status": result.status,
                "graph_message_id": result.graph_message_id,
                "web_link": result.web_link,
            }
        except EmailDraftInProgress:
            return 409, {"error": "draft_request_in_progress"}
        except EmailDraftReconciliationRequired:
            return 202, {"status": "reconciliation_required"}
        except PermissionError:
            return 403, {"error": "consent_or_role_check_failed"}
        except EmailDraftError:
            return 409, {"error": "draft_request_rejected"}
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return 400, {"error": "request_invalid"}
        except LookupError:
            return 409, {"error": "approved_template_unavailable"}
        except Exception:
            return 500, {"error": "internal_error"}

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

    @staticmethod
    def _parse_json(body: bytes) -> dict[str, object]:
        def no_duplicate_keys(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate_json_key")
                result[key] = value
            return result

        value = json.loads(body.decode("utf-8"), object_pairs_hook=no_duplicate_keys)
        if not isinstance(value, dict):
            raise ValueError("json_object_required")
        return value

    @staticmethod
    async def _respond(send: ASGISend, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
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
