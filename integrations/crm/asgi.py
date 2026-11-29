"""Authenticated internal CRM ASGI API for lead queue, detail, and lifecycle actions."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from datetime import date, datetime
from typing import Protocol
from urllib.parse import parse_qs

from integrations.crm.postgres import CRMLeadVersionConflict
from integrations.crm.service import CRMAccessDenied, CRMActor, CRMLeadService

ASGISend = Callable[[dict[str, object]], Awaitable[None]]
ASGIReceive = Callable[[], Awaitable[dict[str, object]]]


class ActorResolver(Protocol):
    def resolve(self, authorization: str) -> CRMActor: ...


class CRMASGI:
    """Small JSON API. All data access is delegated to the role-gated CRM service."""

    def __init__(
        self,
        *,
        actor_resolver: ActorResolver,
        service_factory: Callable[[], AbstractContextManager[CRMLeadService]],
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
        if (
            scope.get("path") not in {"/crm/leads", "/crm/metrics"}
            and not str(scope.get("path", "")).startswith("/crm/leads/")
        ):
            await self._respond(send, 404, {"error": "not_found"})
            return
        method = scope.get("method")
        if method not in {"GET", "PATCH"}:
            await self._respond(send, 405, {"error": "method_not_allowed"})
            return
        raw_headers = scope.get("headers", [])
        authorization_headers = [
            value for key, value in raw_headers if key.lower() == b"authorization"
        ]
        if len(authorization_headers) != 1:
            await self._respond(send, 401, {"error": "unauthorized"})
            return
        authorization = authorization_headers[0].decode("ascii", errors="ignore")
        body = b""
        if method == "PATCH":
            content_types = [
                value for key, value in raw_headers if key.lower() == b"content-type"
            ]
            if (
                len(content_types) != 1
                or content_types[0].split(b";", 1)[0].strip().lower()
                != b"application/json"
            ):
                await self._respond(send, 415, {"error": "unsupported_media_type"})
                return
            body = await self._read_body(receive)
            if body is None:
                await self._respond(send, 413, {"error": "payload_too_large"})
                return
        result = await asyncio.to_thread(self._dispatch, scope, authorization, body)
        await self._respond(send, result[0], result[1])

    def _dispatch(
        self, scope: dict[str, object], authorization: str, body: bytes
    ) -> tuple[int, dict[str, object]]:
        try:
            actor = self._actor_resolver.resolve(authorization)
        except PermissionError:
            return 401, {"error": "unauthorized"}

        path = str(scope.get("path", ""))
        method = str(scope.get("method", ""))
        try:
            with self._service_factory() as service:
                if path == "/crm/metrics" and method == "GET":
                    return 200, service.metrics(actor=actor)
                if path == "/crm/leads" and method == "GET":
                    query_string = bytes(scope.get("query_string", b"")).decode(
                        "ascii", errors="strict"
                    )
                    query = parse_qs(
                        query_string,
                        keep_blank_values=True,
                        strict_parsing=False,
                        max_num_fields=8,
                    )
                    if set(query) - {"status", "limit", "offset"} or any(
                        len(values) != 1 for values in query.values()
                    ):
                        return 400, {"error": "query_parameter_not_allowed"}
                    status = query.get("status", [None])[0]
                    limit = self._parse_int(query.get("limit", ["50"])[0], 1, 100)
                    offset = self._parse_int(query.get("offset", ["0"])[0], 0, 1_000_000)
                    leads = service.list_leads(
                        actor=actor, status=status, limit=limit, offset=offset
                    )
                    return 200, {"items": [self._jsonable(item) for item in leads]}

                lead_id = path.removeprefix("/crm/leads/")
                if not lead_id or "/" in lead_id:
                    return 404, {"error": "not_found"}
                if method == "GET":
                    lead = service.get_lead(actor=actor, lead_id=lead_id)
                    if lead is None:
                        return 404, {"error": "not_found"}
                    return 200, self._jsonable(lead)
                payload = self._parse_json(body)
                allowed = {"expected_version", "status", "owner_id"}
                if set(payload) - allowed or "expected_version" not in payload:
                    return 400, {"error": "request_fields_invalid"}
                expected_version = payload["expected_version"]
                if not isinstance(expected_version, int) or isinstance(expected_version, bool):
                    return 400, {"error": "expected_version_invalid"}
                status = payload.get("status")
                owner_id = payload.get("owner_id")
                if status is not None and not isinstance(status, str):
                    return 400, {"error": "status_invalid"}
                if owner_id is not None and not isinstance(owner_id, str):
                    return 400, {"error": "owner_id_invalid"}
                updated = service.update_lead(
                    actor=actor,
                    lead_id=lead_id,
                    expected_version=expected_version,
                    status=status,
                    owner_id=owner_id,
                )
                return 200, self._jsonable(updated)
        except CRMAccessDenied:
            return 403, {"error": "forbidden"}
        except CRMLeadVersionConflict:
            return 409, {"error": "version_conflict"}
        except LookupError:
            return 404, {"error": "not_found"}
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return 400, {"error": "request_invalid"}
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
    def _parse_int(value: str | None, minimum: int, maximum: int) -> int:
        parsed = int(value) if value is not None else minimum
        if not minimum <= parsed <= maximum:
            raise ValueError("query_integer_out_of_range")
        return parsed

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

    @classmethod
    def _jsonable(cls, value):
        if isinstance(value, dict):
            return {key: cls._jsonable(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [cls._jsonable(item) for item in value]
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if hasattr(value, "__dataclass_fields__"):
            from dataclasses import asdict

            return cls._jsonable(asdict(value))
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
