from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from integrations.crm.service import CRMActor
from integrations.microsoft365.application import OutlookDraftDisabledASGI, create_app
from integrations.microsoft365.asgi import OutlookDraftASGI
from integrations.microsoft365.drafts import EmailDraftResult


class Resolver:
    def resolve(self, authorization):
        if authorization != "Bearer token":
            raise PermissionError("unauthorized")
        return CRMActor(
            principal_id="sales-1",
            issuer="https://issuer.example.test",
            tenant_id="tenant",
            roles=frozenset({"SALES_REPRESENTATIVE"}),
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )


class DraftService:
    def create_draft(self, **kwargs):
        assert kwargs["recipient"] == "customer@example.test"
        return EmailDraftResult("created", "graph-draft-1", None)


def app():
    @contextmanager
    def factory():
        yield DraftService()

    return OutlookDraftASGI(actor_resolver=Resolver(), service_factory=factory)


def run(app_instance, path, method="POST", body=b"", headers=None):
    messages = [{"type": "http.request", "body": body, "more_body": False}]
    sent = []

    async def receive():
        return messages.pop(0)

    async def send(message):
        sent.append(message)

    asyncio.run(
        app_instance(
            {"type": "http", "method": method, "path": path, "headers": headers or []},
            receive,
            send,
        )
    )
    return sent


def test_outlook_api_creates_only_a_draft() -> None:
    payload = {
        "recipient": "customer@example.test",
        "purpose": "requested_service_follow_up",
        "lead_id": "00000000-0000-0000-0000-000000000001",
        "template_key": "service_follow_up",
        "template_version": "1.0.0",
        "variables": {"first_name": "Taylor"},
        "idempotency_key": "draft-001",
    }
    sent = run(
        app(),
        "/crm/email-drafts",
        body=json.dumps(payload).encode(),
        headers=[
            (b"authorization", b"Bearer token"),
            (b"content-type", b"application/json"),
        ],
    )
    assert sent[0]["status"] == 201
    result = json.loads(sent[1]["body"])
    assert result["graph_message_id"] == "graph-draft-1"
    assert "send" not in result


def test_outlook_api_requires_auth_and_has_no_send_route() -> None:
    instance = app()
    unauthorized = run(
        instance,
        "/crm/email-drafts",
        body=b"{}",
        headers=[(b"content-type", b"application/json")],
    )
    no_send = run(
        instance,
        "/crm/email-send",
        body=b"{}",
        headers=[
            (b"authorization", b"Bearer token"),
            (b"content-type", b"application/json"),
        ],
    )
    assert unauthorized[0]["status"] == 401
    assert no_send[0]["status"] == 404


def test_outlook_api_is_disabled_by_default() -> None:
    assert isinstance(create_app({}), OutlookDraftDisabledASGI)

def test_outlook_rejects_shared_legacy_database_url() -> None:
    import pytest

    with pytest.raises(RuntimeError, match="NEXORA_OUTLOOK_DATABASE_URL"):
        create_app(
            {
                "NEXORA_GRAPH_MAIL_ENABLED": "true",
                "NEXORA_DATABASE_URL": "postgresql://shared@example.test/nexora",
            }
        )
