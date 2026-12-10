"""Governed Composio execution gateway.

This is deliberately separate from the mock-only gateway. It requires a persisted
workflow, a matching independently-approved decision, an active authority grant,
an effective policy version, an allowlisted action, and a scoped active connection.
The network call is made outside a database transaction. Uncertain outcomes are
never automatically replayed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from control_plane.persistence import PostgresApprovalReader
from control_plane.postgres_audit import PostgresAuditSink
from integrations.composio.client import (
    ComposioClient,
    ComposioExecutionRejected,
    ComposioExecutionUncertain,
)
from integrations.composio.registry import ComposioActionRegistry


@dataclass(frozen=True, slots=True)
class ComposioExecutionResult:
    execution_request_id: str
    status: str
    reason: str
    provider_execution_id: str | None = None
    provider_http_status: int | None = None
    result_sha256: str | None = None


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


class ComposioExecutionGateway:
    """Run only pre-approved Composio actions against an organization-owned account."""

    def __init__(
        self,
        connection: Any,
        *,
        client: ComposioClient,
        registry: ComposioActionRegistry,
    ) -> None:
        self._connection = connection
        self._client = client
        self._registry = registry
        self._approvals = PostgresApprovalReader(connection)
        self._audit = PostgresAuditSink(connection, source_system="nexora-composio")

    def execute(
        self,
        *,
        execution_request_id: str,
        idempotency_key: str,
        actor_id: str,
        organization_id: str,
        action_key: str,
        composio_connection_id: str,
        workflow_instance_id: str,
        approval_id: str,
        arguments: dict[str, Any],
    ) -> ComposioExecutionResult:
        request_uuid = UUID(execution_request_id)
        organization_uuid = UUID(organization_id)
        connection_uuid = UUID(composio_connection_id)
        workflow_uuid = UUID(workflow_instance_id)
        approval_uuid = UUID(approval_id)

        if not all((idempotency_key, actor_id, action_key)):
            raise ValueError("composio_execution_identity_required")

        action, validated_arguments = self._registry.resolve(action_key, arguments)
        arguments_hash = _sha256(validated_arguments)
        request_body = {
            "action_key": action_key,
            "actor_id": actor_id,
            "organization_id": str(organization_uuid),
            "composio_connection_id": str(connection_uuid),
            "workflow_instance_id": str(workflow_uuid),
            "approval_id": str(approval_uuid),
            "arguments_sha256": arguments_hash,
        }
        request_hash = _sha256(request_body)
        redacted_payload = {
            "action_key": action_key,
            "organization_id": str(organization_uuid),
            "composio_connection_id": str(connection_uuid),
            "workflow_instance_id": str(workflow_uuid),
            "approval_id": str(approval_uuid),
            "argument_names": sorted(validated_arguments),
            "arguments_sha256": arguments_hash,
        }

        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO execution_requests
                        (execution_request_id, idempotency_key, action_key, requested_by,
                         workflow_instance_id, approval_id, request_payload, status,
                         composio_connection_id, composio_tool_slug, arguments_sha256)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s, %s)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    """,
                    (
                        request_uuid,
                        idempotency_key,
                        action_key,
                        actor_id,
                        workflow_uuid,
                        approval_uuid,
                        Jsonb(redacted_payload),
                        connection_uuid,
                        action.tool_slug,
                        arguments_hash,
                    ),
                )
                cursor.execute(
                    """
                    SELECT execution_request_id, action_key, requested_by,
                           workflow_instance_id, approval_id, request_payload,
                           status, arguments_sha256, attempted_at
                      FROM execution_requests
                     WHERE idempotency_key = %s
                     FOR UPDATE
                    """,
                    (idempotency_key,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise RuntimeError("composio_request_persistence_failed")

                (
                    stored_id,
                    stored_action,
                    stored_actor,
                    stored_workflow,
                    stored_approval,
                    stored_payload,
                    stored_status,
                    stored_arguments_hash,
                    attempted_at,
                ) = row
                if (
                    str(stored_id) != str(request_uuid)
                    or stored_action != action_key
                    or stored_actor != actor_id
                    or str(stored_workflow) != str(workflow_uuid)
                    or str(stored_approval) != str(approval_uuid)
                    or stored_arguments_hash != arguments_hash
                    or _sha256(stored_payload) != _sha256(redacted_payload)
                    or request_hash != _sha256(request_body)
                ):
                    raise ValueError("composio_idempotency_key_reused_with_different_request")

                if stored_status != "pending":
                    if stored_status == "running" or (
                        stored_status == "pending" and attempted_at is not None
                    ):
                        return self._mark_reconciliation_required(
                            cursor,
                            request_uuid,
                            actor_id,
                            action_key,
                            "prior_attempt_outcome_uncertain",
                        )
                    return self._existing_result(cursor, request_uuid, stored_status)

                # Connection is resolved from the database, never from client-supplied
                # toolkit slug, Composio user ID, provider token, or arbitrary account.
                cursor.execute(
                    """
                    SELECT toolkit_slug, composio_user_id, status
                      FROM composio_connections
                     WHERE composio_connection_id = %s
                       AND organization_id = %s
                     FOR SHARE
                    """,
                    (connection_uuid, organization_uuid),
                )
                connection_row = cursor.fetchone()
                if (
                    connection_row is None
                    or connection_row[0] != action.toolkit_slug
                    or connection_row[2] != "active"
                    or not connection_row[1]
                ):
                    return self._block(
                        cursor, request_uuid, actor_id, action_key,
                        "composio_connection_missing_inactive_or_out_of_scope",
                    )
                composio_user_id = connection_row[1]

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
                if approval is None or approval.policy_version_id is None:
                    return self._block(
                        cursor, request_uuid, actor_id, action_key,
                        "matching_persisted_approval_or_policy_missing",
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
                authority = cursor.fetchone()
                if (
                    authority is None
                    or authority[0] != "governance_approver"
                    or authority[1] not in {"execution_request", "*"}
                    or approval.decided_by == actor_id
                ):
                    return self._block(
                        cursor, request_uuid, actor_id, action_key,
                        "approval_authority_inactive_or_not_independent",
                    )

                cursor.execute(
                    """
                    SELECT pv.content
                      FROM policy_versions AS pv
                      JOIN policy_version_activations AS pva
                        ON pva.policy_version_id = pv.policy_version_id
                     WHERE pv.policy_version_id = %s
                       AND pv.status = 'approved'
                       AND (pv.expires_at IS NULL OR pv.expires_at > now())
                       AND pva.effective_at <= now()
                     ORDER BY pva.effective_at DESC
                     LIMIT 1
                    """,
                    (UUID(approval.policy_version_id),),
                )
                policy_row = cursor.fetchone()
                if policy_row is None:
                    return self._block(
                        cursor, request_uuid, actor_id, action_key,
                        "approved_policy_not_effective",
                    )
                allowed_actions = policy_row[0].get("allowed_actions", [])
                if action_key not in allowed_actions:
                    return self._block(
                        cursor, request_uuid, actor_id, action_key,
                        "action_not_in_approved_policy",
                    )

                # Commit "running" before the remote call. A crash or timeout after this
                # point can never cause a blind duplicate send/submit/payment.
                cursor.execute(
                    """
                    UPDATE execution_requests
                       SET status = 'running', attempted_at = now()
                     WHERE execution_request_id = %s AND status = 'pending'
                    """,
                    (request_uuid,),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("composio_execution_state_compare_and_swap_failed")

        try:
            response = self._client.execute(
                tool_slug=action.tool_slug,
                connected_account_id=self._get_external_account_id(connection_uuid),
                user_id=composio_user_id,
                arguments=validated_arguments,
                version=action.version,
            )
        except ComposioExecutionRejected as error:
            return self._finalize_failure(
                request_uuid,
                actor_id,
                action_key,
                status="failed",
                reason=error.code,
                provider_http_status=error.provider_status,
            )
        except ComposioExecutionUncertain as error:
            return self._finalize_failure(
                request_uuid,
                actor_id,
                action_key,
                status="reconciliation_required",
                reason=error.code,
                provider_http_status=error.provider_status,
            )
        except Exception:
            # Unknown adapter/runtime exceptions are ambiguous. Never retry automatically.
            return self._finalize_failure(
                request_uuid,
                actor_id,
                action_key,
                status="reconciliation_required",
                reason="composio_unexpected_execution_error",
                provider_http_status=None,
            )

        result_digest = _sha256(response.body.get("data", {}))
        provider_id = response.body.get("log_id")
        provider_id = str(provider_id)[:200] if provider_id is not None else None
        result_payload = {
            "status": "completed",
            "action_key": action_key,
            "data_sha256": result_digest,
            "redacted": True,
        }
        result_checksum = _sha256(result_payload)

        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO execution_results
                        (execution_result_id, execution_request_id, adapter_key,
                         result_payload, result_checksum_sha256, provider_execution_id,
                         provider_http_status, output_redacted)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, true)
                    ON CONFLICT (execution_request_id) DO NOTHING
                    """,
                    (
                        uuid4(),
                        request_uuid,
                        f"composio.{action_key}",
                        Jsonb(result_payload),
                        result_checksum,
                        provider_id,
                        response.http_status,
                    ),
                )
                cursor.execute(
                    """
                    UPDATE execution_requests
                       SET status = 'completed', completed_at = now()
                     WHERE execution_request_id = %s AND status = 'running'
                    """,
                    (request_uuid,),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("composio_completion_compare_and_swap_failed")
                self._append_activity(
                    cursor,
                    actor_id,
                    request_uuid,
                    action_key,
                    "composio.execution.completed",
                    {"provider_execution_id": provider_id, "result_sha256": result_digest},
                )

        return ComposioExecutionResult(
            str(request_uuid),
            "completed",
            "composio_action_completed",
            provider_id,
            response.http_status,
            result_digest,
        )

    def _get_external_account_id(self, connection_uuid: UUID) -> str:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT connected_account_id FROM composio_connections "
                "WHERE composio_connection_id = %s AND status = 'active'",
                (connection_uuid,),
            )
            row = cursor.fetchone()
        if row is None:
            raise RuntimeError("composio_connection_no_longer_active")
        return row[0]

    def _block(
        self, cursor: Any, request_id: UUID, actor_id: str, action_key: str, reason: str
    ) -> ComposioExecutionResult:
        cursor.execute(
            "UPDATE execution_requests SET status = 'blocked', last_error_code = %s "
            "WHERE execution_request_id = %s AND status = 'pending'",
            (reason, request_id),
        )
        self._append_activity(
            cursor, actor_id, request_id, action_key, "composio.execution.blocked",
            {"reason": reason},
        )
        return ComposioExecutionResult(str(request_id), "blocked", reason)

    def _mark_reconciliation_required(
        self, cursor: Any, request_id: UUID, actor_id: str, action_key: str, reason: str
    ) -> ComposioExecutionResult:
        cursor.execute(
            """
            UPDATE execution_requests
               SET status = 'reconciliation_required', last_error_code = %s
             WHERE execution_request_id = %s AND status = 'running'
            """,
            (reason, request_id),
        )
        self._append_activity(
            cursor, actor_id, request_id, action_key,
            "composio.execution.reconciliation_required", {"reason": reason},
        )
        return ComposioExecutionResult(str(request_id), "reconciliation_required", reason)

    def _finalize_failure(
        self,
        request_id: UUID,
        actor_id: str,
        action_key: str,
        *,
        status: str,
        reason: str,
        provider_http_status: int | None,
    ) -> ComposioExecutionResult:
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE execution_requests
                       SET status = %s, last_error_code = %s, completed_at = now()
                     WHERE execution_request_id = %s AND status = 'running'
                    """,
                    (status, reason, request_id),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("composio_failure_compare_and_swap_failed")
                self._append_activity(
                    cursor,
                    actor_id,
                    request_id,
                    action_key,
                    f"composio.execution.{status}",
                    {"reason": reason, "provider_http_status": provider_http_status},
                )
        return ComposioExecutionResult(
            str(request_id), status, reason, provider_http_status=provider_http_status
        )

    def _existing_result(
        self, cursor: Any, request_id: UUID, status: str
    ) -> ComposioExecutionResult:
        cursor.execute(
            """
            SELECT provider_execution_id, provider_http_status, result_payload
              FROM execution_results
             WHERE execution_request_id = %s
            """,
            (request_id,),
        )
        row = cursor.fetchone()
        provider_id = str(row[0]) if row and row[0] is not None else None
        http_status = row[1] if row else None
        digest = row[2].get("data_sha256") if row and isinstance(row[2], dict) else None
        reason = "composio_action_completed" if status == "completed" else status
        if status == "running":
            return ComposioExecutionResult(
                str(request_id), "reconciliation_required", "prior_attempt_outcome_uncertain"
            )
        return ComposioExecutionResult(
            str(request_id), status, reason, provider_id, http_status, digest
        )

    def _append_activity(
        self,
        cursor: Any,
        actor_id: str,
        request_id: UUID,
        action_key: str,
        event_type: str,
        metadata: dict[str, Any],
    ) -> None:
        audit_id = uuid4()
        self._audit.append(
            event_id=str(audit_id),
            event_type=event_type,
            actor_id=actor_id,
            payload={
                "execution_request_id": str(request_id),
                "action_key": action_key,
                "metadata": metadata,
            },
        )
        cursor.execute(
            """
            INSERT INTO activity_log
                (activity_id, audit_event_id, source_system, actor_type, actor_id,
                 event_type, entity_type, entity_id, summary, metadata)
            VALUES (%s, %s, 'composio', 'composio', %s, %s,
                    'execution_request', %s, %s, %s)
            """,
            (
                uuid4(),
                audit_id,
                actor_id,
                event_type,
                request_id,
                event_type.replace(".", " "),
                Jsonb(metadata),
            ),
        )
