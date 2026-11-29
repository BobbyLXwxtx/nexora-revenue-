"""Append-only PostgreSQL persistence for decisions, assumptions and swarm work."""

from __future__ import annotations

from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from control_plane.decision_engine import DecisionRequest, DecisionResult
from integrations.shared.database_identity import verify_database_identity


def _json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return _json_value(asdict(value))
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_json_value(item) for item in value)
    return value


@dataclass(frozen=True, slots=True)
class EngineeringWorkItem:
    work_item_id: str
    work_type: str
    title: str
    description: str
    source_ref: str
    decision_id: str | None
    policy_version_id: str
    artifact_digest: str
    priority_score: float
    confidence_score: int
    risk_score: int
    current_state: str
    last_actor_id: str | None
    created_at: datetime


class PostgresDecisionLedger:
    """Store immutable evaluation evidence using a dedicated decision service identity."""

    def __init__(self, connection: Any) -> None:
        verify_database_identity(
            connection, expected_service_role="nexora_decision_runtime"
        )
        from control_plane.postgres_audit import PostgresAuditSink

        self._connection = connection
        self._audit = PostgresAuditSink(
            connection, source_system="nexora-decision-engine", schema_version="1.0"
        )

    def record_decision(
        self, *, request: DecisionRequest, result: DecisionResult
    ) -> None:
        if request.decision_id != result.decision_id:
            raise ValueError("decision_request_result_id_mismatch")
        from psycopg.types.json import Jsonb

        request_snapshot = _json_value(request)
        result_snapshot = _json_value(result.to_dict())
        decision_uuid = UUID(request.decision_id)
        with self._connection.transaction():
            inserted = None
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO decision_evaluations
                        (decision_id, requester_id, action_key, target_environment,
                         policy_version_id, artifact_digest, confidence_score, risk_score,
                         impact_score, cost_score, policy_compliance_score, recommendation,
                         execute_allowed, result_snapshot, request_snapshot)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (decision_id) DO NOTHING
                    RETURNING decision_id
                    """,
                    (
                        decision_uuid,
                        request.requester_id,
                        request.action.value,
                        request.environment.value,
                        request.policy_version_id,
                        request.artifact_digest,
                        result.confidence_score,
                        result.risk_score,
                        result.impact_score,
                        result.cost_score,
                        result.policy_compliance_score,
                        result.recommendation.value,
                        result.execute_allowed,
                        Jsonb(result_snapshot),
                        Jsonb(request_snapshot),
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(
                        """
                        SELECT requester_id, action_key, target_environment,
                               policy_version_id, artifact_digest, confidence_score,
                               risk_score, impact_score, cost_score,
                               policy_compliance_score, recommendation, execute_allowed,
                               result_snapshot, request_snapshot
                          FROM decision_evaluations
                         WHERE decision_id = %s
                         FOR SHARE
                        """,
                        (decision_uuid,),
                    )
                    existing = cursor.fetchone()
                    expected = (
                        request.requester_id,
                        request.action.value,
                        request.environment.value,
                        request.policy_version_id,
                        request.artifact_digest,
                        result.confidence_score,
                        result.risk_score,
                        result.impact_score,
                        result.cost_score,
                        result.policy_compliance_score,
                        result.recommendation.value,
                        result.execute_allowed,
                        result_snapshot,
                        request_snapshot,
                    )
                    if existing is None or tuple(existing) != expected:
                        raise ValueError("decision_id_reused_with_different_content")
            if inserted is not None:
                self._audit.append(
                    event_id=str(uuid4()),
                    event_type="decision.evaluated",
                    actor_id=request.requester_id,
                    payload={
                        "decision_id": request.decision_id,
                        "action": request.action.value,
                        "recommendation": result.recommendation.value,
                        "confidence_score": result.confidence_score,
                        "risk_score": result.risk_score,
                        "policy_version_id": request.policy_version_id,
                        "artifact_digest": request.artifact_digest,
                    },
                )

    def record_assumption(self, *, record) -> None:
        assumption_uuid = UUID(record.assumption_id)
        expected = (
            UUID(record.decision_id),
            record.topic,
            record.scope,
            record.reason,
            record.decision,
            record.source_ref,
            record.confidence_score,
            record.policy_version_id,
            record.artifact_digest,
            record.created_by,
            record.created_at,
        )
        with self._connection.transaction():
            inserted = None
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO assumption_records
                        (assumption_id, decision_id, topic, scope, reason, decision_text,
                         source_ref, confidence_score, policy_version_id, artifact_digest,
                         created_by, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (assumption_id) DO NOTHING
                    RETURNING assumption_id
                    """,
                    (assumption_uuid, *expected),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(
                        """
                        SELECT decision_id, topic, scope, reason, decision_text,
                               source_ref, confidence_score, policy_version_id,
                               artifact_digest, created_by, created_at
                          FROM assumption_records
                         WHERE assumption_id = %s
                         FOR SHARE
                        """,
                        (assumption_uuid,),
                    )
                    existing = cursor.fetchone()
                    if existing is None or tuple(existing) != expected:
                        raise ValueError("assumption_id_reused_with_different_content")
            if inserted is not None:
                self._audit.append(
                    event_id=str(uuid4()),
                    event_type="decision.assumption_recorded",
                    actor_id=record.created_by,
                    payload={
                        "assumption_id": record.assumption_id,
                        "decision_id": record.decision_id,
                        "topic": record.topic,
                        "source_ref": record.source_ref,
                        "confidence_score": record.confidence_score,
                        "policy_version_id": record.policy_version_id,
                    },
                )

    def record_cycle(
        self,
        *,
        cycle_id: str,
        trigger_source: str,
        policy_version_id: str,
        started_at: datetime,
        completed_at: datetime,
        status: str,
        observations_reviewed: int,
        decisions_recorded: int,
        work_items_ensured: int,
        summary: dict[str, Any],
        actor_id: str = "system:autonomous-cycle",
    ) -> None:
        from psycopg.types.json import Jsonb

        if started_at.tzinfo is None or completed_at.tzinfo is None:
            raise ValueError("cycle_timestamps_must_be_timezone_aware")
        if completed_at < started_at:
            raise ValueError("cycle_completion_precedes_start")
        counts = (observations_reviewed, decisions_recorded, work_items_ensured)
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0
            for value in counts
        ):
            raise ValueError("cycle_counts_must_be_nonnegative_integers")
        if trigger_source not in {"interval", "event", "manual_replay"}:
            raise ValueError("cycle_trigger_source_invalid")
        if status not in {"completed", "partial", "failed"}:
            raise ValueError("cycle_status_invalid")

        cycle_uuid = UUID(cycle_id)
        normalized_summary = _json_value(summary)
        expected = (
            trigger_source,
            policy_version_id,
            status,
            observations_reviewed,
            decisions_recorded,
            work_items_ensured,
            normalized_summary,
        )
        with self._connection.transaction():
            inserted = None
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO autonomous_cycle_runs
                        (cycle_id, trigger_source, policy_version_id, started_at,
                         completed_at, status, observations_reviewed, decisions_recorded,
                         work_items_ensured, summary)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (cycle_id) DO NOTHING
                    RETURNING cycle_id
                    """,
                    (
                        cycle_uuid,
                        trigger_source,
                        policy_version_id,
                        started_at,
                        completed_at,
                        status,
                        observations_reviewed,
                        decisions_recorded,
                        work_items_ensured,
                        Jsonb(normalized_summary),
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(
                        """
                        SELECT trigger_source, policy_version_id, status,
                               observations_reviewed, decisions_recorded, work_items_ensured,
                               summary
                          FROM autonomous_cycle_runs
                         WHERE cycle_id = %s
                         FOR SHARE
                        """,
                        (cycle_uuid,),
                    )
                    existing = cursor.fetchone()
                    if existing is None or tuple(existing) != expected:
                        raise ValueError("cycle_id_reused_with_different_content")
            if inserted is not None:
                self._audit.append(
                    event_id=str(uuid4()),
                    event_type="engineering.autonomous_cycle.completed",
                    actor_id=actor_id,
                    payload={
                        "cycle_id": cycle_id,
                        "trigger_source": trigger_source,
                        "status": status,
                        "observations_reviewed": observations_reviewed,
                        "decisions_recorded": decisions_recorded,
                        "work_items_ensured": work_items_ensured,
                        "policy_version_id": policy_version_id,
                    },
                )

    def create_work_item(
        self,
        *,
        work_item_id: str,
        dedupe_key: str,
        work_type: str,
        title: str,
        description: str,
        source_ref: str,
        decision_id: str | None,
        policy_version_id: str,
        artifact_digest: str,
        priority_score: float,
        confidence_score: int,
        risk_score: int,
    ) -> tuple[str, bool]:
        if not dedupe_key or not title or not description or not source_ref:
            raise ValueError("engineering_work_item_provenance_required")
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO engineering_work_items
                        (work_item_id, dedupe_key, work_type, title, description,
                         source_ref, decision_id, policy_version_id, artifact_digest,
                         priority_score, confidence_score, risk_score)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (dedupe_key) DO NOTHING
                    RETURNING work_item_id
                    """,
                    (
                        UUID(work_item_id),
                        dedupe_key,
                        work_type,
                        title,
                        description,
                        source_ref,
                        UUID(decision_id) if decision_id else None,
                        policy_version_id,
                        artifact_digest,
                        priority_score,
                        confidence_score,
                        risk_score,
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(
                        """
                        SELECT work_item_id, work_type, title, description, source_ref,
                               decision_id, policy_version_id, artifact_digest,
                               priority_score, confidence_score, risk_score
                          FROM engineering_work_items
                         WHERE dedupe_key = %s
                         FOR SHARE
                        """,
                        (dedupe_key,),
                    )
                    existing = cursor.fetchone()
                    expected = (
                        work_type,
                        title,
                        description,
                        source_ref,
                        UUID(decision_id) if decision_id else None,
                        policy_version_id,
                        artifact_digest,
                        priority_score,
                        confidence_score,
                        risk_score,
                    )
                    actual = (
                        *tuple(existing[1:8]),
                        float(existing[8]),
                        existing[9],
                        existing[10],
                    ) if existing is not None else None
                    if actual != expected:
                        raise ValueError("work_item_dedupe_key_reused_with_different_content")
                    return str(existing[0]), False
            self._audit.append(
                event_id=str(uuid4()),
                event_type="engineering.work_item.created",
                actor_id="system:decision-engine",
                payload={
                    "work_item_id": work_item_id,
                    "work_type": work_type,
                    "source_ref": source_ref,
                    "decision_id": decision_id,
                    "priority_score": priority_score,
                    "confidence_score": confidence_score,
                    "risk_score": risk_score,
                    "policy_version_id": policy_version_id,
                },
            )
        return work_item_id, True

    def list_work_items(
        self,
        *,
        states: tuple[str, ...] = (
            "queued", "triaged", "approved", "in_progress",
            "validating", "review", "blocked",
        ),
        limit: int = 50,
    ) -> tuple[EngineeringWorkItem, ...]:
        allowed_states = {
            "queued", "triaged", "approved", "in_progress",
            "validating", "review", "blocked", "merged",
            "completed", "reverted", "rejected",
        }
        if (
            not states
            or len(states) != len(set(states))
            or not set(states).issubset(allowed_states)
        ):
            raise ValueError("engineering_work_item_states_invalid")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("engineering_work_item_limit_invalid")

        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT wi.work_item_id, wi.work_type, wi.title, wi.description,
                       wi.source_ref, wi.decision_id, wi.policy_version_id,
                       wi.artifact_digest, wi.priority_score, wi.confidence_score,
                       wi.risk_score, COALESCE(latest.to_state, 'queued'),
                       latest.actor_id, wi.created_at
                  FROM engineering_work_items AS wi
                  LEFT JOIN LATERAL (
                      SELECT event.to_state, event.actor_id
                        FROM engineering_work_item_events AS event
                       WHERE event.work_item_id = wi.work_item_id
                       ORDER BY event.created_at DESC, event.event_id DESC
                       LIMIT 1
                  ) AS latest ON TRUE
                 WHERE COALESCE(latest.to_state, 'queued') = ANY(%s)
                 ORDER BY wi.priority_score DESC, wi.created_at ASC
                 LIMIT %s
                """,
                (list(states), limit),
            )
            rows = cursor.fetchall()
        return tuple(
            EngineeringWorkItem(
                work_item_id=str(row[0]),
                work_type=row[1],
                title=row[2],
                description=row[3],
                source_ref=row[4],
                decision_id=str(row[5]) if row[5] is not None else None,
                policy_version_id=row[6],
                artifact_digest=row[7],
                priority_score=float(row[8]),
                confidence_score=row[9],
                risk_score=row[10],
                current_state=row[11],
                last_actor_id=row[12],
                created_at=row[13],
            )
            for row in rows
        )

    def claim_next_work_item(
        self,
        *,
        worker_id: str,
        evidence_ref: str,
    ) -> EngineeringWorkItem | None:
        """Atomically claim the highest-priority queued task for a worker.

        Claims only move queued -> triaged. This method grants no review, merge,
        approval, completion or production authority.
        """
        if not worker_id.startswith("agent:") or len(worker_id) > 128:
            raise ValueError("engineering_worker_identity_invalid")
        if (
            not evidence_ref.startswith("engineering-cycle:")
            or len(evidence_ref) > 512
        ):
            raise ValueError("engineering_claim_evidence_reference_invalid")

        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtext('nexora:engineering-work-queue'), 0)"
                )
                cursor.execute(
                    """
                    SELECT wi.work_item_id, wi.work_type, wi.title, wi.description,
                           wi.source_ref, wi.decision_id, wi.policy_version_id,
                           wi.artifact_digest, wi.priority_score, wi.confidence_score,
                           wi.risk_score, wi.created_at
                      FROM engineering_work_items AS wi
                      LEFT JOIN LATERAL (
                          SELECT event.to_state
                            FROM engineering_work_item_events AS event
                           WHERE event.work_item_id = wi.work_item_id
                           ORDER BY event.created_at DESC, event.event_id DESC
                           LIMIT 1
                      ) AS latest ON TRUE
                     WHERE COALESCE(latest.to_state, 'queued') = 'queued'
                     ORDER BY wi.priority_score DESC, wi.created_at ASC
                     LIMIT 1
                    """
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                work_item_id = row[0]
                cursor.execute(
                    """
                    INSERT INTO engineering_work_item_events
                        (event_id, work_item_id, from_state, to_state, actor_id,
                         evidence_ref, policy_version_id, artifact_digest)
                    VALUES (%s, %s, 'queued', 'triaged', %s, %s, %s, %s)
                    """,
                    (
                        uuid4(),
                        work_item_id,
                        worker_id,
                        evidence_ref,
                        row[6],
                        row[7],
                    ),
                )
            self._audit.append(
                event_id=str(uuid4()),
                event_type="engineering.work_item.claimed",
                actor_id=worker_id,
                payload={
                    "work_item_id": str(work_item_id),
                    "evidence_ref": evidence_ref,
                    "policy_version_id": row[6],
                },
            )
        return EngineeringWorkItem(
            work_item_id=str(row[0]),
            work_type=row[1],
            title=row[2],
            description=row[3],
            source_ref=row[4],
            decision_id=str(row[5]) if row[5] is not None else None,
            policy_version_id=row[6],
            artifact_digest=row[7],
            priority_score=float(row[8]),
            confidence_score=row[9],
            risk_score=row[10],
            current_state="triaged",
            last_actor_id=worker_id,
            created_at=row[11],
        )

    def record_work_item_transition(
        self,
        *,
        event_id: str,
        work_item_id: str,
        from_state: str,
        to_state: str,
        actor_id: str,
        evidence_ref: str,
        policy_version_id: str,
        artifact_digest: str,
    ) -> None:
        event_uuid = UUID(event_id)
        work_uuid = UUID(work_item_id)
        expected = (
            work_uuid,
            from_state,
            to_state,
            actor_id,
            evidence_ref,
            policy_version_id,
            artifact_digest,
        )
        with self._connection.transaction():
            inserted = None
            with self._connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s), 1)",
                    (str(event_uuid),),
                )
                cursor.execute(
                    """
                    SELECT work_item_id, from_state, to_state, actor_id,
                           evidence_ref, policy_version_id, artifact_digest
                      FROM engineering_work_item_events
                     WHERE event_id = %s
                     FOR SHARE
                    """,
                    (event_uuid,),
                )
                existing = cursor.fetchone()
                if existing is not None:
                    if tuple(existing) != expected:
                        raise ValueError("work_item_event_id_reused_with_different_content")
                    return
                cursor.execute(
                    """
                    INSERT INTO engineering_work_item_events
                        (event_id, work_item_id, from_state, to_state, actor_id,
                         evidence_ref, policy_version_id, artifact_digest)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING event_id
                    """,
                    (
                        event_uuid,
                        work_uuid,
                        from_state,
                        to_state,
                        actor_id,
                        evidence_ref,
                        policy_version_id,
                        artifact_digest,
                    ),
                )
                inserted = cursor.fetchone()
            if inserted is not None:
                self._audit.append(
                    event_id=str(uuid4()),
                    event_type="engineering.work_item.transitioned",
                    actor_id=actor_id,
                    payload={
                        "event_id": event_id,
                        "work_item_id": work_item_id,
                        "from_state": from_state,
                        "to_state": to_state,
                        "evidence_ref": evidence_ref,
                        "policy_version_id": policy_version_id,
                    },
                )
