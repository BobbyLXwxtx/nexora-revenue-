from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from integrations.crm.application import CRMAPIDisabledASGI, create_app
from integrations.crm.asgi import CRMASGI
from integrations.crm.service import CRMActor, CRMLeadService


@dataclass
class Summary:
    lead_id: str
    status: str
    owner_id: str
    contact_permission_status: str
    version: int
    created_at: datetime
    last_verified_at: datetime | None


@dataclass
class Detail:
    summary: Summary
    caller_e164: str
    dialed_number: str
    enquiry_text: str


class Repository:
    def __init__(self) -> None:
        self.summary = Summary(
            lead_id="00000000-0000-0000-0000-000000000001",
            status="needs_review",
            owner_id="rep-1",
            contact_permission_status="unknown",
            version=1,
            created_at=datetime.now(UTC),
            last_verified_at=None,
        )
        self.updated = None

    def list_leads(self, **kwargs):
        return (self.summary,)

    def get_lead(self, **kwargs):
        return Detail(self.summary, "+14035550100", "+14035550200", "Synthetic enquiry")

    def metrics(self, **kwargs):
        return {
            "total": 1,
            "needs_review": 1,
            "in_progress": 0,
            "qualified": 0,
            "closed": 0,
            "unassigned": 0,
        }

    def update_lead(self, **kwargs):
        self.updated = kwargs
        self.summary = Summary(
            lead_id=self.summary.lead_id,
            status=kwargs["status"] or self.summary.status,
            owner_id=kwargs["owner_id"] or self.summary.owner_id,
            contact_permission_status="unknown",
            version=2,
            created_at=self.summary.created_at,
            last_verified_at=None,
        )
        return self.summary


class Audit:
    def append(self, **kwargs):
        return "hash"


class Resolver:
    def __init__(self, actor=None):
        self.actor = actor

    def resolve(self, authorization):
        if authorization != "Bearer synthetic-token" or self.actor is None:
            raise PermissionError("unauthorized")
        return self.actor


def actor(role="SALES_REPRESENTATIVE", principal="rep-1"):
    return CRMActor(
        principal_id=principal,
        issuer="https://issuer.example.test",
        tenant_id="tenant-test",
        roles=frozenset({role}),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def run_asgi(app, scope, body=b"", headers=None):
    messages = [{"type": "http.request", "body": body, "more_body": False}]
    sent = []

    async def receive():
        return messages.pop(0)

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope | {"headers": headers or []}, receive, send))
    return sent


def service_factory(repository):
    @contextmanager
    def factory():
        yield CRMLeadService(repository, Audit())

    return factory


def test_crm_api_lists_reads_and_updates_through_governed_service() -> None:
    repository = Repository()
    app = CRMASGI(
        actor_resolver=Resolver(actor()),
        service_factory=service_factory(repository),
    )
    auth = [(b"authorization", b"Bearer synthetic-token")]
    listed = run_asgi(
        app,
        {
            "type": "http",
            "method": "GET",
            "path": "/crm/leads",
            "query_string": b"status=needs_review&limit=10",
        },
        headers=auth,
    )
    assert listed[0]["status"] == 200
    assert json.loads(listed[1]["body"])["items"][0]["status"] == "needs_review"

    lead_id = repository.summary.lead_id
    detail = run_asgi(
        app,
        {"type": "http", "method": "GET", "path": f"/crm/leads/{lead_id}"},
        headers=auth,
    )
    assert detail[0]["status"] == 200
    assert json.loads(detail[1]["body"])["caller_e164"] == "+14035550100"

    updated = run_asgi(
        app,
        {"type": "http", "method": "PATCH", "path": f"/crm/leads/{lead_id}"},
        body=b'{"expected_version":1,"status":"in_progress"}',
        headers=auth + [(b"content-type", b"application/json")],
    )
    assert updated[0]["status"] == 200
    assert repository.updated["status"] == "in_progress"


