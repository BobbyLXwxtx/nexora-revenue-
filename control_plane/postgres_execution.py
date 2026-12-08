"""Database-backed, mock-only execution gateway with fail-closed gates."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from control_plane.persistence import PostgresApprovalReader
from control_plane.postgres_audit import PostgresAuditSink


@dataclass(frozen=True, slots=True)
class PersistentExecutionResult:
    execution_request_id: str
    status: str
    reason: str
    output: dict[str, Any]


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


class PostgresMockExecutionGateway:
    """Executes only a local mock adapter after database-backed governance checks.

    This class deliberately has no network, email, telephony, CRM, or payment adapter.
    Approval identity is only as trustworthy as the separately governed authority
    registry and database login that inserts approval records.
    """

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self._approvals = PostgresApprovalReader(connection)
        self._audit = PostgresAuditSink(connection)

    def execute(
        self,
        *,
        execution_request_id: str,
        idempotency_key: str,
        actor_id: str,
        action_key: str,
        workflow_instance_id: str,
        approval_id: str,
        payload: dict[str, Any],
    ) -> PersistentExecutionResult:
        request_uuid = UUID(execution_request_id)
        workflow_uuid = UUID(workflow_instance_id)
        approval_uuid = UUID(approval_id)
        if not all((idempotency_key, actor_id, action_key)):
            raise ValueError("execution_identity_required")
        request_body = {
            "action_key": action_key,
            "requested_by": actor_id,
            "workflow_instance_id": str(workflow_uuid),
            "approval_id": str(approval_uuid),
            "request_payload": payload,
        }
        payload_hash = _sha256(request_body)

        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO execution_requests
                        (execution_request_id, idempotency_key, action_key, requested_by,
                         workflow_instance_id, approval_id, request_payload, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')
                    ON CONFLICT (idempotency_key) DO NOTHING
                    """,
                    (
                        request_uuid,
                        idempotency_key,
                        action_key,
                        actor_id,
                        workflow_uuid,
                        approval_uuid,
                        Jsonb(payload),
                    ),
                )
                cursor.execute(
                    """
                    SELECT execution_request_id, action_key, requested_by,
                           workflow_instance_id, approval_id, request_payload, status
                      FROM execution_requests
                     WHERE idempotency_key = %s
                     FOR UPDATE
                    """,
                    (idempotency_key,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise RuntimeError("execution_request_persistence_failed")
                (
                    stored_id, stored_action, stored_actor, stored_workflow,
                    stored_approval, stored_payload, status,
                ) = row
                stored_body = {
                    "action_key": stored_action,
                    "requested_by": stored_actor,
                    "workflow_instance_id": str(stored_workflow),
                    "approval_id": str(stored_approval),
                    "request_payload": stored_payload,
                }
                if _sha256(stored_body) != payload_hash or str(stored_id) != str(request_uuid):
                    raise ValueError("idempotency_key_reused_with_different_request")
                if status != "pending":
                    return self._existing_result(cursor, stored_id, status)

                cursor.execute(
                    """
                    SELECT wi.current_state, wi.subject_id, wd.status
                      FROM workflow_instances AS wi
                      JOIN workflow_definitions AS wd
                        ON wd.workflow_definition_id = wi.workflow_definition_id
                     WHERE wi.workflow_instance_id = %s
                     FOR UPDATE OF wi
                    """,
                    (workflow_uuid,),
                )
                workflow_row = cursor.fetchone()
                if (
                    workflow_row is None
                    or workflow_row[0] != "approved"
                    or workflow_row[1] != str(request_uuid)
                    or workflow_row[2] != "approved"
                ):
                    return self._block(
                        cursor, request_uuid, actor_id, action_key,
                        "workflow_not_approved_or_subject_mismatch",
                    )

                approval = self._approvals.get_approved_decision(
                    approval_id=str(approval_uuid),
                    subject_type="execution_request",
                    subject_id=str(request_uuid),
                    requested_by=actor_id,
                )
                if approval is None:
                    return self._block(cursor, request_uuid, actor_id, action_key,
                                       "matching_persisted_approval_missing")

                if approval.policy_version_id is None:
                    return self._block(
                        cursor, request_uuid, actor_id, action_key,
                        "approval_policy_version_missing",
                    )

                cursor.execute(
                    """
                    SELECT g.authority_key, g.scope_key
                      FROM governance_authority_grants AS g
                      LEFT JOIN governance_authority_revocations AS r
                        ON r.authority_grant_id = g.authority_grant_id
                     WHERE g.authority_grant_id = %s
                       AND g.principal_id = %s
                       AND g.valid_from <= now()
                       AND (g.expires_at IS NULL OR g.expires_at > now())
                       AND r.revocation_id IS NULL
                    """,
                    (UUID(approval.authority_grant_id), approval.decided_by),
                )
                authority_row = cursor.fetchone()
                if (
                    authority_row is None
                    or authority_row[0] != "governance_approver"
                    or authority_row[1] not in {"execution_request", "*"}
                ):
                    return self._block(
                        cursor, request_uuid, actor_id, action_key,
                        "approval_authority_inactive",
                    )

                cursor.execute(
                    """
                    SELECT pv.content, pv.expires_at,
                           pva.activation_id = (
                               SELECT latest.activation_id
                                 FROM policy_version_activations AS latest
                                 JOIN policy_versions AS latest_version
                                   ON latest_version.policy_version_id = latest.policy_version_id
                                WHERE latest_version.artifact_id = pv.artifact_id
                                  AND latest.effective_at <= now()
                                ORDER BY latest.effective_at DESC, latest.created_at DESC
                                LIMIT 1
                           ) AS is_current
                      FROM policy_versions AS pv
                      JOIN policy_version_activations AS pva
                        ON pva.policy_version_id = pv.policy_version_id
                     WHERE pv.policy_version_id = %s
                       AND pva.effective_at <= now()
                       AND (pv.expires_at IS NULL OR pv.expires_at > now())
                     ORDER BY pva.effective_at DESC, pva.created_at DESC
                     LIMIT 1
                    """,
                    (UUID(approval.policy_version_id),),
                )
                policy_row = cursor.fetchone()
                if policy_row is None:
                    return self._block(cursor, request_uuid, actor_id, action_key,
                                       "approved_policy_not_effective")
                if not policy_row[2]:
                    return self._block(cursor, request_uuid, actor_id, action_key,
                                       "approved_policy_not_current")
                policy_content = policy_row[0]
                allowed_actions = policy_content.get("allowed_actions", [])
                if action_key not in allowed_actions:
                    return self._block(cursor, request_uuid, actor_id, action_key,
                                       "action_not_in_approved_policy")

                # The only available adapter is a deterministic, side-effect-free mock.
                output = {"accepted_action": action_key, "input": payload}
                result_checksum = _sha256(output)
                cursor.execute(
                    """
                    INSERT INTO execution_results
                        (execution_result_id, execution_request_id, adapter_key,
                         result_payload, result_checksum_sha256)
                    VALUES (%s, %s, 'mock.record_test_event', %s, %s)
                    """,
                    (uuid4(), request_uuid, Jsonb(output), result_checksum),
                )
                cursor.execute(
                    "UPDATE execution_requests SET status = 'simulated' "
                    "WHERE execution_request_id = %s AND status = 'pending'",
                    (request_uuid,),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("execution_status_compare_and_swap_failed")
                self._audit.append(
                    event_id=str(uuid4()),
                    event_type="execution.simulated",
                    actor_id=actor_id,
                    payload={
                        "execution_request_id": str(request_uuid),
                        "action_key": action_key,
                        "approval_id": str(approval_uuid),
                        "policy_version_id": approval.policy_version_id,
                        "result_checksum_sha256": result_checksum,
                    },
                )
                return PersistentExecutionResult(
                    str(request_uuid), "simulated", "mock_adapter_only", output
                )

    @staticmethod
    def _existing_result(cursor: Any, request_id: UUID, status: str) -> PersistentExecutionResult:
        cursor.execute(
            "SELECT result_payload FROM execution_results WHERE execution_request_id = %s",
            (request_id,),
        )
        row = cursor.fetchone()
        output = row[0] if row else {}
        reason = "mock_adapter_only" if status == "simulated" else status
        return PersistentExecutionResult(str(request_id), status, reason, output)

    def _block(
        self,
        cursor: Any,
        request_id: UUID,
        actor_id: str,
        action_key: str,
        reason: str,
    ) -> PersistentExecutionResult:
        cursor.execute(
            "UPDATE execution_requests SET status = 'blocked' "
            "WHERE execution_request_id = %s AND status = 'pending'",
            (request_id,),
        )
        self._audit.append(
            event_id=str(uuid4()),
            event_type="execution.blocked",
            actor_id=actor_id,
            payload={
                "execution_request_id": str(request_id),
                "action_key": action_key,
                "reason": reason,
            },
        )
        return PersistentExecutionResult(str(request_id), "blocked", reason, {})
