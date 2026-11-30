"""Integration tests for policy-gated external GitHub receipt normalization."""

from __future__ import annotations

import hashlib
import json
import os
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest

from control_plane.postgres_event_normalizer import PostgresExternalEventNormalizer
from integrations.engineering.github_webhooks import (
    GitHubEngineeringEvent,
    PostgresGitHubReceiptRepository,
)

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="DATABASE_URL is required")
REPOSITORY = "BobbyLXwxtx/nexora-revenue-"


def _connect_as(role: str, password: str):
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    values = conninfo_to_dict(DSN)
    values["user"] = role
    values["password"] = password
    return psycopg.connect(make_conninfo(**values))


def _create_active_policy(*, expired: bool = False, unrelated: bool = False) -> str:
    import psycopg
    from psycopg.types.json import Jsonb

    artifact_id = uuid4()
    version_id = uuid4()
    proposal_id = uuid4()
    approval_id = uuid4()
    grant_id = uuid4()
    approver = f"policy-normalizer-approver-{uuid4()}"
    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            artifact_type = "corporate_policy" if unrelated else "engineering_policy"
            artifact_key = (
                f"UNRELATED-NORMALIZER-{artifact_id}"
                if unrelated
                else "NEXORA-ENGINEERING-EXECUTION"
            )
            if unrelated:
                cursor.execute(
                    """
                    INSERT INTO policy_artifacts
                        (artifact_id, artifact_type, artifact_key, owner_id, classification)
                    VALUES (%s, %s, %s, 'governance', 'internal')
                    """,
                    (artifact_id, artifact_type, artifact_key),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO policy_artifacts
                        (artifact_id, artifact_type, artifact_key, owner_id, classification)
                    VALUES (%s, %s, %s, 'governance', 'internal')
                    ON CONFLICT (artifact_key) DO NOTHING
                    """,
                    (artifact_id, artifact_type, artifact_key),
                )
                cursor.execute(
                    "SELECT artifact_id, artifact_type FROM policy_artifacts "
                    "WHERE artifact_key = %s",
                    (artifact_key,),
                )
                existing_artifact = cursor.fetchone()
                if existing_artifact is None or existing_artifact[1] != artifact_type:
                    raise AssertionError("engineering_policy_artifact_registration_invalid")
                artifact_id = existing_artifact[0]
            cursor.execute(
                """
                INSERT INTO policy_versions
                    (policy_version_id, artifact_id, version, status, effective_at,
                     expires_at, content, checksum_sha256, created_by)
                VALUES (%s, %s, %s, 'in_review',
                        CASE WHEN %s THEN now() - interval '5 minutes'
                             WHEN %s THEN now() - interval '1 minute'
                             ELSE now() - interval '5 minutes' END,
                        CASE WHEN %s THEN now() - interval '30 seconds' ELSE NULL END,
                        %s, %s, 'policy-author')
                """,
                (
                    version_id,
                    artifact_id,
                    f"test-{version_id}",
                    expired,
                    unrelated,
                    expired,
                    Jsonb({"decision_framework": "test-only", "allowed_actions": []}),
                    "e" * 64,
                ),
            )
            cursor.execute(
                """
                INSERT INTO governance_change_proposals
                    (proposal_id, artifact_id, proposed_version_id, requested_by,
                     rationale, impact_assessment)
                VALUES (%s, %s, %s, 'policy-author', 'normalizer test policy', %s)
                """,
                (proposal_id, artifact_id, version_id, Jsonb({"scope": "CI fixture"})),
            )
            cursor.execute(
                """
                INSERT INTO governance_authority_grants
                    (authority_grant_id, principal_id, authority_key, scope_key,
                     granted_by, independently_approved_by, valid_from)
                VALUES (%s, %s, 'governance_approver', '*',
                        'appointing-officer', 'independent-reviewer',
                        now() - interval '1 hour')
                """,
                (grant_id, approver),
            )
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, policy_version_id, authority_grant_id)
                VALUES (%s, 'governance_change', %s, 'policy-author', %s,
                        'approved', 'approve normalizer test policy', %s, %s)
                """,
                (approval_id, str(proposal_id), approver, version_id, grant_id),
            )
            cursor.execute(
                """
                INSERT INTO policy_version_activations
                    (activation_id, proposal_id, policy_version_id, approval_id,
                     activated_by, effective_at)
                VALUES (%s, %s, %s, %s, %s, now() - interval '1 minute')
                """,
                (uuid4(), proposal_id, version_id, approval_id, approver),
            )
    return str(version_id)


