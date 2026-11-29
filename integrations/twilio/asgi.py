"""Minimal ASGI HTTP adapter for Twilio's signed inbound voice webhooks."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from urllib.parse import parse_qs

from integrations.twilio.inbound import InboundCallController, InboundCallResult

ASGISend = Callable[[dict[str, object]], Awaitable[None]]
ASGIReceive = Callable[[], Awaitable[dict[str, object]]]
ControllerFactory = Callable[[], AbstractContextManager[InboundCallController]]


class TwilioInboundASGI:
    """Mountable ASGI app; accepts only bounded, signed POST form submissions."""

    def __init__(
        self,
        *,
        controller: InboundCallController | None = None,
        controller_factory: ControllerFactory | None = None,
        voice_path: str = "/webhooks/twilio/voice",
        gather_path: str = "/webhooks/twilio/gather",
        max_body_bytes: int = 65_536,
    ) -> None:
        if not voice_path.startswith("/") or not gather_path.startswith("/"):
            raise ValueError("Webhook paths must be absolute paths")
        if voice_path == gather_path or max_body_bytes < 1:
            raise ValueError("Webhook paths must differ and body limit must be positive")
        if (controller is None) == (controller_factory is None):
            raise ValueError("provide_exactly_one_controller_or_factory")
        self._controller = controller
        self._controller_factory = controller_factory
        self._voice_path = voice_path
        self._gather_path = gather_path
        self._max_body_bytes = max_body_bytes

    async def __call__(
        self, scope: dict[str, object], receive: ASGIReceive, send: ASGISend
    ) -> None:
        if scope.get("type") != "http":
            return
        path = scope.get("path")
        if path not in (self._voice_path, self._gather_path):
            await self._respond(send, InboundCallResult(404, "text/plain", "Not Found"))
            return
        if scope.get("method") != "POST":
            await self._respond(send, InboundCallResult(405, "text/plain", "Method Not Allowed"))
            return
        if scope.get("query_string", b""):
            await self._respond(send, InboundCallResult(400, "text/plain", "Query Not Allowed"))
            return

        raw_headers = scope.get("headers", [])
        content_types = [value for key, value in raw_headers if key.lower() == b"content-type"]
        signatures = [
            value for key, value in raw_headers if key.lower() == b"x-twilio-signature"
        ]
        if len(content_types) != 1 or len(signatures) != 1:
            await self._respond(send, InboundCallResult(400, "text/plain", "Bad Request"))
            return
        content_type = content_types[0].split(b";", 1)[0].strip().lower()
        if content_type != b"application/x-www-form-urlencoded":
            result = InboundCallResult(415, "text/plain", "Unsupported Media Type")
            await self._respond(send, result)
            return
        signature = signatures[0].decode("ascii", errors="ignore")
        body = await self._read_body(receive)
        if body is None:
            await self._respond(send, InboundCallResult(413, "text/plain", "Payload Too Large"))
            return
        try:
            decoded = body.decode("utf-8", errors="strict")
            parsed = parse_qs(
                decoded, keep_blank_values=True, strict_parsing=True, max_num_fields=64
            )
            if any(len(values) != 1 for values in parsed.values()):
                raise ValueError("Repeated form field")
            params = {key: values[0] for key, values in parsed.items()}
        except (UnicodeDecodeError, ValueError):
            await self._respond(send, InboundCallResult(400, "text/plain", "Bad Request"))
            return

        result = await asyncio.to_thread(self._dispatch, path, params, signature)
        await self._respond(send, result)

    def _dispatch(
        self, path: str, params: dict[str, str], signature: str
    ) -> InboundCallResult:
        if self._controller_factory is not None:
            with self._controller_factory() as controller:
                return self._handle(controller, path, params, signature)
        if self._controller is None:
            raise RuntimeError("twilio_controller_unavailable")
        return self._handle(self._controller, path, params, signature)

    def _handle(
        self,
        controller: InboundCallController,
        path: str,
        params: dict[str, str],
        signature: str,
    ) -> InboundCallResult:
        if path == self._voice_path:
            return controller.handle_voice(params=params, signature=signature)
        return controller.handle_gather(params=params, signature=signature)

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
    async def _respond(send: ASGISend, result: InboundCallResult) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": result.status_code,
                "headers": [
                    (b"content-type", result.content_type.encode("ascii")),
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": result.body.encode("utf-8")})
