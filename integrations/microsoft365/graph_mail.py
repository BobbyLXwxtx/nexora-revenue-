"""Microsoft Graph draft-only client. There is intentionally no sendMail operation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote

import httpx


class GraphAccessTokenProvider(Protocol):
    def get_access_token(self) -> str: ...


class GraphMailError(RuntimeError):
    """Graph rejected or returned an unusable draft response."""


class GraphMailHTTPError(GraphMailError):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"microsoft_graph_draft_http_{status_code}")
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class GraphDraft:
    message_id: str
    web_link: str | None


class MicrosoftGraphDraftClient:
    """Create Outlook drafts only, using delegated/application Mail.ReadWrite permissions."""

    def __init__(
        self,
        *,
        token_provider: GraphAccessTokenProvider,
        http_client: httpx.Client | None = None,
        base_url: str = "https://graph.microsoft.com/v1.0",
    ) -> None:
        if not base_url.startswith("https://"):
            raise ValueError("microsoft_graph_base_url_must_be_https")
        self._tokens = token_provider
        self._http = http_client or httpx.Client(timeout=15.0)
        self._base_url = base_url.rstrip("/")

    def create_draft(
        self,
        *,
        mailbox_user_id: str,
        recipient: str,
        subject: str,
        body_text: str,
        idempotency_key: str,
    ) -> GraphDraft:
        if not all((mailbox_user_id, recipient, subject, body_text)):
            raise ValueError("graph_draft_fields_required")
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", idempotency_key):
            raise ValueError("graph_draft_idempotency_key_invalid")
        token = self._tokens.get_access_token()
        if not token:
            raise GraphMailError("microsoft_graph_access_token_missing")
        mailbox = quote(mailbox_user_id, safe="")
        url = f"{self._base_url}/users/{mailbox}/messages"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "client-request-id": idempotency_key,
            "return-client-request-id": "true",
            "Prefer": 'IdType="ImmutableId"',
        }
        payload: dict[str, Any] = {
            "subject": subject,
            "body": {"contentType": "Text", "content": body_text},
            "toRecipients": [{"emailAddress": {"address": recipient}}],
            "internetMessageHeaders": [
                {
                    "name": "x-nexora-idempotency-key",
                    "value": idempotency_key,
                }
            ],
        }
        response = self._http.post(url, headers=headers, json=payload)
        if response.status_code != 201:
            raise GraphMailHTTPError(response.status_code)
        try:
            result = response.json()
        except ValueError as exc:
            raise GraphMailError("microsoft_graph_draft_response_invalid") from exc
        message_id = result.get("id")
        if not isinstance(message_id, str) or not message_id or result.get("isDraft") is not True:
            raise GraphMailError("microsoft_graph_draft_confirmation_missing")
        web_link = result.get("webLink")
        return GraphDraft(
            message_id=message_id,
            web_link=web_link if isinstance(web_link, str) else None,
        )
