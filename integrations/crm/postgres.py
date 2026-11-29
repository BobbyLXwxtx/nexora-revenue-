"""Encrypted PostgreSQL CRM repositories for inbound lead capture and staff operations."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from psycopg.types.json import Jsonb


class FieldProtector(Protocol):
    def protect(self, *, field_name: str, plaintext: str) -> bytes: ...

    def unprotect(self, *, field_name: str, ciphertext: bytes) -> str: ...


class RequestFingerprinter(Protocol):
    def fingerprint(self, *, value: bytes) -> str: ...


@dataclass(frozen=True, slots=True)
class CRMLeadSummary:
    lead_id: str
    status: str
    owner_id: str
    contact_permission_status: str
    version: int
    created_at: datetime
    last_verified_at: datetime | None


@dataclass(frozen=True, slots=True)
class CRMLeadDetail:
    summary: CRMLeadSummary
    caller_e164: str
    dialed_number: str
    enquiry_text: str


class CRMLeadVersionConflict(RuntimeError):
    """Raised when a CRM update uses a stale lead version."""


class AesGcmFieldProtector:
    """AES-256-GCM field encryption. Supply a unique key from a secret manager."""

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("crm_encryption_key_must_be_32_bytes")
        self._key = key

    @classmethod
    def from_base64(cls, encoded_key: str) -> AesGcmFieldProtector:
        try:
            key = base64.b64decode(encoded_key, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("crm_encryption_key_must_be_valid_base64") from exc
        return cls(key)

    def protect(self, *, field_name: str, plaintext: str) -> bytes:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        nonce = os.urandom(12)
        ciphertext = AESGCM(self._key).encrypt(
            nonce, plaintext.encode("utf-8"), field_name.encode("utf-8")
        )
        return nonce + ciphertext

    def unprotect(self, *, field_name: str, ciphertext: bytes) -> str:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if len(ciphertext) < 28:
            raise ValueError("crm_ciphertext_invalid")
        plaintext = AESGCM(self._key).decrypt(
            ciphertext[:12], ciphertext[12:], field_name.encode("utf-8")
        )
        return plaintext.decode("utf-8", errors="strict")


class HmacRequestFingerprinter:
    """Keyed request fingerprint prevents raw PII or dictionary hashes in dedupe metadata."""

    def __init__(self, key: bytes) -> None:
        if len(key) < 32:
            raise ValueError("crm_fingerprint_key_must_be_at_least_32_bytes")
        self._key = key

    def fingerprint(self, *, value: bytes) -> str:
        return hmac.new(self._key, value, hashlib.sha256).hexdigest()


class PostgresCrmLeadIntake:
    """Persistent CRM read/write boundary; call only behind authenticated CRM services."""

    _STATUS_TRANSITIONS = {
        "needs_review": frozenset({"in_progress", "closed"}),
        "in_progress": frozenset({"qualified", "closed"}),
        "qualified": frozenset({"closed"}),
        "closed": frozenset(),
    }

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

    def capture_inbound_enquiry(
        self,
        *,
        provider_event_id: str,
        caller_e164: str,
        dialed_number: str,
        enquiry_text: str,
    ) -> str:
        if not provider_event_id or len(provider_event_id) > 128:
            raise ValueError("invalid_provider_event_id")
        if not self._valid_phone(caller_e164) or not self._valid_phone(dialed_number):
            raise ValueError("phone_number_must_be_e164")
        enquiry = enquiry_text.strip()
        if not enquiry or len(enquiry) > 4000:
            raise ValueError("enquiry_text_length_invalid")

        canonical = (
            provider_event_id.encode()
            + b"\0"
            + caller_e164.encode()
            + b"\0"
            + dialed_number.encode()
            + b"\0"
            + enquiry.encode()
        )
        fingerprint = self._fingerprinter.fingerprint(value=canonical)
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                lead_id = uuid4()
                cursor.execute(
                    """
                    INSERT INTO crm_leads
                        (lead_id, source_system, source_event_id, source_channel,
                         caller_e164_ciphertext, dialed_number_ciphertext,
                         enquiry_text_ciphertext, request_fingerprint,
                         classification, provenance)
                    VALUES (%s, 'twilio', %s, 'inbound_voice', %s, %s, %s, %s,
                            'personal', %s)
                    ON CONFLICT (source_system, source_event_id) DO NOTHING
                    RETURNING lead_id
                    """,
                    (
                        lead_id,
                        provider_event_id,
                        self._protector.protect(
                            field_name="caller_e164", plaintext=caller_e164
                        ),
                        self._protector.protect(
                            field_name="dialed_number", plaintext=dialed_number
                        ),
                        self._protector.protect(
                            field_name="enquiry_text", plaintext=enquiry
                        ),
                        fingerprint,
                        Jsonb(
                            {
                                "provider": "twilio",
                                "provider_event_id": provider_event_id,
                                "source_channel": "inbound_voice",
                                "trust_level": "provider_signature_verified",
                                "collection_purpose": "respond_to_inbound_enquiry",
                            }
                        ),
                    ),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    cursor.execute(
                        """
                        SELECT lead_id, request_fingerprint
                          FROM crm_leads
                         WHERE source_system = 'twilio' AND source_event_id = %s
                         FOR UPDATE
                        """,
                        (provider_event_id,),
                    )
                    existing = cursor.fetchone()
                    if existing is None:
                        raise RuntimeError("crm_idempotency_record_missing")
                    if not hmac.compare_digest(existing[1].strip(), fingerprint):
                        raise ValueError("provider_event_id_reused_with_different_payload")
                    return str(existing[0])

                cursor.execute(
                    """
                    INSERT INTO crm_follow_up_tasks (task_id, lead_id, task_type)
                    VALUES (%s, %s, 'staff_review')
                    """,
                    (uuid4(), lead_id),
                )
                cursor.execute(
                    """
                    INSERT INTO crm_lead_events
                        (event_id, lead_id, event_type, actor_id, payload)
                    VALUES (%s, %s, 'crm.lead.created', 'system:twilio-inbound', %s)
                    """,
                    (
                        uuid5(NAMESPACE_URL, f"nexora:crm-lead-created:{provider_event_id}"),
                        lead_id,
                        Jsonb(
                            {
                                "source_system": "twilio",
                                "source_channel": "inbound_voice",
                                "status": "needs_review",
                                "contact_permission_status": "unknown",
                            }
                        ),
                    ),
                )
                from control_plane.postgres_audit import PostgresAuditSink

                PostgresAuditSink(self._connection).append(
                    event_id=str(
                        uuid5(NAMESPACE_URL, f"nexora:audit:crm-lead:{provider_event_id}")
                    ),
                    event_type="crm.lead.created",
                    actor_id="system:twilio-inbound",
                    payload={
                        "lead_id": str(lead_id),
                        "source_system": "twilio",
                        "source_channel": "inbound_voice",
                        "classification": "personal",
                    },
                )
                return str(lead_id)

    def metrics(self, *, owner_id: str | None = None) -> dict[str, int]:
        """Read aggregate pipeline counts without decrypting or returning lead PII."""
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*)::INTEGER,
                       COUNT(*) FILTER (WHERE status = 'needs_review')::INTEGER,
                       COUNT(*) FILTER (WHERE status = 'in_progress')::INTEGER,
                       COUNT(*) FILTER (WHERE status = 'qualified')::INTEGER,
                       COUNT(*) FILTER (WHERE status = 'closed')::INTEGER,
                       COUNT(*) FILTER (WHERE owner_id = 'sales-operations-queue')::INTEGER
                  FROM crm_leads
                 WHERE (CAST(%s AS TEXT) IS NULL OR owner_id = CAST(%s AS TEXT))
                """,
                (owner_id, owner_id),
            )
            row = cursor.fetchone()
        if row is None or len(row) != 6 or any(value is None for value in row):
            raise RuntimeError("crm_metrics_query_returned_invalid_row")
        return dict(
            zip(
                ("total", "needs_review", "in_progress", "qualified", "closed", "unassigned"),
                (int(value) for value in row),
                strict=True,
            )
        )

    def list_leads(
        self,
        *,
        status: str | None = None,
        owner_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[CRMLeadSummary, ...]:
        if status is not None and status not in self._STATUS_TRANSITIONS:
            raise ValueError("crm_lead_status_invalid")
        if not 1 <= limit <= 100 or offset < 0:
            raise ValueError("crm_pagination_invalid")
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT lead_id, status, owner_id, contact_permission_status,
                       version, created_at, last_verified_at
                  FROM crm_leads
                 WHERE (CAST(%s AS TEXT) IS NULL OR status = CAST(%s AS TEXT))
                   AND (CAST(%s AS TEXT) IS NULL OR owner_id = CAST(%s AS TEXT))
                 ORDER BY created_at DESC, lead_id
                 LIMIT %s OFFSET %s
                """,
                (status, status, owner_id, owner_id, limit, offset),
            )
            rows = cursor.fetchall()
        return tuple(self._summary(row) for row in rows)

    def get_lead(self, *, lead_id: str) -> CRMLeadDetail | None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT lead_id, status, owner_id, contact_permission_status,
                       version, created_at, last_verified_at,
                       caller_e164_ciphertext, dialed_number_ciphertext,
                       enquiry_text_ciphertext
                  FROM crm_leads WHERE lead_id = %s
                """,
                (UUID(lead_id),),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return CRMLeadDetail(
            summary=self._summary(row[:7]),
            caller_e164=self._protector.unprotect(
                field_name="caller_e164", ciphertext=bytes(row[7])
            ),
            dialed_number=self._protector.unprotect(
                field_name="dialed_number", ciphertext=bytes(row[8])
            ),
            enquiry_text=self._protector.unprotect(
                field_name="enquiry_text", ciphertext=bytes(row[9])
            ),
        )

    def update_lead(
        self,
        *,
        lead_id: str,
        actor_id: str,
        expected_version: int,
        status: str | None = None,
        owner_id: str | None = None,
    ) -> CRMLeadSummary:
        if not actor_id or len(actor_id) > 128:
            raise ValueError("crm_actor_required")
        if expected_version < 1:
            raise ValueError("crm_expected_version_invalid")
        if status is not None and status not in self._STATUS_TRANSITIONS:
            raise ValueError("crm_lead_status_invalid")
        if owner_id is not None and (not owner_id.strip() or len(owner_id) > 128):
            raise ValueError("crm_lead_owner_invalid")

        lead_uuid = UUID(lead_id)
        event_id = uuid4()
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT status, owner_id, version
                      FROM crm_leads WHERE lead_id = %s FOR UPDATE
                    """,
                    (lead_uuid,),
                )
                current = cursor.fetchone()
                if current is None:
                    raise LookupError("crm_lead_not_found")
                old_status, old_owner, current_version = current
                if current_version != expected_version:
                    raise CRMLeadVersionConflict("crm_lead_version_conflict")
                next_status = status or old_status
                next_owner = owner_id.strip() if owner_id is not None else old_owner
                if next_status != old_status and next_status not in self._STATUS_TRANSITIONS[
                    old_status
                ]:
                    raise ValueError("crm_lead_status_transition_invalid")
                if next_status == old_status and next_owner == old_owner:
                    raise ValueError("crm_lead_update_has_no_changes")
                cursor.execute(
                    """
                    UPDATE crm_leads
                       SET status = %s, owner_id = %s, version = version + 1
                     WHERE lead_id = %s AND version = %s
                    RETURNING lead_id, status, owner_id, contact_permission_status,
                              version, created_at, last_verified_at
                    """,
                    (next_status, next_owner, lead_uuid, expected_version),
                )
                updated = cursor.fetchone()
                if updated is None:
                    raise CRMLeadVersionConflict("crm_lead_version_conflict")
                cursor.execute(
                    """
                    INSERT INTO crm_lead_events
                        (event_id, lead_id, event_type, actor_id, payload)
                    VALUES (%s, %s, 'crm.lead.updated', %s, %s)
                    """,
                    (
                        event_id,
                        lead_uuid,
                        actor_id,
                        Jsonb(
                            {
                                "previous_status": old_status,
                                "new_status": next_status,
                                "previous_owner": old_owner,
                                "new_owner": next_owner,
                                "version": updated[4],
                            }
                        ),
                    ),
                )
                from control_plane.postgres_audit import PostgresAuditSink

                PostgresAuditSink(self._connection).append(
                    event_id=str(event_id),
                    event_type="crm.lead.updated",
                    actor_id=actor_id,
                    payload={
                        "lead_id": str(lead_uuid),
                        "previous_status": old_status,
                        "new_status": next_status,
                        "version": updated[4],
                    },
                )
        return self._summary(updated)

    @staticmethod
    def _summary(row: tuple[Any, ...]) -> CRMLeadSummary:
        return CRMLeadSummary(
            lead_id=str(row[0]),
            status=row[1],
            owner_id=row[2],
            contact_permission_status=row[3],
            version=row[4],
            created_at=row[5],
            last_verified_at=row[6],
        )

    @staticmethod
    def _valid_phone(value: str) -> bool:
        return bool(re.fullmatch(r"\+[1-9]\d{7,14}", value))


class PostgresTwilioCallAudit:
    """Idempotent call-event adapter; event payloads intentionally exclude caller PII."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def append_call_event(
        self, *, provider_event_id: str, event_type: str, outcome: str
    ) -> None:
        if not provider_event_id or not event_type or not outcome:
            raise ValueError("call_audit_identity_required")
        event_id = uuid5(
            NAMESPACE_URL,
            f"nexora:twilio-call:{provider_event_id}:{event_type}:{outcome}",
        )
        with self._connection.transaction():
            with self._connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO twilio_call_events
                        (event_id, provider_event_id, event_type, outcome)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (provider_event_id, event_type, outcome) DO NOTHING
                    RETURNING event_id
                    """,
                    (event_id, provider_event_id, event_type, outcome),
                )
                inserted = cursor.fetchone()
                if inserted is None:
                    return
                from control_plane.postgres_audit import PostgresAuditSink

                PostgresAuditSink(self._connection).append(
                    event_id=str(event_id),
                    event_type=event_type,
                    actor_id="system:twilio-inbound",
                    payload={
                        "provider": "twilio",
                        "provider_event_id": provider_event_id,
                        "outcome": outcome,
                    },
                )
