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



def test_persistent_execution_requires_approved_policy_and_is_idempotent() -> None:
    import psycopg
    from psycopg.types.json import Jsonb

    from control_plane.postgres_execution import PostgresMockExecutionGateway

    request_id = uuid4()
    workflow_id = uuid4()
    definition_id = uuid4()
    artifact_id = uuid4()
    policy_version_id = uuid4()
    proposal_id = uuid4()
    governance_approval_id = uuid4()
    execution_approval_id = uuid4()
    grant_id = uuid4()
    actor = f"requester-{uuid4()}"
    approver = f"approver-{uuid4()}"
    action = "mock.record_test_event"

    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO policy_artifacts
                    (artifact_id, artifact_type, artifact_key, owner_id, classification)
                VALUES (%s, 'business_policy', %s, 'governance', 'internal')
                """,
                (artifact_id, f"EXEC-{artifact_id}"),
            )
            cursor.execute(
                """
                INSERT INTO policy_versions
                    (policy_version_id, artifact_id, version, status, effective_at,
                     content, checksum_sha256, created_by)
                VALUES (%s, %s, '1.0.0', 'in_review', now() - interval '2 minutes',
                        %s, %s, 'policy-author')
                """,
                (
                    policy_version_id,
                    artifact_id,
                    Jsonb({"allowed_actions": [action]}),
                    "b" * 64,
                ),
            )
            cursor.execute(
                """
                INSERT INTO governance_change_proposals
                    (proposal_id, artifact_id, proposed_version_id, requested_by,
                     rationale, impact_assessment)
                VALUES (%s, %s, %s, 'policy-author', 'test policy approval', %s)
                """,
                (proposal_id, artifact_id, policy_version_id, Jsonb({"risk": "low"})),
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
                        'approved', 'approve test policy', %s, %s)
                """,
                (
                    governance_approval_id,
                    str(proposal_id),
                    approver,
                    policy_version_id,
                    grant_id,
                ),
            )
            cursor.execute(
                """
                INSERT INTO policy_version_activations
                    (activation_id, proposal_id, policy_version_id, approval_id,
                     activated_by, effective_at)
                VALUES (%s, %s, %s, %s, %s, now() - interval '1 minute')
                """,
                (
                    uuid4(),
                    proposal_id,
                    policy_version_id,
                    governance_approval_id,
                    approver,
                ),
            )
            cursor.execute(
                """
                INSERT INTO workflow_definitions
                    (workflow_definition_id, workflow_key, version, status,
                     definition, checksum_sha256)
                VALUES (%s, %s, '1.0.0', 'approved', %s, %s)
                """,
                (
                    definition_id,
                    f"exec-test-{definition_id}",
                    Jsonb({"states": ["approved"]}),
                    "c" * 64,
                ),
            )
            cursor.execute(
                """
                INSERT INTO workflow_instances
                    (workflow_instance_id, workflow_definition_id, current_state,
                     version, subject_id, created_by)
                VALUES (%s, %s, 'approved', 4, %s, %s)
                """,
                (workflow_id, definition_id, str(request_id), actor),
            )
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, policy_version_id, authority_grant_id)
                VALUES (%s, 'execution_request', %s, %s, %s,
                        'approved', 'approve mock execution', %s, %s)
                """,
                (
                    execution_approval_id,
                    str(request_id),
                    actor,
                    approver,
                    policy_version_id,
                    grant_id,
                ),
            )

        gateway = PostgresMockExecutionGateway(connection)
        kwargs = {
            "execution_request_id": str(request_id),
            "idempotency_key": f"idem-{request_id}",
            "actor_id": actor,
            "action_key": action,
            "workflow_instance_id": str(workflow_id),
            "approval_id": str(execution_approval_id),
            "payload": {"test": True},
        }
        result = gateway.execute(**kwargs)
        assert result.status == "simulated"
        assert result.reason == "mock_adapter_only"
        assert result.output == {"accepted_action": action, "input": {"test": True}}

        replay = gateway.execute(**kwargs)
        assert replay == result
        with pytest.raises(ValueError, match="idempotency_key_reused"):
            gateway.execute(**{**kwargs, "payload": {"test": False}})

        # A newly activated version supersedes the old approval's policy binding.
        superseding_policy_version_id = uuid4()
        superseding_proposal_id = uuid4()
        superseding_governance_approval_id = uuid4()
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO policy_versions
                    (policy_version_id, artifact_id, version, status, effective_at,
                     content, checksum_sha256, created_by)
                VALUES (%s, %s, '2.0.0', 'in_review', now() - interval '10 seconds',
                        %s, %s, 'policy-author')
                """,
                (
                    superseding_policy_version_id,
                    artifact_id,
                    Jsonb({"allowed_actions": [action]}),
                    "d" * 64,
                ),
            )
            cursor.execute(
                """
                INSERT INTO governance_change_proposals
                    (proposal_id, artifact_id, proposed_version_id, prior_version_id,
                     requested_by, rationale, impact_assessment)
                VALUES (%s, %s, %s, %s, 'policy-author',
                        'supersede execution test policy', %s)
                """,
                (
                    superseding_proposal_id,
                    artifact_id,
                    superseding_policy_version_id,
                    policy_version_id,
                    Jsonb({"risk": "low"}),
                ),
            )
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, policy_version_id, authority_grant_id)
                VALUES (%s, 'governance_change', %s, 'policy-author', %s,
                        'approved', 'approve superseding policy', %s, %s)
                """,
                (
                    superseding_governance_approval_id,
                    str(superseding_proposal_id),
                    approver,
                    superseding_policy_version_id,
                    grant_id,
                ),
            )
            cursor.execute(
                """
                INSERT INTO policy_version_activations
                    (activation_id, proposal_id, policy_version_id, approval_id,
                     activated_by, effective_at)
                VALUES (%s, %s, %s, %s, %s, now() - interval '1 second')
                """,
                (
                    uuid4(),
                    superseding_proposal_id,
                    superseding_policy_version_id,
                    superseding_governance_approval_id,
                    approver,
                ),
            )

        stale_request_id = uuid4()
        stale_workflow_id = uuid4()
        stale_approval_id = uuid4()
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO workflow_instances
                    (workflow_instance_id, workflow_definition_id, current_state,
                     version, subject_id, created_by)
                VALUES (%s, %s, 'approved', 1, %s, %s)
                """,
                (stale_workflow_id, definition_id, str(stale_request_id), actor),
            )
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, policy_version_id, authority_grant_id)
                VALUES (%s, 'execution_request', %s, %s, %s,
                        'approved', 'stale policy approval', %s, %s)
                """,
                (
                    stale_approval_id,
                    str(stale_request_id),
                    actor,
                    approver,
                    policy_version_id,
                    grant_id,
                ),
            )
        stale = gateway.execute(
            execution_request_id=str(stale_request_id),
            idempotency_key=f"idem-{stale_request_id}",
            actor_id=actor,
            action_key=action,
            workflow_instance_id=str(stale_workflow_id),
            approval_id=str(stale_approval_id),
            payload={"test": "superseded"},
        )
        assert stale.status == "blocked"
        assert stale.reason == "approved_policy_not_current"

        second_request_id = uuid4()
        second_workflow_id = uuid4()
        second_approval_id = uuid4()
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO workflow_instances
                    (workflow_instance_id, workflow_definition_id, current_state,
                     version, subject_id, created_by)
                VALUES (%s, %s, 'approved', 1, %s, %s)
                """,
                (second_workflow_id, definition_id, str(second_request_id), actor),
            )
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, policy_version_id, authority_grant_id)
                VALUES (%s, 'execution_request', %s, %s, %s,
                        'approved', 'approve before revocation', %s, %s)
                """,
                (
                    second_approval_id,
                    str(second_request_id),
                    actor,
                    approver,
                    policy_version_id,
                    grant_id,
                ),
            )
            cursor.execute(
                """
                INSERT INTO governance_authority_revocations
                    (revocation_id, authority_grant_id, revoked_by, reason)
                VALUES (%s, %s, 'governance-admin', 'revoke before execution test')
                """,
                (uuid4(), grant_id),
            )

        blocked = gateway.execute(
            execution_request_id=str(second_request_id),
            idempotency_key=f"idem-{second_request_id}",
            actor_id=actor,
            action_key=action,
            workflow_instance_id=str(second_workflow_id),
            approval_id=str(second_approval_id),
            payload={"test": "revoked"},
        )
        assert blocked.status == "blocked"
        assert blocked.reason == "approval_authority_inactive"

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM execution_results WHERE execution_request_id = %s",
                (request_id,),
            )
            assert cursor.fetchone()[0] == 1



def test_crm_pipeline_metrics_are_aggregated_without_decrypting_personal_data() -> None:
    import psycopg

    lead_id = uuid4()
    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO crm_leads
                    (lead_id, source_system, source_event_id, source_channel,
                     caller_e164_ciphertext, dialed_number_ciphertext,
                     enquiry_text_ciphertext, request_fingerprint,
                     classification, provenance)
                VALUES (%s, 'twilio', %s, 'inbound_voice',
                        %s, %s, %s, %s, 'personal', %s)
                """,
                (
                    lead_id,
                    f"metrics-{lead_id}",
                    b"synthetic-caller-ciphertext",
                    b"synthetic-dialed-ciphertext",
                    b"synthetic-enquiry-ciphertext",
                    "f" * 64,
                    '{"source":"integration-test"}',
                ),
            )
        from integrations.crm.postgres import PostgresCrmLeadIntake

        repository = PostgresCrmLeadIntake(
            connection,
            protector=None,
            fingerprinter=None,
        )
        metrics = repository.metrics()
        assert metrics["total"] >= 1
        assert metrics["needs_review"] >= 1
        assert metrics["total"] == (
            metrics["needs_review"]
            + metrics["in_progress"]
            + metrics["qualified"]
            + metrics["closed"]
        )
        assert metrics["unassigned"] >= 1
