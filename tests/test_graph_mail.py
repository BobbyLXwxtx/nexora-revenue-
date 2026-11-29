from __future__ import annotations

import httpx
import pytest

from integrations.microsoft365.graph_mail import (
    GraphMailHTTPError,
    MicrosoftGraphDraftClient,
)


class TokenProvider:
    def get_access_token(self) -> str:
        return "synthetic-access-token"


def test_graph_client_creates_draft_without_sending() -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            201,
            json={
                "id": "AAMK-synthetic-draft",
                "isDraft": True,
                "webLink": "https://outlook.test/draft",
            },
        )

    client = MicrosoftGraphDraftClient(
        token_provider=TokenProvider(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = client.create_draft(
        mailbox_user_id="mailbox@example.test",
        recipient="customer@example.test",
        subject="Approved follow-up",
        body_text="Approved template text",
        idempotency_key="draft-request-001",
    )
    assert result.message_id == "AAMK-synthetic-draft"
    assert result.web_link == "https://outlook.test/draft"
    request = requests[0]
    assert request.method == "POST"
    assert request.url.path.endswith("/users/mailbox@example.test/messages")
    assert request.headers["authorization"] == "Bearer synthetic-access-token"
    payload = __import__("json").loads(request.content)
    assert payload["internetMessageHeaders"][0]["name"] == "x-nexora-idempotency-key"
    assert payload["toRecipients"][0]["emailAddress"]["address"] == "customer@example.test"
    assert not hasattr(client, "send_mail")


def test_graph_client_rejects_non_201_response() -> None:
    client = MicrosoftGraphDraftClient(
        token_provider=TokenProvider(),
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(403))
        ),
    )
    with pytest.raises(GraphMailHTTPError) as exc:
        client.create_draft(
            mailbox_user_id="mailbox@example.test",
            recipient="customer@example.test",
            subject="Approved",
            body_text="Approved",
            idempotency_key="draft-request-002",
        )
    assert exc.value.status_code == 403
