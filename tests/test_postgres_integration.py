"""PostgreSQL integration tests; require a disposable database with migrations applied."""
from __future__ import annotations

import os
from uuid import uuid4

import pytest

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="DATABASE_URL not configured")


def test_authority_grant_controls_persistent_approval_and_is_append_only() -> None:
    import psycopg
    from psycopg.errors import RaiseException

    grant_id = uuid4()
    approval_id = uuid4()
    requester = f"requester-{uuid4()}"
    approver = f"approver-{uuid4()}"
    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO governance_authority_grants
                    (authority_grant_id, principal_id, authority_key, scope_key,
                     granted_by, independently_approved_by, valid_from)
                VALUES (%s, %s, 'governance_approver', 'governance_change',
                        'appointing-officer', 'independent-reviewer', now() - interval '1 minute')
                """,
                (grant_id, approver),
            )
            subject_id = str(uuid4())
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, authority_grant_id)
                VALUES (%s, 'governance_change', %s, %s, %s, 'approved', 'test approval', %s)
                """,
                (approval_id, subject_id, requester, approver, grant_id),
            )
        from control_plane.persistence import PostgresApprovalReader

        reader = PostgresApprovalReader(connection)
        persisted = reader.get_approved_decision(
            approval_id=str(approval_id),
            subject_type="governance_change",
            subject_id=subject_id,
            requested_by=requester,
        )
        assert persisted is not None
        assert persisted.decided_by == approver
        assert reader.get_approved_decision(
            approval_id=str(approval_id),
            subject_type="execution_request",
            subject_id=subject_id,
            requested_by=requester,
        ) is None
        with pytest.raises(RaiseException, match="append-only"):
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE governance_authority_grants SET authority_key = 'admin' "
                        "WHERE authority_grant_id = %s",
                        (grant_id,),
                    )


def test_persistent_workflow_transition_is_atomic_and_versioned() -> None:
    import psycopg
    from psycopg.types.json import Jsonb

    from control_plane.persistence import (
        PostgresWorkflowRepository,
        WorkflowConcurrencyError,
    )
    from control_plane.workflow import WorkflowState

    definition_id = uuid4()
    instance_id = uuid4()
    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO workflow_definitions
                    (workflow_definition_id, workflow_key, version, status,
                     definition, checksum_sha256)
                VALUES (%s, %s, '1.0.0', 'approved', %s, %s)
                """,
                (
                    definition_id,
                    f"test-{definition_id}",
                    Jsonb({"states": ["requested"]}),
                    "a" * 64,
                ),
            )
            cursor.execute(
                """
                INSERT INTO workflow_instances
                    (workflow_instance_id, workflow_definition_id, current_state,
                     version, subject_id, created_by)
                VALUES (%s, %s, 'requested', 1, %s, 'integration-test')
                """,
                (instance_id, definition_id, str(instance_id)),
            )
        repository = PostgresWorkflowRepository(connection)
        result = repository.transition(
            instance_id=str(instance_id),
            target=WorkflowState.POLICY_VALIDATED,
            actor_id="integration-test",
            evidence={"policy_version": "test-1"},
            expected_version=1,
        )
        assert result.version == 2
        assert result.from_state is WorkflowState.REQUESTED
        with pytest.raises(WorkflowConcurrencyError, match="stale_workflow_version"):
            repository.transition(
                instance_id=str(instance_id),
                target=WorkflowState.VALIDATED,
                actor_id="integration-test",
                evidence={},
                expected_version=1,
            )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT current_state, version FROM workflow_instances "
                "WHERE workflow_instance_id = %s",
                (instance_id,),
            )
            assert cursor.fetchone() == ("policy_validated", 2)



def test_expired_and_revoked_authority_grants_cannot_approve() -> None:
    import psycopg
    from psycopg.errors import RaiseException

    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            expired_grant = uuid4()
            expired_approver = f"approver-{uuid4()}"
            cursor.execute(
                """
                INSERT INTO governance_authority_grants
                    (authority_grant_id, principal_id, authority_key, scope_key,
                     granted_by, independently_approved_by, valid_from, expires_at)
                VALUES (%s, %s, 'governance_approver', 'governance_change',
                        'appointing-officer', 'independent-reviewer',
                        now() - interval '2 hours', now() - interval '1 hour')
                """,
                (expired_grant, expired_approver),
            )
            with pytest.raises(RaiseException, match="authority_not_valid_at_decision_time"):
                with connection.transaction():
                    cursor.execute(
                        """
                        INSERT INTO approval_decisions
                            (approval_id, subject_type, subject_id, requested_by, decided_by,
                             decision, rationale, authority_grant_id)
                        VALUES (%s, 'governance_change', %s, %s, %s,
                                'approved', 'expired grant test', %s)
                        """,
                        (
                            uuid4(),
                            str(uuid4()),
                            f"requester-{uuid4()}",
                            expired_approver,
                            expired_grant,
                        ),
                    )

            revoked_grant = uuid4()
            revoked_approver = f"approver-{uuid4()}"
            cursor.execute(
                """
                INSERT INTO governance_authority_grants
                    (authority_grant_id, principal_id, authority_key, scope_key,
                     granted_by, independently_approved_by, valid_from)
                VALUES (%s, %s, 'governance_approver', 'governance_change',
                        'appointing-officer', 'independent-reviewer',
                        now() - interval '1 hour')
                """,
                (revoked_grant, revoked_approver),
            )
            prior_approval_id = uuid4()
            prior_subject_id = str(uuid4())
            prior_requester = f"requester-{uuid4()}"
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, authority_grant_id)
                VALUES (%s, 'governance_change', %s, %s, %s,
                        'approved', 'approved before revocation', %s)
                """,
                (
                    prior_approval_id,
                    prior_subject_id,
                    prior_requester,
                    revoked_approver,
                    revoked_grant,
                ),
            )
            cursor.execute(
                """
                INSERT INTO governance_authority_revocations
                    (revocation_id, authority_grant_id, revoked_by, reason)
                VALUES (%s, %s, 'governance-admin', 'integration test revocation')
                """,
                (uuid4(), revoked_grant),
            )
            cursor.execute(
                "SELECT decision FROM approval_decisions WHERE approval_id = %s",
                (prior_approval_id,),
            )
            assert cursor.fetchone() == ("approved",)
            with pytest.raises(RaiseException, match="authority_revoked_at_decision_time"):
                with connection.transaction():
                    cursor.execute(
                        """
                        INSERT INTO approval_decisions
                            (approval_id, subject_type, subject_id, requested_by, decided_by,
                             decision, rationale, authority_grant_id)
                        VALUES (%s, 'governance_change', %s, %s, %s,
                                'approved', 'revoked grant test', %s)
                        """,
                        (
                            uuid4(),
                            str(uuid4()),
                            f"requester-{uuid4()}",
                            revoked_approver,
                            revoked_grant,
                        ),
                    )



