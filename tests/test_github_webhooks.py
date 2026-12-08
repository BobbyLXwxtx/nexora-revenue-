"""Tests for signed GitHub webhook authentication and minimal event mapping."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from contextlib import contextmanager
from uuid import uuid4

from integrations.engineering.asgi import GitHubEngineeringWebhookASGI
from integrations.engineering.github_webhooks import (
    GitHubWebhookVerifier,
    WebhookRejected,
    map_github_event,
    parse_signed_github_event,
)

SECRET = "synthetic-github-webhook-secret-0123456789"
REPOSITORY = "BobbyLXwxtx/nexora-revenue-"


def signed(body: bytes) -> str:
    return "sha256=" + hmac.new(
        SECRET.encode("utf-8"), body, hashlib.sha256
    ).hexdigest()


def pull_request_payload() -> dict:
    return {
        "action": "opened",
        "repository": {"full_name": REPOSITORY},
        "number": 17,
        "pull_request": {
            "number": 17,
            "title": "customer-specific sensitive title",
            "body": "free-form data must not be persisted",
            "user": {"login": "some-user", "email": "private@example.test"},
            "head": {"sha": "a" * 40, "ref": "feature"},
        },
    }


def test_hmac_signature_and_repository_allowlist_are_enforced() -> None:
    body = json.dumps(pull_request_payload(), separators=(",", ":")).encode()
    verifier = GitHubWebhookVerifier(SECRET)
    event = parse_signed_github_event(
        raw_body=body,
        signature=signed(body),
        delivery_id=str(uuid4()),
        provider_event="pull_request",
        verifier=verifier,
        expected_repository=REPOSITORY,
    )
    assert event.engineering_event_type == "engineering.pr.created"
    assert event.source_ref.endswith("/17/" + "a" * 40)
    assert set(event.sanitized_payload) == {
        "repository",
        "provider_event",
        "action",
        "object_kind",
        "object_number",
        "commit_sha",
        "outcome",
    }
    assert "title" not in json.dumps(event.sanitized_payload)
    assert "private@example.test" not in json.dumps(event.sanitized_payload)


def test_signature_tampering_and_non_allowlisted_repo_are_rejected() -> None:
    body = json.dumps(pull_request_payload()).encode()
    verifier = GitHubWebhookVerifier(SECRET)
    try:
        parse_signed_github_event(
            raw_body=body + b" ",
            signature=signed(body),
            delivery_id=str(uuid4()),
            provider_event="pull_request",
            verifier=verifier,
            expected_repository=REPOSITORY,
        )
    except WebhookRejected as exc:
        assert "signature_invalid" in str(exc)
    else:
        raise AssertionError("tampered body must not verify")

    payload = pull_request_payload()
    payload["repository"]["full_name"] = "attacker/other-repo"
    try:
        map_github_event(
            payload=payload,
            provider_event="pull_request",
            delivery_id=str(uuid4()),
            expected_repository=REPOSITORY,
        )
    except WebhookRejected as exc:
        assert "repository_not_allowlisted" in str(exc)
    else:
        raise AssertionError("unapproved repository must be rejected")


def test_unknown_actions_and_untrusted_refs_are_rejected() -> None:
    payload = pull_request_payload()
    payload["action"] = "closed"
    try:
        map_github_event(
            payload=payload,
            provider_event="pull_request",
            delivery_id=str(uuid4()),
            expected_repository=REPOSITORY,
        )
    except WebhookRejected as exc:
        assert "not_allowlisted" in str(exc)
    else:
        raise AssertionError("unregistered pull-request action must be rejected")

    payload = {
        "repository": {"full_name": REPOSITORY},
        "ref": "refs/heads/../../secrets",
        "after": "b" * 40,
    }
    try:
        map_github_event(
            payload=payload,
            provider_event="push",
            delivery_id=str(uuid4()),
            expected_repository=REPOSITORY,
        )
    except WebhookRejected as exc:
        assert "push_ref_invalid" in str(exc)
    else:
        raise AssertionError("unsafe ref must be rejected")


def test_check_run_and_workflow_run_events_map_to_distinct_topics() -> None:
    check = map_github_event(
        payload={
            "repository": {"full_name": REPOSITORY},
            "action": "completed",
            "check_run": {
                "id": 31,
                "head_sha": "c" * 40,
                "conclusion": "success",
            },
        },
        provider_event="check_run",
        delivery_id=str(uuid4()),
        expected_repository=REPOSITORY,
    )
    assert check.engineering_event_type == "engineering.test.completed"
    assert check.outcome == "success"
    workflow = map_github_event(
        payload={
            "repository": {"full_name": REPOSITORY},
            "action": "completed",
            "workflow_run": {
                "id": 32,
                "head_sha": "d" * 40,
                "conclusion": "failure",
            },
        },
        provider_event="workflow_run",
        delivery_id=str(uuid4()),
        expected_repository=REPOSITORY,
    )
    assert workflow.engineering_event_type == "engineering.build.completed"
    assert workflow.outcome == "failure"


class FakeReceiptRepository:
    def __init__(self):
        self.receipts = {}

    def record(self, *, event, raw_body):
        if event.delivery_id in self.receipts:
            prior = self.receipts[event.delivery_id]
            if prior != raw_body:
                from integrations.engineering.github_webhooks import ReceiptConflict

                raise ReceiptConflict()
            return False
        self.receipts[event.delivery_id] = raw_body
        return True


def run_asgi(app, scope, body=b"", headers=()):
    messages = [{"type": "http.request", "body": body, "more_body": False}]
    sent = []

    async def receive():
        return messages.pop(0)

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope | {"headers": list(headers)}, receive, send))
    return sent


def test_webhook_asgi_verifies_signature_and_deduplicates_delivery() -> None:
    repository = FakeReceiptRepository()

    @contextmanager
    def factory():
        yield repository

    app = GitHubEngineeringWebhookASGI(
        secret=SECRET,
        repository_full_name=REPOSITORY,
        receipt_factory=factory,
    )
    body = json.dumps(pull_request_payload(), separators=(",", ":")).encode()
    delivery = str(uuid4())
    headers = [
        (b"content-type", b"application/json"),
        (b"x-hub-signature-256", signed(body).encode()),
        (b"x-github-delivery", delivery.encode()),
        (b"x-github-event", b"pull_request"),
    ]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/webhooks/engineering/github",
        "query_string": b"",
    }
    first = run_asgi(app, scope, body, headers)
    replay = run_asgi(app, scope, body, headers)
    assert first[0]["status"] == 202
    assert json.loads(first[1]["body"])["status"] == "accepted"
    assert replay[0]["status"] == 202
    assert json.loads(replay[1]["body"])["status"] == "duplicate"
    assert len(repository.receipts) == 1


def test_webhook_asgi_fails_closed_for_bad_signature_duplicate_headers_and_query() -> None:
    @contextmanager
    def factory():
        yield FakeReceiptRepository()

    app = GitHubEngineeringWebhookASGI(
        secret=SECRET,
        repository_full_name=REPOSITORY,
        receipt_factory=factory,
    )
    body = json.dumps(pull_request_payload()).encode()
    base = [
        (b"content-type", b"application/json"),
        (b"x-hub-signature-256", b"sha256=" + b"0" * 64),
        (b"x-github-delivery", str(uuid4()).encode()),
        (b"x-github-event", b"pull_request"),
    ]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/webhooks/engineering/github",
        "query_string": b"",
    }
    assert run_asgi(app, scope, body, base)[0]["status"] == 401
    duplicate = base + [(b"x-github-event", b"push")]
    assert run_asgi(app, scope, body, duplicate)[0]["status"] == 400
    assert run_asgi(app, scope | {"query_string": b"token=secret"}, body, base)[0][
        "status"
    ] == 400
