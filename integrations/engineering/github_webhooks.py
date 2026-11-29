"""Verify and persist sanitized GitHub engineering webhook receipts."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID, NAMESPACE_URL, uuid5

from control_plane.postgres_audit import PostgresAuditSink
from integrations.shared.database_identity import verify_database_identity

_HEX_SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_SAFE_REF = re.compile(r"^[A-Za-z0-9._/-]{1,255}$")
_ALLOWED_CONCLUSIONS = frozenset(
    {"success", "failure", "cancelled", "timed_out", "action_required", "neutral", "skipped"}
)


class WebhookRejected(ValueError):
    """A webhook failed authentication, source validation, or the event allowlist."""


class ReceiptConflict(ValueError):
    """A delivery ID was replayed with a different signed body."""


@dataclass(frozen=True, slots=True)
class GitHubEngineeringEvent:
    delivery_id: str
    repository_full_name: str
    provider_event: str
    provider_action: str
    engineering_event_type: str
    object_kind: str
    object_number: int | None
    source_ref: str
    commit_sha: str | None
    outcome: str | None
    sanitized_payload: dict[str, Any]


class GitHubWebhookVerifier:
    """Validate GitHub's HMAC-SHA256 signature over the exact raw HTTP body."""

    def __init__(self, secret: str | bytes) -> None:
        secret_bytes = secret.encode("utf-8") if isinstance(secret, str) else secret
        if not isinstance(secret_bytes, bytes) or len(secret_bytes) < 32:
            raise ValueError("github_webhook_secret_must_be_at_least_32_bytes")
        self._secret = secret_bytes

    def verify(self, body: bytes, signature_header: str) -> bool:
        if (
            not isinstance(body, bytes)
            or len(body) > 65_536
            or not isinstance(signature_header, str)
            or not signature_header.startswith("sha256=")
            or len(signature_header) != 71
        ):
            return False
        supplied = signature_header[7:]
        if not re.fullmatch(r"[0-9a-f]{64}", supplied):
            return False
        expected = hmac.new(self._secret, body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, supplied)


