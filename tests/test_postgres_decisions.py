"""Persistent decision ledger and assumption registry PostgreSQL integration tests."""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from control_plane.assumptions import AssumptionRecord
from control_plane.continuous_cycle import ContinuousCycleRunner, CycleObservation
from control_plane.decision_engine import (
    ActionType,
    ConfidenceEvidence,
    DecisionEngine,
    DecisionRequest,
    GateEvidence,
    GateStatus,
    ReviewerVote,
    RiskEvidence,
    TargetEnvironment,
)
from control_plane.postgres_decisions import PostgresDecisionLedger
from control_plane.postgres_observations import PostgresEngineeringObservationSource

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(DSN is None, reason="DATABASE_URL is required")
DIGEST = "b" * 64
POLICY = "test-policy-v1"


def _decision_connection():
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    params = conninfo_to_dict(DSN)
    params["user"] = "nexora_decision_ci"
    params["password"] = "ci-only-decision-identity-password"
    return psycopg.connect(make_conninfo(**params))


def _request() -> DecisionRequest:
    gates = tuple(
        GateEvidence(
            name=name,
            status=GateStatus.PASS,
            evidence_ref=f"evidence:{name}",
            validator_id=f"validator:{name}",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        for name in ("policy", "architecture", "security", "compliance", "budget", "data")
    )
    roles = ("architect", "security", "qa", "risk", "compliance")
    votes = tuple(
        ReviewerVote(
            role=role,
            principal_id=f"reviewer-{i}",
            approved=True,
            evidence_ref=f"review:{role}",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        for i, role in enumerate(roles)
    )
    return DecisionRequest(
        decision_id=str(uuid4()),
        requester_id="engineering-agent",
        action=ActionType.DOCUMENTATION,
        environment=TargetEnvironment.DEVELOPMENT,
        policy_version_id=POLICY,
        artifact_digest=DIGEST,
        confidence=ConfidenceEvidence(100, 100, 100, 100),
        risk=RiskEvidence(0, 0, 0, 0, 0, 0),
        impact_score=60,
        cost_score=5,
        gates=gates,
        reviewer_votes=votes,
    )


def test_decision_ledger_records_decision_assumption_and_hash_chained_audit() -> None:
    request = _request()
    result = DecisionEngine().evaluate(request)
    with _decision_connection() as connection:
        ledger = PostgresDecisionLedger(connection)
        ledger.record_decision(request=request, result=result)
        ledger.record_decision(request=request, result=result)
        with pytest.raises(ValueError, match="different_content"):
            ledger.record_decision(
                request=replace(request, cost_score=6), result=result
            )
        assumption = AssumptionRecord.create(
            decision_id=request.decision_id,
            topic="local-dashboard-chart-library",
            scope="nonproduction_tooling",
            reason="No charting package is approved in the dependency baseline",
            decision="Use native HTML and CSS for the internal status view",
            source_ref="approved:docs/architecture/ADR-0001-modular-monolith.md",
            confidence_score=96,
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
            created_by="engineering-agent",
        )
        ledger.record_assumption(record=assumption)
        ledger.record_assumption(record=assumption)
        with pytest.raises(ValueError, match="different_content"):
            ledger.record_assumption(
                record=replace(assumption, reason="Different assumption text")
            )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT recommendation, confidence_score, risk_score "
                "FROM decision_evaluations WHERE decision_id = %s",
                (request.decision_id,),
            )
            assert cursor.fetchone() == ("execute", 100, 0)
            cursor.execute(
                "SELECT topic, source_ref FROM assumption_records WHERE assumption_id = %s",
                (assumption.assumption_id,),
            )
            assert cursor.fetchone() == (
                "local-dashboard-chart-library",
                "approved:docs/architecture/ADR-0001-modular-monolith.md",
            )
            cursor.execute(
                """
                SELECT COUNT(*) FROM audit_events
                 WHERE source_system = 'nexora-decision-engine'
                   AND event_type IN ('decision.evaluated', 'decision.assumption_recorded')
                   AND (payload->>'decision_id') = %s
                """,
                (request.decision_id,),
            )
            assert cursor.fetchone()[0] == 2
        assert ledger._audit.verify() is True


def test_decision_records_are_append_only_for_decision_runtime() -> None:
    request = _request()
    result = DecisionEngine().evaluate(request)
    import psycopg

    with _decision_connection() as connection:
        ledger = PostgresDecisionLedger(connection)
        ledger.record_decision(request=request, result=result)
        with connection.cursor() as cursor, pytest.raises(psycopg.errors.InsufficientPrivilege):
            cursor.execute(
                "UPDATE decision_evaluations SET recommendation = 'execute' WHERE decision_id = %s",
                (request.decision_id,),
            )
        connection.rollback()
        with connection.cursor() as cursor, pytest.raises(psycopg.errors.InsufficientPrivilege):
            cursor.execute(
                "DELETE FROM decision_evaluations WHERE decision_id = %s",
                (request.decision_id,),
            )


def test_work_items_are_idempotent_and_state_transitions_are_finite() -> None:
    request = _request()
    result = DecisionEngine().evaluate(request)
    work_id = str(uuid4())
    with _decision_connection() as connection:
        ledger = PostgresDecisionLedger(connection)
        ledger.record_decision(request=request, result=result)
        kwargs = {
            "work_item_id": work_id,
            "dedupe_key": f"source:{request.decision_id}:documentation-gap",
            "work_type": "documentation",
            "title": "Document approved dashboard behavior",
            "description": "Record the intended internal status view and its limitations.",
            "source_ref": "decision:" + request.decision_id,
            "decision_id": request.decision_id,
            "policy_version_id": POLICY,
            "artifact_digest": DIGEST,
            "priority_score": 42.5,
            "confidence_score": 100,
            "risk_score": 0,
        }
        assert ledger.create_work_item(**kwargs) == (work_id, True)
        assert ledger.create_work_item(**{**kwargs, "work_item_id": str(uuid4())}) == (
            work_id,
            False,
        )
        with pytest.raises(ValueError, match="different_content"):
            ledger.create_work_item(**{**kwargs, "title": "Changed title"})
        transition_event_id = str(uuid4())
        ledger.record_work_item_transition(
            event_id=transition_event_id,
            work_item_id=work_id,
            from_state="queued",
            to_state="triaged",
            actor_id="engineering-program-manager",
            evidence_ref="triage:run-1",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        ledger.record_work_item_transition(
            event_id=transition_event_id,
            work_item_id=work_id,
            from_state="queued",
            to_state="triaged",
            actor_id="engineering-program-manager",
            evidence_ref="triage:run-1",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        import psycopg

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*) FROM engineering_work_item_events
                 WHERE event_id = %s
                """,
                (transition_event_id,),
            )
            assert cursor.fetchone()[0] == 1
        assert ledger._audit.verify() is True

        with pytest.raises(psycopg.errors.RaiseException, match="state conflict"):
            ledger.record_work_item_transition(
                event_id=str(uuid4()),
                work_item_id=work_id,
                from_state="queued",
                to_state="approved",
                actor_id="engineering-program-manager",
                evidence_ref="triage:run-2",
                policy_version_id=POLICY,
                artifact_digest=DIGEST,
            )
        ledger.record_work_item_transition(
            event_id=str(uuid4()),
            work_item_id=work_id,
            from_state="triaged",
            to_state="in_progress",
            actor_id="agent:backend:worker-02",
            evidence_ref="engineering-cycle:implementation",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        ledger.record_work_item_transition(
            event_id=str(uuid4()),
            work_item_id=work_id,
            from_state="in_progress",
            to_state="validating",
            actor_id="agent:qa:worker-01",
            evidence_ref="engineering-cycle:validation",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        ledger.record_work_item_transition(
            event_id=str(uuid4()),
            work_item_id=work_id,
            from_state="validating",
            to_state="review",
            actor_id="agent:qa:worker-01",
            evidence_ref="engineering-cycle:review-ready",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        with pytest.raises(psycopg.errors.RaiseException, match="independent_approver"):
            ledger.record_work_item_transition(
                event_id=str(uuid4()),
                work_item_id=work_id,
                from_state="review",
                to_state="completed",
                actor_id="agent:qa:worker-01",
                evidence_ref="agent-self-completion",
                policy_version_id=POLICY,
                artifact_digest=DIGEST,
            )



def test_backlog_is_prioritized_and_agent_claims_only_triage_state() -> None:
    request = _request()
    result = DecisionEngine().evaluate(request)
    work_id = str(uuid4())
    with _decision_connection() as connection:
        ledger = PostgresDecisionLedger(connection)
        ledger.record_decision(request=request, result=result)
        ledger.create_work_item(
            work_item_id=work_id,
            dedupe_key=f"source:{request.decision_id}:queued-work",
            work_type="validation",
            title="Run regression validation",
            description="Execute the approved regression test suite and attach results.",
            source_ref="decision:" + request.decision_id,
            decision_id=request.decision_id,
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
            priority_score=68.5,
            confidence_score=100,
            risk_score=0,
        )
        queued = ledger.list_work_items(states=("queued",))
        assert len(queued) == 1
        assert queued[0].work_item_id == work_id
        assert queued[0].current_state == "queued"
        claimed = ledger.claim_next_work_item(
            worker_id="agent:qa:worker-01",
            evidence_ref="engineering-cycle:cycle-test",
        )
        assert claimed is not None
        assert claimed.work_item_id == work_id
        assert claimed.current_state == "triaged"
        assert claimed.last_actor_id == "agent:qa:worker-01"
        assert ledger.claim_next_work_item(
            worker_id="agent:qa:worker-02",
            evidence_ref="engineering-cycle:cycle-test-2",
        ) is None
        assert ledger.list_work_items(states=("queued",)) == ()
        triaged = ledger.list_work_items(states=("triaged",))
        assert len(triaged) == 1
        assert triaged[0].last_actor_id == "agent:qa:worker-01"
        assert ledger._audit.verify() is True




def test_persistent_observation_inbox_deduplicates_claims_and_acknowledges_after_cycle() -> None:
    request = _request()
    safe_assumption = AssumptionRecord.create(
        decision_id=request.decision_id,
        topic="test fixture naming",
        scope="test_fixture",
        reason="The test naming detail is not specified by the approved standard.",
        decision="Use the existing synthetic CI naming convention.",
        source_ref="approved:engineering-standard:test-fixtures:v1",
        confidence_score=96,
        policy_version_id=POLICY,
        artifact_digest=DIGEST,
        created_by="agent:requirements",
    )
    observation = CycleObservation(
        observation_id=str(uuid4()),
        source_ref="engineering-event:github:story-queue-17",
        request=request,
        assumptions=(safe_assumption,),
    )
    with _decision_connection() as connection:
        source = PostgresEngineeringObservationSource(connection)
        ledger = PostgresDecisionLedger(connection)
        identity = {
            "observation": observation,
            "event_type": "engineering.story.created",
            "dedupe_key": "github:story:queue-17:created:v1",
            "publisher_id": "system:engineering:github-webhook",
        }
        observation_id, inserted = source.enqueue(**identity)
        assert inserted is True
        replay_id, inserted = source.enqueue(**identity)
        assert replay_id == observation_id
        assert inserted is False

        held = source.collect_due(limit=10)
        assert len(held) == 1
        with _decision_connection() as second_connection:
            second_source = PostgresEngineeringObservationSource(second_connection)
            with pytest.raises(RuntimeError, match="already_active"):
                second_source.collect_due(limit=10)
        source.release()

        result = ContinuousCycleRunner(
            source=source,
            ledger=ledger,
            max_observations=10,
        ).run_once(trigger_source="event")
        assert result.observations_reviewed == 1
        assert result.decisions_recorded == 1
        assert result.assumptions_recorded == 1
        assert result.status == "completed"

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT event.to_state, event.decision_id
                  FROM engineering_observation_events AS event
                 WHERE event.observation_id = %s
                 ORDER BY event.created_at DESC, event.event_id DESC
                 LIMIT 1
                """,
                (UUID(observation_id),),
            )
            state, decision_id = cursor.fetchone()
            assert state == "acknowledged"
            assert str(decision_id) == request.decision_id
            cursor.execute(
                """
                SELECT COUNT(*) FROM engineering_observations
                 WHERE dedupe_key = %s
                """,
                (identity["dedupe_key"],),
            )
            assert cursor.fetchone()[0] == 1
        assert ledger._audit.verify() is True


def test_observation_inbox_rejects_unregistered_events_and_conflicting_replays() -> None:
    request = _request()
    observation = CycleObservation(
        observation_id=str(uuid4()),
        source_ref="engineering-event:github:story-queue-18",
        request=request,
    )
    with _decision_connection() as connection:
        source = PostgresEngineeringObservationSource(connection)
        with pytest.raises(ValueError, match="event_type_not_registered"):
            source.enqueue(
                observation=observation,
                event_type="engineering.unknown.action",
                dedupe_key="unknown-event",
                publisher_id="system:engineering:github-webhook",
            )
        identity = {
            "observation": observation,
            "event_type": "engineering.story.created",
            "dedupe_key": "github:story:queue-18:created:v1",
            "publisher_id": "system:engineering:github-webhook",
        }
        source.enqueue(**identity)
        changed = CycleObservation(
            observation_id=observation.observation_id,
            source_ref="engineering-event:github:story-queue-18:changed",
            request=request,
        )
        with pytest.raises(ValueError, match="different_content"):
            source.enqueue(**{**identity, "observation": changed})



def test_cycle_run_is_persisted_as_an_immutable_record() -> None:
    started = datetime.now(UTC) - timedelta(minutes=1)
    completed = datetime.now(UTC)
    with _decision_connection() as connection:
        ledger = PostgresDecisionLedger(connection)
        cycle_id = str(uuid4())
        ledger.record_cycle(
            cycle_id=cycle_id,
            trigger_source="interval",
            policy_version_id=POLICY,
            started_at=started,
            completed_at=completed,
            status="completed",
            observations_reviewed=12,
            decisions_recorded=8,
            work_items_ensured=3,
            summary={"source": "synthetic-ci", "new_work_types": ["test_gap"]},
        )
        ledger.record_cycle(
            cycle_id=cycle_id,
            trigger_source="interval",
            policy_version_id=POLICY,
            started_at=started - timedelta(seconds=5),
            completed_at=completed + timedelta(seconds=5),
            status="completed",
            observations_reviewed=12,
            decisions_recorded=8,
            work_items_ensured=3,
            summary={"source": "synthetic-ci", "new_work_types": ["test_gap"]},
        )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT observations_reviewed, decisions_recorded, work_items_ensured "
                "FROM autonomous_cycle_runs WHERE cycle_id = %s",
                (cycle_id,),
            )
            assert cursor.fetchone() == (12, 8, 3)
        assert ledger._audit.verify() is True