def test_crm_api_rejects_unauthorized_and_role_forbidden_requests() -> None:
    repository = Repository()
    unauthenticated = CRMASGI(
        actor_resolver=Resolver(),
        service_factory=service_factory(repository),
    )
    response = run_asgi(
        unauthenticated,
        {"type": "http", "method": "GET", "path": "/crm/leads"},
        headers=[(b"authorization", b"Bearer bad-token")],
    )
    assert response[0]["status"] == 401

    analyst = CRMASGI(
        actor_resolver=Resolver(actor("READ_ONLY_ANALYST", "analyst-1")),
        service_factory=service_factory(repository),
    )
    response = run_asgi(
        analyst,
        {
            "type": "http",
            "method": "GET",
            "path": f"/crm/leads/{repository.summary.lead_id}",
        },
        headers=[(b"authorization", b"Bearer synthetic-token")],
    )
    assert response[0]["status"] == 403


def test_crm_api_rejects_duplicate_json_keys_and_query_parameters() -> None:
    repository = Repository()
    app = CRMASGI(
        actor_resolver=Resolver(actor()),
        service_factory=service_factory(repository),
    )
    auth = [(b"authorization", b"Bearer synthetic-token")]
    lead_id = repository.summary.lead_id
    duplicate_json = run_asgi(
        app,
        {"type": "http", "method": "PATCH", "path": f"/crm/leads/{lead_id}"},
        body=b'{"expected_version":1,"expected_version":2}',
        headers=auth + [(b"content-type", b"application/json")],
    )
    duplicate_query = run_asgi(
        app,
        {
            "type": "http",
            "method": "GET",
            "path": "/crm/leads",
            "query_string": b"limit=5&limit=10",
        },
        headers=auth,
    )
    assert duplicate_json[0]["status"] == 400
    assert duplicate_query[0]["status"] == 400


def test_crm_api_is_disabled_by_default() -> None:
    assert isinstance(create_app({}), CRMAPIDisabledASGI)


def test_crm_api_requires_exact_delegated_scope_configuration() -> None:
    import base64

    import pytest

    valid = {
        "NEXORA_CRM_API_ENABLED": "true",
        "NEXORA_CRM_API_DATABASE_URL": "postgresql://nexora_crm_api@example.test/nexora",
        "NEXORA_ENTRA_TENANT_ID": "11111111-1111-4111-8111-111111111111",
        "NEXORA_ENTRA_CRM_API_CLIENT_ID": "22222222-2222-4222-8222-222222222222",
        "NEXORA_ENTRA_ALLOWED_CLIENT_IDS": "33333333-3333-4333-8333-333333333333",
        "NEXORA_CRM_ENCRYPTION_KEY": base64.b64encode(b"e" * 32).decode(),
        "NEXORA_CRM_FINGERPRINT_KEY": base64.b64encode(b"f" * 32).decode(),
    }
    with pytest.raises(RuntimeError, match="NEXORA_ENTRA_CRM_API_SCOPE"):
        create_app(valid)

    with pytest.raises(RuntimeError, match="delegated_scope_invalid"):
        create_app(
            {
                **valid,
                "NEXORA_ENTRA_CRM_API_SCOPE": (
                    "api://44444444-4444-4444-8444-444444444444/access_as_user"
                ),
            }
        )


def test_crm_api_rejects_shared_legacy_database_url() -> None:
    import pytest

    with pytest.raises(RuntimeError, match="NEXORA_CRM_API_DATABASE_URL"):
        create_app(
            {
                "NEXORA_CRM_API_ENABLED": "true",
                "NEXORA_DATABASE_URL": "postgresql://shared@example.test/nexora",
            }
        )



def test_crm_metrics_endpoint_returns_aggregate_only_for_authenticated_actor() -> None:
    repository = Repository()
    app = CRMASGI(
        actor_resolver=Resolver(actor("READ_ONLY_ANALYST", "analyst-1")),
        service_factory=service_factory(repository),
    )
    response = run_asgi(
        app,
        {"type": "http", "method": "GET", "path": "/crm/metrics"},
        headers=[(b"authorization", b"Bearer synthetic-token")],
    )
    assert response[0]["status"] == 200
    payload = json.loads(response[1]["body"])
    assert payload == {
        "total": 1,
        "needs_review": 1,
        "in_progress": 0,
        "qualified": 0,
        "closed": 0,
        "unassigned": 0,
    }
    assert "caller_e164" not in payload
