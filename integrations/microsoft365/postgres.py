"""PostgreSQL consent, template, suppression, and draft-outbox persistence."""

from __future__ import annotations

import hmac
from typing import Any
from uuid import uuid4

from psycopg.types.json import Jsonb

from integrations.crm.postgres import FieldProtector, RequestFingerprinter
from integrations.microsoft365.drafts import (
    ApprovedEmailTemplate,
    DraftReservation,
)


class PostgresEmailGovernanceRepository:
    """Trusted persistence adapter for approved templates and Outlook draft lifecycle."""

    def __init__(
        self,
        connection: Any,
        *,
        protector: FieldProtector,
        fingerprinter: RequestFingerprinter,
    ) -> None:
        self._connection = connection
        self._protector = protector
        self._fingerprinter = fingerprinter

    def get_approved_template(
        self, *, template_key: str, version: str
    ) -> ApprovedEmailTemplate:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT t.template_id, t.template_key, t.version, t.subject_template,
                       t.body_template, t.allowed_variables, t.checksum_sha256
                  FROM approved_email_templates t
                  JOIN policy_versions p
                    ON p.policy_version_id = t.policy_version_id
                  JOIN policy_version_activations a
                    ON a.policy_version_id = p.policy_version_id
                  JOIN approval_decisions d
                    ON d.approval_id = t.approval_id
                   AND d.subject_type = 'email_template'
                   AND d.subject_id = t.template_id::text
                   AND d.policy_version_id = p.policy_version_id
                   AND d.decision = 'approved'
                 WHERE t.template_key = %s
                   AND t.version = %s
                   AND a.effective_at <= now()
                   AND (p.expires_at IS NULL OR p.expires_at > now())
                """,
                (template_key, version),
            )
            row = cursor.fetchone()
        if row is None:
            raise LookupError("approved_email_template_not_found_or_inactive")
        allowed = row[5]
        if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
            raise ValueError("approved_email_template_variable_schema_invalid")
        return ApprovedEmailTemplate(
            template_id=str(row[0]),
            template_key=row[1],
            version=row[2],
            status="approved",
            subject_template=row[3],
            body_template=row[4],
            allowed_variables=frozenset(allowed),
            checksum_sha256=row[6].strip(),
        )

    def is_suppressed(self, *, recipient: str) -> bool:
        recipient_hash = self._recipient_hash(recipient)
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM email_suppression_records
                     WHERE recipient_email_hmac = %s
                )
                """,
                (recipient_hash,),
            )
            return bool(cursor.fetchone()[0])

    def require_current_consent(
        self,
        *,
        recipient: str,
        purpose: str,
        lead_id: str,
        actor_id: str,
        manager_scope: bool,
    ) -> str:
        recipient_hash = self._recipient_hash(recipient)
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.consent_id
                  FROM email_consent_records c
                  JOIN crm_leads l ON l.lead_id = c.lead_id
                 WHERE c.recipient_email_hmac = %s
                   AND c.purpose = %s
                   AND c.lead_id = %s
                   AND (%s OR l.owner_id = %s)
                   AND c.granted_at <= now()
                   AND (c.expires_at IS NULL OR c.expires_at > now())
                   AND NOT EXISTS (
                       SELECT 1 FROM email_consent_revocations r
                        WHERE r.consent_id = c.consent_id
                   )
                 ORDER BY c.granted_at DESC
                 LIMIT 1
                """,
                (recipient_hash, purpose, lead_id, manager_scope, actor_id),
            )
            row = cursor.fetchone()
        if row is None:
            raise PermissionError("email_consent_evidence_missing_or_inactive")
        return str(row[0])

    def reserve(
        self,
        *,
        idempotency_key: str,
        request_fingerprint: str,
        template: ApprovedEmailTemplate,
        recipient: str,
        consent_id: str,
        purpose: str,
        lead_id: str,
        manager_scope: bool,
        requested_by: str,
    ) -> DraftReservation:
        if not all((idempotency_key, request_fingerprint, purpose, lead_id, requested_by)):
            raise ValueError("email_outbox_reservation_fields_required")
        recipient_hash = self._recipient_hash(recipient)
        encrypted_recipient = self._protector.protect(
            field_name="recipient_email", plaintext=recipient
        )
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (recipient_hash,),
                )
                cursor.execute(
                    """
                    SELECT c.consent_id
                      FROM email_consent_records c
                      JOIN crm_leads l ON l.lead_id = c.lead_id
                     WHERE c.consent_id = %s
                       AND c.recipient_email_hmac = %s
                       AND c.purpose = %s
                       AND c.lead_id = %s
                       AND (%s OR l.owner_id = %s)
                       AND c.granted_at <= now()
                       AND (c.expires_at IS NULL OR c.expires_at > now())
                       AND NOT EXISTS (
                           SELECT 1 FROM email_consent_revocations r
                            WHERE r.consent_id = c.consent_id
                       )
                     FOR SHARE OF c, l
                    """,
                    (consent_id, recipient_hash, purpose, lead_id, manager_scope, requested_by),
                )
                if cursor.fetchone() is None:
                    raise PermissionError("email_consent_evidence_missing_or_inactive")
                cursor.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1 FROM email_suppression_records
                         WHERE recipient_email_hmac = %s
                    )
                    """,
                    (recipient_hash,),
                )
                if cursor.fetchone()[0]:
                    raise PermissionError("email_recipient_suppressed")
                cursor.execute(
                    """
                    SELECT 1
                      FROM approved_email_templates t
                      JOIN policy_versions p
                        ON p.policy_version_id = t.policy_version_id
                      JOIN policy_version_activations a
                        ON a.policy_version_id = p.policy_version_id
                      JOIN approval_decisions d
                        ON d.approval_id = t.approval_id
                       AND d.subject_type = 'email_template'
                       AND d.subject_id = t.template_id::text
                       AND d.policy_version_id = p.policy_version_id
                       AND d.decision = 'approved'
                     WHERE t.template_id = %s
                       AND t.version = %s
                       AND a.effective_at <= now()
                       AND (p.expires_at IS NULL OR p.expires_at > now())
                    """,
                    (template.template_id, template.version),
                )
                if cursor.fetchone() is None:
                    raise PermissionError("approved_email_template_inactive")
                cursor.execute(
                    """
                    INSERT INTO email_draft_outbox
                        (idempotency_key, request_fingerprint, template_id, template_version,
                         recipient_email_ciphertext, recipient_email_hmac, consent_id, purpose,
                         lead_id, requested_by, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
                    ON CONFLICT (idempotency_key) DO NOTHING
                    RETURNING idempotency_key
                    """,
                    (
                        idempotency_key,
                        request_fingerprint,
                        template.template_id,
                        template.version,
                        encrypted_recipient,
                        recipient_hash,
                        consent_id,
                        purpose,
                        lead_id,
                        requested_by,
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(
                        """
                        SELECT request_fingerprint, status, graph_message_id
                          FROM email_draft_outbox
                         WHERE idempotency_key = %s
                         FOR UPDATE
                        """,
                        (idempotency_key,),
                    )
                    existing = cursor.fetchone()
                    if existing is None:
                        raise RuntimeError("email_draft_outbox_record_missing")
                    if not hmac.compare_digest(existing[0].strip(), request_fingerprint):
                        raise ValueError("email_idempotency_key_reused_with_different_request")
                    return DraftReservation(existing[1], existing[2])

                self._append_event(
                    idempotency_key=idempotency_key,
                    event_type="email.draft.reserved",
                    actor_id=requested_by,
                    payload={
                        "template_id": template.template_id,
                        "template_version": template.version,
                        "lead_id": lead_id,
                        "status": "pending",
                    },
                )
                return DraftReservation("reserved")

    def mark_created(self, *, idempotency_key: str, graph_message_id: str) -> None:
        if not graph_message_id:
            raise ValueError("graph_message_id_required")
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT status, graph_message_id
                      FROM email_draft_outbox
                     WHERE idempotency_key = %s
                     FOR UPDATE
                    """,
                    (idempotency_key,),
                )
                current = cursor.fetchone()
                if current is None:
                    raise LookupError("email_draft_outbox_record_missing")
                if current[0] == "created" and current[1] == graph_message_id:
                    return
                if current[0] not in {"pending", "reconciliation_required"}:
                    raise ValueError("email_draft_outbox_state_invalid")
                cursor.execute(
                    """
                    UPDATE email_draft_outbox
                       SET status = 'created', graph_message_id = %s,
                           updated_at = clock_timestamp()
                     WHERE idempotency_key = %s
                    """,
                    (graph_message_id, idempotency_key),
                )
            self._append_event(
                idempotency_key=idempotency_key,
                event_type="email.draft.created",
                actor_id="system:microsoft-graph",
                payload={"status": "created", "graph_message_id": graph_message_id},
            )

    def mark_reconciliation_required(self, *, idempotency_key: str, reason: str) -> None:
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT status FROM email_draft_outbox
                     WHERE idempotency_key = %s FOR UPDATE
                    """,
                    (idempotency_key,),
                )
                current = cursor.fetchone()
                if current is None:
                    raise LookupError("email_draft_outbox_record_missing")
                if current[0] in {"created", "reconciliation_required"}:
                    return
                if current[0] != "pending":
                    raise ValueError("email_draft_outbox_state_invalid")
                cursor.execute(
                    """
                    UPDATE email_draft_outbox
                       SET status = 'reconciliation_required', updated_at = clock_timestamp()
                     WHERE idempotency_key = %s
                    """,
                    (idempotency_key,),
                )
            self._append_event(
                idempotency_key=idempotency_key,
                event_type="email.draft.reconciliation_required",
                actor_id="system:microsoft-graph",
                payload={"status": "reconciliation_required", "reason": reason},
            )

    def mark_failed(self, *, idempotency_key: str, reason: str) -> None:
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT status FROM email_draft_outbox
                     WHERE idempotency_key = %s FOR UPDATE
                    """,
                    (idempotency_key,),
                )
                current = cursor.fetchone()
                if current is None:
                    raise LookupError("email_draft_outbox_record_missing")
                if current[0] == "failed":
                    return
                if current[0] not in {"pending", "reconciliation_required"}:
                    raise ValueError("email_draft_outbox_state_invalid")
                cursor.execute(
                    """
                    UPDATE email_draft_outbox
                       SET status = 'failed', updated_at = clock_timestamp()
                     WHERE idempotency_key = %s
                    """,
                    (idempotency_key,),
                )
            self._append_event(
                idempotency_key=idempotency_key,
                event_type="email.draft.failed",
                actor_id="system:microsoft-graph",
                payload={"status": "failed", "reason": reason},
            )

    def _append_event(
        self,
        *,
        idempotency_key: str,
        event_type: str,
        actor_id: str,
        payload: dict[str, Any],
    ) -> None:
        event_id = uuid4()
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO email_draft_events
                    (event_id, idempotency_key, event_type, actor_id, payload)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (event_id, idempotency_key, event_type, actor_id, Jsonb(payload)),
            )
        from control_plane.postgres_audit import PostgresAuditSink

        PostgresAuditSink(self._connection).append(
            event_id=str(event_id),
            event_type=event_type,
            actor_id=actor_id,
            payload={"idempotency_key": idempotency_key, **payload},
        )

    def _recipient_hash(self, recipient: str) -> str:
        normalized = recipient.strip().lower()
        return self._fingerprinter.fingerprint(
            value=b"email-recipient\0" + normalized.encode("utf-8")
        )
