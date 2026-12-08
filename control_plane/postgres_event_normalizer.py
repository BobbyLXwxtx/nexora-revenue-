"""Normalize authenticated external receipts into safe engineering review tasks."""

from __future__ import annotations

import hashlib
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from control_plane.postgres_audit import PostgresAuditSink
from control_plane.postgres_decisions import PostgresDecisionLedger
from integrations.shared.database_identity import verify_database_identity

ENGINEERING_POLICY_ARTIFACT_TYPE = "engineering_policy"
ENGINEERING_POLICY_ARTIFACT_KEY = "NEXORA-ENGINEERING-EXECUTION"

_REVIEW_TASKS = {
    "engineering.story.created": (
        "Review a newly opened GitHub engineering issue",
        "Resolve its approved NEXORA requirement and acceptance criteria.",
    ),
    "engineering.implementation.started": (
        "Validate a GitHub commit against its approved story and ADR",
        (
            "Confirm the commit maps to approved requirements and architecture "
            "before any implementation decision."
        ),
    ),
    "engineering.pr.created": (
        "Review a GitHub pull request against approved engineering intent",
        (
            "Check the approved story, architecture decision, API contract and "
            "security manifest. A GitHub pull request is not permission to merge."
        ),
    ),
    "engineering.code.reviewed": (
        "Review a GitHub review signal against NEXORA approval policy",
        (
            "Treat GitHub review state as external evidence only. Verify distinct "
            "NEXORA reviewer authority and exact artifact/policy binding; never "
            "infer NEXORA approval."
        ),
    ),
    "engineering.test.completed": (
        "Inspect GitHub CI evidence before any code decision",
        (
            "Validate the check run, commit, test scope and immutable evidence. "
            "A passing check is not merge or release authorization."
        ),
    ),
    "engineering.build.completed": (
        "Inspect a GitHub build result before any release decision",
        (
            "Validate workflow identity, artifact digest, provenance and approved "
            "release intent. Do not deploy from this event."
        ),
    ),
}


class PostgresExternalEventNormalizer:
    """Create review-only work for authenticated receipts under a currently active policy.

    The original signed body is never read. Only the sanitized event metadata and its
    SHA-256 receipt digest are used. The output is a backlog review item, never an
    execution request, approval, merge or deployment.
    """

    def __init__(self, connection: Any) -> None:
        verify_database_identity(
            connection, expected_service_role="nexora_decision_runtime"
        )
        self._connection = connection
        self._ledger = PostgresDecisionLedger(connection)
        self._audit = PostgresAuditSink(
            connection,
            source_system="nexora-engineering-event-normalizer",
            schema_version="1.0",
        )

    def process_pending(self, *, limit: int = 50) -> int:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
            raise ValueError("external_receipt_normalization_limit_invalid")

        normalized = 0
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtext('nexora:github-receipt-normalizer'), 0)"
                )
                cursor.execute(
                    """
                    SELECT pv.policy_version_id,
                           (pv.expires_at IS NULL OR pv.expires_at > now())
                      FROM policy_version_activations AS activation
                      JOIN policy_versions AS pv
                        ON pv.policy_version_id = activation.policy_version_id
                      JOIN policy_artifacts AS artifact
                        ON artifact.artifact_id = pv.artifact_id
                     WHERE activation.effective_at <= now()
                       AND artifact.artifact_type = %s
                       AND artifact.artifact_key = %s
                     ORDER BY activation.effective_at DESC, activation.created_at DESC
                     LIMIT 1
                    """,
                    (
                        ENGINEERING_POLICY_ARTIFACT_TYPE,
                        ENGINEERING_POLICY_ARTIFACT_KEY,
                    ),
                )
                active_policy = cursor.fetchone()
                if active_policy is None or not active_policy[1]:
                    # The latest activation is absent or expired; never fall back.
                    return 0
                policy_version_id = str(active_policy[0])
                cursor.execute(
                    """
                    SELECT receipt.receipt_id, receipt.engineering_event_type,
                           receipt.source_ref, receipt.payload_sha256,
                           receipt.repository_full_name, receipt.provider_event,
                           receipt.provider_action, receipt.object_kind,
                           receipt.object_number, receipt.commit_sha, receipt.outcome
                      FROM engineering_external_event_receipts AS receipt
                      LEFT JOIN engineering_external_receipt_events AS normalized
                        ON normalized.receipt_id = receipt.receipt_id
                     WHERE normalized.receipt_id IS NULL
                     ORDER BY receipt.received_at ASC, receipt.receipt_id
                     LIMIT %s
                    """,
                    (limit,),
                )
                rows = cursor.fetchall()

            for row in rows:
                (
                    receipt_id,
                    event_type,
                    source_ref,
                    receipt_digest,
                    repository,
                    provider_event,
                    provider_action,
                    object_kind,
                    object_number,
                    commit_sha,
                    outcome,
                ) = row
                title, description = _REVIEW_TASKS[event_type]
                receipt_id_text = str(receipt_id)
                dedupe_key = hashlib.sha256(
                    f"github-external-receipt:{receipt_id_text}".encode()
                ).hexdigest()
                work_item_id = str(
                    uuid5(NAMESPACE_URL, f"nexora:github-review-work:{receipt_id_text}")
                )
                self._ledger.create_work_item(
                    work_item_id=work_item_id,
                    dedupe_key=dedupe_key,
                    work_type="external_event_review",
                    title=title,
                    description=(
                        f"{description} Source: {source_ref}. "
                        "This task is informational until a human-authorized requirement "
                        "and policy review is completed."
                    ),
                    source_ref=source_ref,
                    decision_id=None,
                    policy_version_id=policy_version_id,
                    artifact_digest=receipt_digest,
                    priority_score=80.0,
                    confidence_score=0,
                    risk_score=100,
                )
                event_id = uuid5(
                    NAMESPACE_URL, f"nexora:github-receipt-normalized:{receipt_id_text}"
                )
                with self._connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO engineering_external_receipt_events
                            (event_id, receipt_id, from_state, to_state, actor_id,
                             evidence_ref, policy_version_id, artifact_digest)
                        VALUES (%s, %s, 'new', 'normalized', %s, %s, %s, %s)
                        """,
                        (
                            event_id,
                            receipt_id,
                            "system:engineering-event-normalizer",
                            source_ref,
                            policy_version_id,
                            receipt_digest,
                        ),
                    )
                self._audit.append(
                    event_id=str(
                        uuid5(NAMESPACE_URL, f"nexora:github-normalizer-audit:{receipt_id_text}")
                    ),
                    event_type="engineering.external_event.normalized",
                    actor_id="system:engineering-event-normalizer",
                    payload={
                        "receipt_id": receipt_id_text,
                        "event_type": event_type,
                        "source_ref": source_ref,
                        "policy_version_id": policy_version_id,
                        "receipt_sha256": receipt_digest,
                        "work_item_id": work_item_id,
                        "metadata": {
                            "repository": repository,
                            "provider_event": provider_event,
                            "provider_action": provider_action,
                            "object_kind": object_kind,
                            "object_number": object_number,
                            "commit_sha": commit_sha,
                            "outcome": outcome,
                        },
                    },
                )
                normalized += 1
        return normalized
