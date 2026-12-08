"""Persistent, append-only PostgreSQL inbox for autonomous engineering observations."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from control_plane.assumptions import AssumptionRecord
from control_plane.continuous_cycle import CycleObservation
from control_plane.decision_engine import (
    ActionType,
    ConfidenceEvidence,
    DecisionRequest,
    GateEvidence,
    GateStatus,
    ReviewerVote,
    RiskEvidence,
    RiskExposure,
    TargetEnvironment,
)
from control_plane.postgres_decisions import _json_value
from integrations.shared.database_identity import verify_database_identity

ENGINEERING_EVENT_TYPES = frozenset(
    {
        "engineering.story.created",
        "engineering.story.approved",
        "engineering.design.completed",
        "engineering.implementation.started",
        "engineering.pr.created",
        "engineering.code.reviewed",
        "engineering.test.completed",
        "engineering.security.scanned",
        "engineering.build.completed",
        "engineering.deployment.started",
        "engineering.deployment.completed",
        "engineering.incident.opened",
        "engineering.incident.closed",
    }
)


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("observation_timestamp_must_be_timezone_aware")
    return parsed


def _request_from_snapshot(value: dict[str, Any]) -> DecisionRequest:
    confidence = ConfidenceEvidence(**value["confidence"])
    risk_values = dict(value["risk"])
    risk_values["exposures"] = frozenset(
        RiskExposure(item) for item in risk_values.get("exposures", [])
    )
    risk = RiskEvidence(**risk_values)
    gates = tuple(
        GateEvidence(
            name=item["name"],
            status=GateStatus(item["status"]),
            evidence_ref=item.get("evidence_ref"),
            validator_id=item.get("validator_id"),
            policy_version_id=item["policy_version_id"],
            artifact_digest=item["artifact_digest"],
        )
        for item in value["gates"]
    )
    votes = tuple(ReviewerVote(**item) for item in value.get("reviewer_votes", []))
    return DecisionRequest(
        decision_id=value["decision_id"],
        requester_id=value["requester_id"],
        action=ActionType(value["action"]),
        environment=TargetEnvironment(value["environment"]),
        policy_version_id=value["policy_version_id"],
        artifact_digest=value["artifact_digest"],
        confidence=confidence,
        risk=risk,
        impact_score=value["impact_score"],
        cost_score=value["cost_score"],
        gates=gates,
        reviewer_votes=votes,
        missing_requirements=value.get("missing_requirements", False),
        missing_tests=value.get("missing_tests", False),
        missing_documentation=value.get("missing_documentation", False),
        new_domain_logic=value.get("new_domain_logic", False),
        high_complexity=value.get("high_complexity", False),
        failed_validation=value.get("failed_validation", False),
    )


def _assumption_from_snapshot(value: dict[str, Any]) -> AssumptionRecord:
    return AssumptionRecord(
        assumption_id=value["assumption_id"],
        decision_id=value["decision_id"],
        topic=value["topic"],
        scope=value["scope"],
        reason=value["reason"],
        decision=value["decision"],
        source_ref=value["source_ref"],
        confidence_score=value["confidence_score"],
        policy_version_id=value["policy_version_id"],
        artifact_digest=value["artifact_digest"],
        created_by=value["created_by"],
        created_at=_parse_datetime(value["created_at"]),
    )


class PostgresEngineeringObservationSource:
    """Transactional event inbox with one active cycle runner per database.

    A session-level advisory lock serializes collection through acknowledgement.
    If the worker crashes or its connection drops, PostgreSQL releases the lock;
    pending observations remain pending for the next scheduled invocation.
    """

    _LOCK_KEY = "nexora:engineering-cycle-runner"

    def __init__(self, connection: Any) -> None:
        verify_database_identity(
            connection, expected_service_role="nexora_decision_runtime"
        )
        from control_plane.postgres_audit import PostgresAuditSink

        self._connection = connection
        self._audit = PostgresAuditSink(
            connection,
            source_system="nexora-engineering-inbox",
            schema_version="1.0",
        )
        self._locked = False

    def enqueue(
        self,
        *,
        observation: CycleObservation,
        event_type: str,
        dedupe_key: str,
        publisher_id: str,
    ) -> tuple[str, bool]:
        """Append a validated internal engineering event exactly once."""
        from psycopg.types.json import Jsonb

        if event_type not in ENGINEERING_EVENT_TYPES:
            raise ValueError("engineering_event_type_not_registered")
        if (
            not dedupe_key
            or len(dedupe_key) > 256
            or not publisher_id.startswith("system:engineering:")
            or len(publisher_id) > 128
            or not observation.source_ref.startswith("engineering-event:")
        ):
            raise ValueError("engineering_observation_publisher_provenance_invalid")

        request_snapshot = _json_value(observation.request)
        assumptions_snapshot = _json_value(observation.assumptions)
        observation_uuid = UUID(observation.observation_id)
        expected = (
            event_type,
            observation.source_ref,
            publisher_id,
            observation.request.policy_version_id,
            observation.request.artifact_digest,
            request_snapshot,
            assumptions_snapshot,
        )

        with self._connection.transaction():
            inserted = None
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO engineering_observations
                        (observation_id, dedupe_key, event_type, source_ref,
                         publisher_id, policy_version_id, artifact_digest,
                         request_snapshot, assumptions_snapshot)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (dedupe_key) DO NOTHING
                    RETURNING observation_id
                    """,
                    (
                        observation_uuid,
                        dedupe_key,
                        event_type,
                        observation.source_ref,
                        publisher_id,
                        observation.request.policy_version_id,
                        observation.request.artifact_digest,
                        Jsonb(request_snapshot),
                        Jsonb(assumptions_snapshot),
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(
                        """
                        SELECT observation_id, event_type, source_ref, publisher_id,
                               policy_version_id, artifact_digest, request_snapshot,
                               assumptions_snapshot
                          FROM engineering_observations
                         WHERE dedupe_key = %s
                        """,
                        (dedupe_key,),
                    )
                    existing = cursor.fetchone()
                    if existing is None or str(existing[0]) != str(observation_uuid):
                        raise ValueError("engineering_observation_dedupe_key_conflict")
                    if tuple(existing[1:]) != expected:
                        raise ValueError("engineering_observation_reused_with_different_content")
                else:
                    pending_event_id = str(
                        uuid5(NAMESPACE_URL, "nexora:observation-pending:" + str(observation_uuid))
                    )
                    cursor.execute(
                        """
                        INSERT INTO engineering_observation_events
                            (event_id, observation_id, from_state, to_state, decision_id,
                             actor_id, evidence_ref, policy_version_id, artifact_digest)
                        VALUES (%s, %s, 'new', 'pending', NULL, %s, %s, %s, %s)
                        """,
                        (
                            UUID(pending_event_id),
                            observation_uuid,
                            publisher_id,
                            observation.source_ref,
                            observation.request.policy_version_id,
                            observation.request.artifact_digest,
                        ),
                    )
            if inserted is not None:
                self._audit.append(
                    event_id=str(
                        uuid5(NAMESPACE_URL, "nexora:observation-audit:" + str(observation_uuid))
                    ),
                    event_type="engineering.observation.accepted",
                    actor_id=publisher_id,
                    payload={
                        "observation_id": str(observation_uuid),
                        "event_type": event_type,
                        "source_ref": observation.source_ref,
                        "policy_version_id": observation.request.policy_version_id,
                        "artifact_digest": observation.request.artifact_digest,
                    },
                )
        return str(observation_uuid), inserted is not None

    def collect_due(self, *, limit: int) -> tuple[CycleObservation, ...]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("engineering_observation_batch_limit_invalid")
        if self._locked:
            raise RuntimeError("engineering_cycle_source_lock_already_held")

        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_try_advisory_lock(hashtext(%s), 0)",
                    (self._LOCK_KEY,),
                )
                acquired = cursor.fetchone()[0]
                if not acquired:
                    raise RuntimeError("engineering_cycle_runner_already_active")
                self._locked = True
                cursor.execute(
                    """
                    SELECT observation.observation_id, observation.source_ref,
                           observation.request_snapshot, observation.assumptions_snapshot
                      FROM engineering_observations AS observation
                      JOIN LATERAL (
                          SELECT event.to_state
                            FROM engineering_observation_events AS event
                           WHERE event.observation_id = observation.observation_id
                           ORDER BY event.created_at DESC, event.event_id DESC
                           LIMIT 1
                      ) AS latest ON TRUE
                     WHERE latest.to_state = 'pending'
                     ORDER BY observation.created_at ASC, observation.observation_id
                     LIMIT %s
                    """,
                    (limit,),
                )
                rows = cursor.fetchall()

        observations = []
        for observation_id, source_ref, request_snapshot, assumption_snapshots in rows:
            request = _request_from_snapshot(request_snapshot)
            assumptions = tuple(
                _assumption_from_snapshot(item) for item in assumption_snapshots
            )
            observations.append(
                CycleObservation(
                    observation_id=str(observation_id),
                    source_ref=source_ref,
                    request=request,
                    assumptions=assumptions,
                )
            )
        return tuple(observations)

    def acknowledge(self, *, observation_id: str, decision_id: str) -> None:
        if not self._locked:
            raise RuntimeError("engineering_cycle_source_lock_required")
        observation_uuid = UUID(observation_id)
        decision_uuid = UUID(decision_id)
        event_id = uuid5(
            NAMESPACE_URL,
            f"nexora:observation-acknowledged:{observation_uuid}:{decision_uuid}",
        )
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT event.to_state, event.decision_id
                      FROM engineering_observation_events AS event
                     WHERE event.observation_id = %s
                     ORDER BY event.created_at DESC, event.event_id DESC
                     LIMIT 1
                    """,
                    (observation_uuid,),
                )
                latest = cursor.fetchone()
                if latest is None:
                    raise LookupError("engineering_observation_not_found")
                state, current_decision = latest
                if state == "acknowledged":
                    if str(current_decision) != decision_id:
                        raise ValueError("engineering_observation_ack_decision_conflict")
                    return
                if state != "pending":
                    raise ValueError("engineering_observation_not_pending")
                cursor.execute(
                    """
                    INSERT INTO engineering_observation_events
                        (event_id, observation_id, from_state, to_state, decision_id,
                         actor_id, evidence_ref, policy_version_id, artifact_digest)
                    SELECT %s, observation.observation_id, 'pending', 'acknowledged',
                           %s, 'system:autonomous-cycle', %s, observation.policy_version_id,
                           observation.artifact_digest
                      FROM engineering_observations AS observation
                     WHERE observation.observation_id = %s
                    """,
                    (
                        event_id,
                        decision_uuid,
                        f"decision:{decision_uuid}",
                        observation_uuid,
                    ),
                )
            self._audit.append(
                event_id=str(
                    uuid5(NAMESPACE_URL, "nexora:observation-ack-audit:" + str(event_id))
                ),
                event_type="engineering.observation.acknowledged",
                actor_id="system:autonomous-cycle",
                payload={
                    "observation_id": observation_id,
                    "decision_id": decision_id,
                },
            )

    def release(self) -> None:
        if not self._locked:
            return
        try:
            with self._connection.transaction():
                with self._connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_advisory_unlock(hashtext(%s), 0)",
                        (self._LOCK_KEY,),
                    )
                    released = cursor.fetchone()[0]
            if not released:
                raise RuntimeError("engineering_cycle_source_lock_lost")
        finally:
            self._locked = False
