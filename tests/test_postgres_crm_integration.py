"""Persistent CRM lead-intake integration tests; require migrated disposable PostgreSQL."""

from __future__ import annotations

import os
from uuid import uuid4

import pytest

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="DATABASE_URL not configured")


def test_twilio_lead_intake_encrypts_persists_and_deduplicates() -> None:
    import psycopg

    from control_plane.postgres_audit import PostgresAuditSink
    from integrations.crm.postgres import (
        AesGcmFieldProtector,
        HmacRequestFingerprinter,
        PostgresCrmLeadIntake,
    )

    call_sid = f"CA{uuid4().hex}"
    protector = AesGcmFieldProtector(b"e" * 32)
    fingerprinter = HmacRequestFingerprinter(b"f" * 32)
    payload = {
        "provider_event_id": call_sid,
        "caller_e164": "+14035550100",
        "dialed_number": "+14035550200",
        "enquiry_text": "Synthetic furnace service enquiry",
    }
    with psycopg.connect(DSN) as connection:
        intake = PostgresCrmLeadIntake(
            connection, protector=protector, fingerprinter=fingerprinter
        )
        lead_id = intake.capture_inbound_enquiry(**payload)
        replay_id = intake.capture_inbound_enquiry(**payload)
        assert replay_id == lead_id

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT caller_e164_ciphertext, dialed_number_ciphertext,
                       enquiry_text_ciphertext, request_fingerprint,
                       contact_permission_status, status, owner_id, last_verified_at
                  FROM crm_leads WHERE lead_id = %s
                """,
                (lead_id,),
            )
            row = cursor.fetchone()
            assert row is not None
            assert b"+14035550100" not in row[0]
            assert b"+14035550200" not in row[1]
            assert b"Synthetic furnace service enquiry" not in row[2]
            assert row[4:7] == (
                "unknown",
                "needs_review",
                "sales-operations-queue",
            )
            assert row[7] is None
            cursor.execute(
                "SELECT count(*) FROM crm_follow_up_tasks WHERE lead_id = %s",
                (lead_id,),
            )
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT count(*) FROM crm_lead_events WHERE lead_id = %s",
                (lead_id,),
            )
            assert cursor.fetchone()[0] == 1

        with pytest.raises(ValueError, match="provider_event_id_reused"):
            intake.capture_inbound_enquiry(
                **{**payload, "enquiry_text": "Different enquiry payload"}
            )
        assert PostgresAuditSink(connection).verify()


def test_twilio_call_audit_is_idempotent_and_contains_no_pii() -> None:
    import psycopg

    from control_plane.postgres_audit import PostgresAuditSink
    from integrations.crm.postgres import PostgresTwilioCallAudit

    call_sid = f"CA{uuid4().hex}"
    with psycopg.connect(DSN) as connection:
        audit = PostgresTwilioCallAudit(connection)
        for _ in range(2):
            audit.append_call_event(
                provider_event_id=call_sid,
                event_type="inbound_call.received",
                outcome="accepted",
            )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM twilio_call_events WHERE provider_event_id = %s",
                (call_sid,),
            )
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT payload FROM audit_events WHERE audit_event_id = %s",
                (uuid5_for_call(call_sid),),
            )
            payload = cursor.fetchone()[0]
            assert "caller" not in payload
            assert "phone" not in payload
        assert PostgresAuditSink(connection).verify()


def uuid5_for_call(call_sid: str):
    from uuid import NAMESPACE_URL, uuid5

    return uuid5(
        NAMESPACE_URL,
        f"nexora:twilio-call:{call_sid}:inbound_call.received:accepted",
    )


def test_crm_lead_read_update_and_database_guards() -> None:
    import psycopg
    from psycopg.errors import RaiseException

    from control_plane.postgres_audit import PostgresAuditSink
    from integrations.crm.postgres import (
        AesGcmFieldProtector,
        CRMLeadVersionConflict,
        HmacRequestFingerprinter,
        PostgresCrmLeadIntake,
    )

    call_sid = f"CA{uuid4().hex}"
    with psycopg.connect(DSN) as connection:
        crm = PostgresCrmLeadIntake(
            connection,
            protector=AesGcmFieldProtector(b"g" * 32),
            fingerprinter=HmacRequestFingerprinter(b"h" * 32),
        )
        lead_id = crm.capture_inbound_enquiry(
            provider_event_id=call_sid,
            caller_e164="+14035550101",
            dialed_number="+14035550201",
            enquiry_text="Synthetic plumbing enquiry",
        )
        detail = crm.get_lead(lead_id=lead_id)
        assert detail is not None
        assert detail.caller_e164 == "+14035550101"
        assert detail.enquiry_text == "Synthetic plumbing enquiry"
        assert detail.summary.version == 1

        queue = crm.list_leads(status="needs_review", limit=10)
        assert any(item.lead_id == lead_id for item in queue)
        updated = crm.update_lead(
            lead_id=lead_id,
            actor_id="test:authenticated-sales-user",
            expected_version=1,
            status="in_progress",
            owner_id="sales-representative-1",
        )
        assert updated.status == "in_progress"
        assert updated.owner_id == "sales-representative-1"
        assert updated.version == 2

        with pytest.raises(CRMLeadVersionConflict):
            crm.update_lead(
                lead_id=lead_id,
                actor_id="test:authenticated-sales-user",
                expected_version=1,
                status="closed",
            )
        with pytest.raises(ValueError, match="status_transition_invalid"):
            crm.update_lead(
                lead_id=lead_id,
                actor_id="test:authenticated-sales-user",
                expected_version=2,
                status="needs_review",
            )

        with pytest.raises(RaiseException, match="consent_evidence_workflow"):
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE crm_leads SET contact_permission_status = 'permitted' "
                        "WHERE lead_id = %s",
                        (lead_id,),
                    )
        with pytest.raises(RaiseException, match="crm_leads_delete_forbidden"):
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM crm_leads WHERE lead_id = %s", (lead_id,))
        with pytest.raises(RaiseException, match="crm_history_truncate_forbidden"):
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute("TRUNCATE crm_lead_events")

        assert PostgresAuditSink(connection).verify()