def _positive_number(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise WebhookRejected("github_object_number_invalid")
    return value


def _commit_sha(value: Any) -> str:
    if not isinstance(value, str) or not _HEX_SHA.fullmatch(value):
        raise WebhookRejected("github_commit_reference_invalid")
    return value


def map_github_event(
    *,
    payload: dict[str, Any],
    provider_event: str,
    delivery_id: str,
    expected_repository: str,
) -> GitHubEngineeringEvent:
    """Map only approved GitHub event/action combinations to a minimal receipt."""
    try:
        UUID(delivery_id)
    except (ValueError, TypeError) as exc:
        raise WebhookRejected("github_delivery_id_invalid") from exc

    repository = payload.get("repository")
    actual_repository = repository.get("full_name") if isinstance(repository, dict) else None
    if actual_repository != expected_repository:
        raise WebhookRejected("github_repository_not_allowlisted")

    action = payload.get("action")
    object_number = None
    commit_sha = None
    outcome = None

    if provider_event == "push":
        ref = payload.get("ref")
        if not isinstance(ref, str) or not _SAFE_REF.fullmatch(ref) or ".." in ref:
            raise WebhookRejected("github_push_ref_invalid")
        head = payload.get("after")
        if head == "0" * 40 or head == "0" * 64:
            raise WebhookRejected("github_branch_deletion_not_accepted")
        commit_sha = _commit_sha(head)
        engineering_type = "engineering.implementation.started"
        object_kind = "ref"
        action = "push"
        source_ref = f"{expected_repository}/{ref}/{commit_sha}"

    elif provider_event == "issues" and action in {"opened", "reopened"}:
        issue = payload.get("issue")
        if not isinstance(issue, dict):
            raise WebhookRejected("github_issue_payload_invalid")
        object_number = _positive_number(issue.get("number"))
        engineering_type = "engineering.story.created"
        object_kind = "issue"
        source_ref = f"{expected_repository}/issues/{object_number}"

    elif provider_event == "pull_request" and action in {
        "opened", "reopened", "synchronize", "ready_for_review"
    }:
        pull_request = payload.get("pull_request")
        if not isinstance(pull_request, dict) or not isinstance(pull_request.get("head"), dict):
            raise WebhookRejected("github_pull_request_payload_invalid")
        object_number = _positive_number(pull_request.get("number"))
        commit_sha = _commit_sha(pull_request["head"].get("sha"))
        engineering_type = "engineering.pr.created"
        object_kind = "pull_request"
        source_ref = f"{expected_repository}/pull/{object_number}/{commit_sha}"

    elif provider_event == "pull_request_review" and action == "submitted":
        pull_request = payload.get("pull_request")
        review = payload.get("review")
        if (
            not isinstance(pull_request, dict)
            or not isinstance(pull_request.get("head"), dict)
            or not isinstance(review, dict)
        ):
            raise WebhookRejected("github_review_payload_invalid")
        object_number = _positive_number(pull_request.get("number"))
        commit_sha = _commit_sha(pull_request["head"].get("sha"))
        outcome = review.get("state")
        if outcome not in {"approved", "changes_requested", "commented"}:
            raise WebhookRejected("github_review_state_invalid")
        engineering_type = "engineering.code.reviewed"
        object_kind = "review"
        source_ref = f"{expected_repository}/pull/{object_number}/review/{commit_sha}"

    elif provider_event == "check_run" and action == "completed":
        check_run = payload.get("check_run")
        if not isinstance(check_run, dict):
            raise WebhookRejected("github_check_run_payload_invalid")
        commit_sha = _commit_sha(check_run.get("head_sha"))
        outcome = check_run.get("conclusion")
        if outcome not in _ALLOWED_CONCLUSIONS:
            raise WebhookRejected("github_check_run_conclusion_invalid")
        object_number = _positive_number(check_run.get("id"))
        engineering_type = "engineering.test.completed"
        object_kind = "check_run"
        source_ref = f"{expected_repository}/check-runs/{object_number}/{commit_sha}"

    elif provider_event == "workflow_run" and action == "completed":
        workflow_run = payload.get("workflow_run")
        if not isinstance(workflow_run, dict):
            raise WebhookRejected("github_workflow_run_payload_invalid")
        commit_sha = _commit_sha(workflow_run.get("head_sha"))
        outcome = workflow_run.get("conclusion")
        if outcome not in _ALLOWED_CONCLUSIONS:
            raise WebhookRejected("github_workflow_conclusion_invalid")
        object_number = _positive_number(workflow_run.get("id"))
        engineering_type = "engineering.build.completed"
        object_kind = "workflow_run"
        source_ref = f"{expected_repository}/actions/runs/{object_number}/{commit_sha}"

    else:
        raise WebhookRejected("github_event_or_action_not_allowlisted")

    sanitized = {
        "repository": expected_repository,
        "provider_event": provider_event,
        "action": action,
        "object_kind": object_kind,
        "object_number": object_number,
        "commit_sha": commit_sha,
        "outcome": outcome,
    }
    return GitHubEngineeringEvent(
        delivery_id=delivery_id,
        repository_full_name=expected_repository,
        provider_event=provider_event,
        provider_action=str(action),
        engineering_event_type=engineering_type,
        object_kind=object_kind,
        object_number=object_number,
        source_ref=source_ref,
        commit_sha=commit_sha,
        outcome=outcome,
        sanitized_payload=sanitized,
    )


class PostgresGitHubReceiptRepository:
    """Append-only receipt storage using a dedicated ingress service identity."""

    def __init__(self, connection: Any) -> None:
        verify_database_identity(connection, expected_service_role="nexora_event_ingress")
        self._connection = connection
        self._audit = PostgresAuditSink(
            connection,
            source_system="nexora-github-event-ingress",
            schema_version="1.0",
        )

    def record(
        self,
        *,
        event: GitHubEngineeringEvent,
        raw_body: bytes,
    ) -> bool:
        from psycopg.types.json import Jsonb

        delivery_uuid = UUID(event.delivery_id)
        receipt_uuid = uuid5(NAMESPACE_URL, f"nexora:github-delivery:{delivery_uuid}")
        body_digest = hashlib.sha256(raw_body).hexdigest()
        expected = (
            event.repository_full_name,
            event.provider_event,
            event.provider_action,
            event.engineering_event_type,
            event.object_kind,
            event.object_number,
            event.source_ref,
            event.commit_sha,
            event.outcome,
            body_digest,
            event.sanitized_payload,
        )
        with self._connection.transaction():
            inserted = None
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO engineering_external_event_receipts
                        (receipt_id, delivery_id, provider, repository_full_name,
                         provider_event, provider_action, engineering_event_type,
                         object_kind, object_number, source_ref, commit_sha, outcome,
                         payload_sha256, sanitized_payload)
                    VALUES (%s, %s, 'github', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (delivery_id) DO NOTHING
                    RETURNING receipt_id
                    """,
                    (
                        receipt_uuid,
                        delivery_uuid,
                        event.repository_full_name,
                        event.provider_event,
                        event.provider_action,
                        event.engineering_event_type,
                        event.object_kind,
                        event.object_number,
                        event.source_ref,
                        event.commit_sha,
                        event.outcome,
                        body_digest,
                        Jsonb(event.sanitized_payload),
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(
                        """
                        SELECT repository_full_name, provider_event, provider_action,
                               engineering_event_type, object_kind, object_number,
                               source_ref, commit_sha, outcome, payload_sha256,
                               sanitized_payload
                          FROM engineering_external_event_receipts
                         WHERE delivery_id = %s OR payload_sha256 = %s
                         ORDER BY (delivery_id = %s) DESC
                         LIMIT 1
                        """,
                        (delivery_uuid, body_digest, delivery_uuid),
                    )
                    existing = cursor.fetchone()
                    if existing is None or tuple(existing) != expected:
                        raise ReceiptConflict("github_delivery_reused_with_different_content")
            if inserted is not None:
                self._audit.append(
                    event_id=str(
                        uuid5(NAMESPACE_URL, f"nexora:github-receipt-audit:{receipt_uuid}")
                    ),
                    event_type="engineering.external_event.received",
                    actor_id=f"github:{event.repository_full_name}",
                    payload={
                        "receipt_id": str(receipt_uuid),
                        "delivery_id": str(delivery_uuid),
                        "engineering_event_type": event.engineering_event_type,
                        "source_ref": event.source_ref,
                        "payload_sha256": body_digest,
                    },
                )
        return inserted is not None


def parse_signed_github_event(
    *,
    raw_body: bytes,
    signature: str,
    delivery_id: str,
    provider_event: str,
    verifier: GitHubWebhookVerifier,
    expected_repository: str,
) -> GitHubEngineeringEvent:
    if not verifier.verify(raw_body, signature):
        raise WebhookRejected("github_signature_invalid")

    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise WebhookRejected("github_json_duplicate_key")
            result[key] = value
        return result

    try:
        payload = json.loads(
            raw_body.decode("utf-8", errors="strict"),
            object_pairs_hook=reject_duplicate_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WebhookRejected("github_payload_invalid_json") from exc
    if not isinstance(payload, dict):
        raise WebhookRejected("github_payload_must_be_object")
    return map_github_event(
        payload=payload,
        provider_event=provider_event,
        delivery_id=delivery_id,
        expected_repository=expected_repository,
    )
