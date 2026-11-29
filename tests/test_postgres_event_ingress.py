"""PostgreSQL integration tests for authenticated GitHub webhook receipts."""

from __future__ import annotations

import hashlib
import json
import os
from uuid import uuid4

import pytest

from integrations.engineering.github_webhooks import (
    GitHubEngineeringEvent,
    PostgresGitHubReceiptRepository,
    ReceiptConflict,
)

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="DATABASE_URL is required")
REPOSITORY = "BobbyLXwxtx/nexora-revenue-"


def ingress_connection():
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    values = conninfo_to_dict(DSN)
    values["user"] = "nexora_event_ingress_ci"
    values["password"] = "ci-only-event-ingress-password"
    return psycopg.connect(make_conninfo(**values))


def event(delivery_id: str, *, outcome: str = "success") -> GitHubEngineeringEvent:
    return GitHubEngineeringEvent(
        delivery_id=delivery_id,
        repository_full_name=REPOSITORY,
        provider_event="check_run",
        provider_action="completed",
        engineering_event_type="engineering.test.completed",
        object_kind="check_run",
        object_number=42,
        source_ref=f"{REPOSITORY}/check-runs/42/" + "a" * 40,
        commit_sha="a" * 40,
        outcome=outcome,
        sanitized_payload={
            "repository": REPOSITORY,
            "provider_event": "check_run",
            "action": "completed",
            "object_kind": "check_run",
            "object_number": 42,
            "commit_sha": "a" * 40,
            "outcome": outcome,
        },
    )


def test_ingress_receipt_is_append_only_idempotent_and_audited() -> None:
    delivery_id = str(uuid4())
    body = json.dumps({"synthetic": "signed-delivery"}).encode()
    with ingress_connection() as connection:
        repository = PostgresGitHubReceiptRepository(connection)
        assert repository.record(event=event(delivery_id), raw_body=body) is True
        assert repository.record(event=event(delivery_id), raw_body=body) is False
        with pytest.raises(ReceiptConflict):
            repository.record(
                event=event(delivery_id, outcome="failure"),
                raw_body=b'{"synthetic":"different-delivery"}',
            )
        assert repository._audit.verify() is True
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT provider_event, engineering_event_type, sanitized_payload,
                       payload_sha256
                  FROM engineering_external_event_receipts
                 WHERE delivery_id = %s
                """,
                (delivery_id,),
            )
            row = cursor.fetchone()
            assert row[0] == "check_run"
            assert row[1] == "engineering.test.completed"
            assert row[2]["outcome"] == "success"
            assert row[3] == hashlib.sha256(body).hexdigest()
            cursor.execute(
                "SELECT COUNT(*) FROM engineering_external_event_receipts WHERE delivery_id = %s",
                (delivery_id,),
            )
            assert cursor.fetchone()[0] == 1


def test_event_ingress_identity_cannot_read_decisions_or_crm_data() -> None:
    import psycopg

    with ingress_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT has_table_privilege('nexora_event_ingress', "
                "'engineering_external_event_receipts', 'INSERT')"
            )
            assert cursor.fetchone()[0] is True
            cursor.execute(
                "SELECT has_table_privilege('nexora_event_ingress', "
                "'decision_evaluations', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_table_privilege('nexora_event_ingress', 'crm_leads', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with connection.cursor() as cursor:
                cursor.execute("SELECT * FROM decision_evaluations LIMIT 1")
        connection.rollback()


def test_ingress_receipt_table_cannot_be_updated_or_deleted() -> None:
    import psycopg

    delivery_id = str(uuid4())
    body = b'{"synthetic":"append-only"}'
    with ingress_connection() as connection:
        repository = PostgresGitHubReceiptRepository(connection)
        repository.record(event=event(delivery_id), raw_body=body)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE engineering_external_event_receipts "
                    "SET provider_action = 'tampered' WHERE delivery_id = %s",
                    (delivery_id,),
                )
        connection.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM engineering_external_event_receipts WHERE delivery_id = %s",
                    (delivery_id,),
                )
