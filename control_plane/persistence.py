"""PostgreSQL-backed approval and workflow persistence primitives."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from control_plane.workflow import _TRANSITIONS, WorkflowState


class WorkflowNotFoundError(LookupError):
    """Raised when a workflow instance does not exist."""


class WorkflowConcurrencyError(RuntimeError):
    """Raised when the caller's expected workflow version is stale."""


@dataclass(frozen=True, slots=True)
class PersistedTransition:
    instance_id: str
    from_state: WorkflowState
    to_state: WorkflowState
    version: int
    transition_id: str


class PostgresWorkflowRepository:
    """Atomically changes workflow state and appends its transition event."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def transition(
        self,
        *,
        instance_id: str,
        target: WorkflowState,
        actor_id: str,
        evidence: dict[str, Any],
        expected_version: int,
    ) -> PersistedTransition:
        if not actor_id:
            raise ValueError("workflow_actor_required")
        transition_id = uuid4()
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT current_state, version
                      FROM workflow_instances
                     WHERE workflow_instance_id = %s
                     FOR UPDATE
                    """,
                    (UUID(instance_id),),
                )
                row = cursor.fetchone()
                if row is None:
                    raise WorkflowNotFoundError(instance_id)
                current = WorkflowState(row[0])
                current_version = row[1]
                if current_version != expected_version:
                    raise WorkflowConcurrencyError("stale_workflow_version")
                if target not in _TRANSITIONS.get(current, frozenset()):
                    raise ValueError(f"invalid_transition:{current.value}->{target.value}")
                next_version = current_version + 1
                cursor.execute(
                    """
                    UPDATE workflow_instances
                       SET current_state = %s, version = %s, updated_at = now()
                     WHERE workflow_instance_id = %s AND version = %s
                    """,
                    (target.value, next_version, UUID(instance_id), current_version),
                )
                if cursor.rowcount != 1:
                    raise WorkflowConcurrencyError("workflow_compare_and_swap_failed")
                from psycopg.types.json import Jsonb

                cursor.execute(
                    """
                    INSERT INTO workflow_transition_events
                        (transition_id, workflow_instance_id, from_state, to_state,
                         actor_id, evidence)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        transition_id,
                        UUID(instance_id),
                        current.value,
                        target.value,
                        actor_id,
                        Jsonb(evidence),
                    ),
                )
        return PersistedTransition(
            instance_id, current, target, next_version, str(transition_id)
        )


class PostgresApprovalRepository:
    """Records decisions only when PostgreSQL validates a trusted authority grant."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def record_decision(
        self,
        *,
        subject_type: str,
        subject_id: str,
        requested_by: str,
        decided_by: str,
        decision: str,
        rationale: str,
        authority_grant_id: str,
        approval_id: str | None = None,
    ) -> str:
        if decision not in {"approved", "rejected"}:
            raise ValueError("invalid_approval_decision")
        if not all((subject_type, subject_id, requested_by, decided_by, rationale,
                    authority_grant_id)):
            raise ValueError("approval_fields_required")
        record_id = UUID(approval_id) if approval_id else uuid4()
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO approval_decisions
                        (approval_id, subject_type, subject_id, requested_by, decided_by,
                         decision, rationale, authority_grant_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        record_id, subject_type, subject_id, requested_by, decided_by,
                        decision, rationale, UUID(authority_grant_id),
                    ),
                )
        return str(record_id)



@dataclass(frozen=True, slots=True)
class PersistedApproval:
    approval_id: str
    subject_type: str
    subject_id: str
    requested_by: str
    decided_by: str
    authority_grant_id: str
    policy_version_id: str | None
    decided_at: Any


class PostgresApprovalReader:
    """Reads immutable approvals only when their execution binding matches exactly."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def get_approved_decision(
        self,
        *,
        approval_id: str,
        subject_type: str,
        subject_id: str,
        requested_by: str,
    ) -> PersistedApproval | None:
        if not all((approval_id, subject_type, subject_id, requested_by)):
            raise ValueError("approval_lookup_fields_required")
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT approval_id, subject_type, subject_id, requested_by,
                       decided_by, authority_grant_id, policy_version_id, decided_at
                  FROM approval_decisions
                 WHERE approval_id = %s
                   AND subject_type = %s
                   AND subject_id = %s
                   AND requested_by = %s
                   AND decision = 'approved'
                   AND authority_grant_id IS NOT NULL
                """,
                (UUID(approval_id), subject_type, subject_id, requested_by),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return PersistedApproval(
            approval_id=str(row[0]),
            subject_type=row[1],
            subject_id=row[2],
            requested_by=row[3],
            decided_by=row[4],
            authority_grant_id=str(row[5]),
            policy_version_id=str(row[6]) if row[6] is not None else None,
            decided_at=row[7],
        )