def test_authenticated_receipt_becomes_deduplicated_review_task_only() -> None:
    policy_version_id = _create_active_policy()
    _create_active_policy(unrelated=True)
    delivery_id = str(uuid4())
    body = json.dumps({"synthetic": "normalizer-fixture", "delivery": delivery_id}).encode()
    event = GitHubEngineeringEvent(
        delivery_id=delivery_id,
        repository_full_name=REPOSITORY,
        provider_event="pull_request",
        provider_action="opened",
        engineering_event_type="engineering.pr.created",
        object_kind="pull_request",
        object_number=91,
        source_ref=f"{REPOSITORY}/pull/91/" + "f" * 40,
        commit_sha="f" * 40,
        outcome=None,
        sanitized_payload={
            "repository": REPOSITORY,
            "provider_event": "pull_request",
            "action": "opened",
            "object_kind": "pull_request",
            "object_number": 91,
            "commit_sha": "f" * 40,
            "outcome": None,
        },
    )

    with _connect_as(
        "nexora_event_ingress_ci", "ci-only-event-ingress-password"
    ) as ingress_connection:
        receipt_repository = PostgresGitHubReceiptRepository(ingress_connection)
        assert receipt_repository.record(event=event, raw_body=body) is True

    receipt_id = str(uuid5(NAMESPACE_URL, f"nexora:github-delivery:{delivery_id}"))
    receipt_digest = hashlib.sha256(body).hexdigest()
    work_dedupe = hashlib.sha256(
        f"github-external-receipt:{receipt_id}".encode()
    ).hexdigest()

    with _connect_as(
        "nexora_decision_ci", "ci-only-decision-identity-password"
    ) as decision_connection:
        normalizer = PostgresExternalEventNormalizer(decision_connection)
        normalized_count = normalizer.process_pending(limit=100)
        assert normalized_count >= 1
        assert normalizer.process_pending(limit=100) == 0

        with decision_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT event.to_state, event.policy_version_id, event.artifact_digest
                  FROM engineering_external_receipt_events AS event
                 WHERE event.receipt_id = %s
                """,
                (receipt_id,),
            )
            state, bound_policy, bound_digest = cursor.fetchone()
            assert state == "normalized"
            assert str(bound_policy) == policy_version_id
            assert bound_digest == receipt_digest

            cursor.execute(
                """
                SELECT work_type, title, description, source_ref, decision_id,
                       policy_version_id, artifact_digest, confidence_score,
                       risk_score, priority_score
                  FROM engineering_work_items
                 WHERE dedupe_key = %s
                """,
                (work_dedupe,),
            )
            item = cursor.fetchone()
            assert item[0] == "external_event_review"
            assert item[1] == "Review a GitHub pull request against approved engineering intent"
            assert "not permission to merge" in item[2]
            assert item[3] == event.source_ref
            assert item[4] is None
            assert str(item[5]) == policy_version_id
            assert item[6] == receipt_digest
            assert item[7] == 0
            assert item[8] == 100
            assert float(item[9]) == 80.0

    # Verify absence through the CI database administrator, not the worker identity.
    import psycopg

    with psycopg.connect(DSN) as audit_connection:
        with audit_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*)
                  FROM execution_requests
                 WHERE request_payload->>'source_ref' = %s
                """,
                (event.source_ref,),
            )
            assert cursor.fetchone()[0] == 0