def test_postgres_audit_sink_appends_verifiable_immutable_events() -> None:
    import psycopg
    from psycopg.errors import RaiseException

    from control_plane.postgres_audit import PostgresAuditSink

    first_id = str(uuid4())
    second_id = str(uuid4())
    with psycopg.connect(DSN) as connection:
        sink = PostgresAuditSink(connection)
        first_hash = sink.append(
            event_id=first_id,
            event_type="integration.test.started",
            actor_id="integration-test",
            payload={"case": "audit-chain", "ordinal": 1},
        )
        second_hash = sink.append(
            event_id=second_id,
            event_type="integration.test.completed",
            actor_id="integration-test",
            payload={"case": "audit-chain", "ordinal": 2},
        )
        assert first_hash != second_hash
        assert sink.verify()
        with pytest.raises(RaiseException, match="append-only"):
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE audit_events SET event_type = 'tampered' "
                        "WHERE audit_event_id = %s",
                        (first_id,),
                    )
        assert sink.verify()



def test_postgres_audit_sink_serializes_concurrent_appends() -> None:
    from concurrent.futures import ThreadPoolExecutor

    import psycopg

    from control_plane.postgres_audit import PostgresAuditSink

    event_ids = [str(uuid4()) for _ in range(8)]

    def append_event(event_id: str) -> str:
        with psycopg.connect(DSN) as connection:
            return PostgresAuditSink(connection).append(
                event_id=event_id,
                event_type="integration.concurrent_append",
                actor_id="integration-test",
                payload={"event_id": event_id},
            )

    with ThreadPoolExecutor(max_workers=4) as executor:
        hashes = list(executor.map(append_event, event_ids))

    assert len(set(hashes)) == len(event_ids)
    with psycopg.connect(DSN) as connection:
        assert PostgresAuditSink(connection).verify()
