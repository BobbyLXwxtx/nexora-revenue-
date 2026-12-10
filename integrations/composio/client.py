"""Minimal Composio API v3.1 client.

No provider tokens are handled here. Composio owns provider credentials; NEXORA
supplies its project API key and a persisted connected_account_id reference.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API_BASE = "https://backend.composio.dev/api/v3.1"
TOOL_SLUG_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,159}$")


class ComposioExecutionError(RuntimeError):
    """Base class for errors from the Composio execution boundary."""

    def __init__(self, code: str, *, provider_status: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.provider_status = provider_status


class ComposioExecutionRejected(ComposioExecutionError):
    """Composio returned a definitive request/authentication rejection."""


class ComposioExecutionUncertain(ComposioExecutionError):
    """The request may have reached the provider; automatic replay is unsafe."""


@dataclass(frozen=True, slots=True)
class ComposioResponse:
    http_status: int
    body: dict[str, Any]


class ComposioClient:
    """Execute a discovered, versioned Composio tool for one connected account."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 20.0,
        opener: Callable[..., Any] | None = None,
        api_base: str = API_BASE,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("composio_project_api_key_required")
        if timeout_seconds <= 0:
            raise ValueError("composio_timeout_must_be_positive")
        if api_base != API_BASE:
            raise ValueError("composio_api_base_not_allowlisted")
        self._api_key = api_key.strip()
        self._timeout = timeout_seconds
        self._opener = opener or urlopen
        self._api_base = api_base

    def execute(
        self,
        *,
        tool_slug: str,
        connected_account_id: str,
        user_id: str,
        arguments: dict[str, Any],
        version: str = "latest",
    ) -> ComposioResponse:
        if not TOOL_SLUG_RE.fullmatch(tool_slug):
            raise ValueError("composio_tool_slug_invalid")
        if not connected_account_id or not user_id:
            raise ValueError("composio_connected_account_and_user_required")
        if not isinstance(arguments, dict):
            raise ValueError("composio_arguments_must_be_object")
        if version != "latest" and not re.fullmatch(r"[0-9]{8}_[0-9]{2}", version):
            raise ValueError("composio_tool_version_invalid")

        body = json.dumps(
            {
                "connected_account_id": connected_account_id,
                "user_id": user_id,
                "version": version,
                "arguments": arguments,
            },
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        request = Request(
            f"{self._api_base}/tools/execute/{tool_slug}",
            data=body,
            headers={
                "x-api-key": self._api_key,
                "content-type": "application/json",
                "accept": "application/json",
            },
            method="POST",
        )

        try:
            with self._opener(request, timeout=self._timeout) as response:
                status = int(response.status)
                raw = response.read()
        except HTTPError as error:
            status = int(error.code)
            if status == 408 or status >= 500:
                raise ComposioExecutionUncertain(
                    "composio_http_response_uncertain", provider_status=status
                ) from None
            raise ComposioExecutionRejected(
                "composio_request_rejected", provider_status=status
            ) from None
        except (TimeoutError, URLError, OSError):
            raise ComposioExecutionUncertain("composio_transport_outcome_uncertain") from None

        try:
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ComposioExecutionUncertain(
                "composio_response_not_valid_json", provider_status=status
            ) from None

        if not isinstance(decoded, dict):
            raise ComposioExecutionUncertain(
                "composio_response_shape_invalid", provider_status=status
            )
        if status < 200 or status >= 300:
            if status == 408 or status >= 500:
                raise ComposioExecutionUncertain(
                    "composio_http_response_uncertain", provider_status=status
                )
            raise ComposioExecutionRejected(
                "composio_request_rejected", provider_status=status
            )
        if decoded.get("successful") is not True:
            # Do not blindly retry a tool result that Composio itself reports as unsuccessful.
            raise ComposioExecutionUncertain(
                "composio_tool_result_not_confirmed", provider_status=status
            )
        if not isinstance(decoded.get("data"), dict):
            raise ComposioExecutionUncertain(
                "composio_response_data_missing", provider_status=status
            )
        return ComposioResponse(http_status=status, body=decoded)