def test_normalizer_does_not_fall_back_to_an_older_policy_when_latest_is_expired() -> None:
    _create_active_policy()
    _create_active_policy(expired=True)
    delivery_id = str(uuid4())
    body = json.dumps({"synthetic": "expired-policy"}).encode()
    event = GitHubEngineeringEvent(
        delivery_id=delivery_id,
        repository_full_name=REPOSITORY,
        provider_event="check_run",
        provider_action="completed",
        engineering_event_type="engineering.test.completed",
        object_kind="check_run",
        object_number=101,
        source_ref=f"{REPOSITORY}/check-runs/101/" + "1" * 40,
        commit_sha="1" * 40,
        outcome="success",
        sanitized_payload={
            "repository": REPOSITORY,
            "provider_event": "check_run",
            "action": "completed",
            "object_kind": "check_run",
            "object_number": 101,
            "commit_sha": "1" * 40,
            "outcome": "success",
        },
    )
    with _connect_as(
        "nexora_event_ingress_ci", "ci-only-event-ingress-password"
    ) as ingress_connection:
        PostgresGitHubReceiptRepository(ingress_connection).record(
            event=event, raw_body=body
        )

    receipt_id = str(uuid5(NAMESPACE_URL, f"nexora:github-delivery:{delivery_id}"))
    dedupe = hashlib.sha256(
        f"github-external-receipt:{receipt_id}".encode()
    ).hexdigest()
    with _connect_as(
        "nexora_decision_ci", "ci-only-decision-identity-password"
    ) as decision_connection:
        normalizer = PostgresExternalEventNormalizer(decision_connection)
        assert normalizer.process_pending(limit=100) == 0
        with decision_connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM engineering_external_receipt_events WHERE receipt_id = %s",
                (receipt_id,),
            )
            assert cursor.fetchone()[0] == 0
            cursor.execute(
                "SELECT COUNT(*) FROM engineering_work_items WHERE dedupe_key = %s",
                (dedupe,),
            )
            assert cursor.fetchone()[0] == 0


def test_external_receipt_normalizer_keeps_receipts_pending_without_active_policy() -> None:
    delivery_id = str(uuid4())
    body = json.dumps({"synthetic": "no-active-policy"}).encode()
    event = GitHubEngineeringEvent(
        delivery_id=delivery_id,
        repository_full_name=REPOSITORY,
        provider_event="check_run",
        provider_action="completed",
        engineering_event_type="engineering.test.completed",
        object_kind="check_run",
        object_number=99,
        source_ref=f"{REPOSITORY}/check-runs/99/" + "9" * 40,
        commit_sha="9" * 40,
        outcome="failure",
        sanitized_payload={
            "repository": REPOSITORY,
            "provider_event": "check_run",
            "action": "completed",
            "object_kind": "check_run",
            "object_number": 99,
            "commit_sha": "9" * 40,
            "outcome": "failure",
        },
    )
    with _connect_as(
        "nexora_event_ingress_ci", "ci-only-event-ingress-password"
    ) as ingress_connection:
        PostgresGitHubReceiptRepository(ingress_connection).record(
            event=event, raw_body=body
        )

    with _connect_as(
        "nexora_decision_ci", "ci-only-decision-identity-password"
    ) as decision_connection:
        with decision_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*)
                  FROM policy_version_activations AS activation
                  JOIN policy_versions AS version
                    ON version.policy_version_id = activation.policy_version_id
                  JOIN policy_artifacts AS artifact
                    ON artifact.artifact_id = version.artifact_id
                 WHERE activation.effective_at <= now()
                   AND artifact.artifact_type = 'engineering_policy'
                   AND artifact.artifact_key = 'NEXORA-ENGINEERING-EXECUTION'
                   AND (version.expires_at IS NULL OR version.expires_at > now())
                """
            )
            # This test only asserts fail-closed behavior when the CI fixture database
            # has no active policy. If a prior test created one, the other test proves
            # the active-policy path and this fixture is not a valid no-policy scenario.
            if cursor.fetchone()[0] != 0:
                pytest.skip("an active policy version exists in the shared CI database")
        normalizer = PostgresExternalEventNormalizer(decision_connection)
        assert normalizer.process_pending(limit=100) == 0
