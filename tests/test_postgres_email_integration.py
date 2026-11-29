"""PostgreSQL integration tests for governed Outlook draft preparation."""

from __future__ import annotations

import os
from uuid import uuid4

import pytest

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="DATABASE_URL not configured")


def test_email_consent_template_and_outbox_are_governed_and_idempotent() -> None:
    import psycopg
    from psycopg.errors import RaiseException
    from psycopg.types.json import Jsonb

    from control_plane.postgres_audit import PostgresAuditSink
    from integrations.crm.postgres import AesGcmFieldProtector, HmacRequestFingerprinter
    from integrations.microsoft365.drafts import ApprovedEmailTemplate
    from integrations.microsoft365.postgres import PostgresEmailGovernanceRepository

    protector = AesGcmFieldProtector(b"m" * 32)
    fingerprinter = HmacRequestFingerprinter(b"n" * 32)
    artifact_id = uuid4()
    policy_version_id = uuid4()
    proposal_id = uuid4()
    governance_grant_id = uuid4()
    governance_approver = f"policy-approver-{uuid4()}"
    template_id = uuid4()
    template_approval_id = uuid4()
    template_grant_id = uuid4()
    template_approver = f"template-approver-{uuid4()}"
    consent_id = uuid4()
    template_key = f"service-follow-up-{uuid4()}"
    recipient = "customer@example.test"
    recipient_hash = fingerprinter.fingerprint(
        value=b"email-recipient\0" + recipient.encode()
    )
    template = ApprovedEmailTemplate(
        template_id=str(template_id),
        template_key=template_key,
        version="1.0.0",
        status="approved",
        subject_template="Following up with {{company}}",
        body_template="Hello {{first_name}}, we received your enquiry.",
        allowed_variables=frozenset({"company", "first_name"}),
        checksum_sha256="",
    )
    template = ApprovedEmailTemplate(
        template_id=template.template_id,
        template_key=template.template_key,
        version=template.version,
        status=template.status,
        subject_template=template.subject_template,
        body_template=template.body_template,
        allowed_variables=template.allowed_variables,
        checksum_sha256=template.calculate_checksum(),
    )

    with psycopg.connect(DSN) as connection:
        from integrations.crm.postgres import PostgresCrmLeadIntake

        crm = PostgresCrmLeadIntake(
            connection, protector=protector, fingerprinter=fingerprinter
        )
        lead_id = crm.capture_inbound_enquiry(
            provider_event_id=f"CA{uuid4().hex}",
            caller_e164="+14035550120",
            dialed_number="+14035550220",
            enquiry_text="Synthetic service follow-up lead",
        )
        crm.update_lead(
            lead_id=lead_id,
            actor_id="test:crm-manager",
            expected_version=1,
            owner_id="sales-rep-1",
        )
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO policy_artifacts
                    (artifact_id, artifact_type, artifact_key, owner_id, classification)
                VALUES (%s, 'business_policy', %s, 'governance', 'internal')
                """,
                (artifact_id, f"EMAIL-POLICY-{artifact_id}"),
            )
            cursor.execute(
                """
                INSERT INTO policy_versions
                    (policy_version_id, artifact_id, version, status, effective_at,
                     content, checksum_sha256, created_by)
                VALUES (%s, %s, '1.0.0', 'in_review', now() - interval '2 minutes',
                        %s, %s, 'policy-author')
                """,
                (
                    policy_version_id,
                    artifact_id,
                    Jsonb({"approved_email_templates": [template_key]}),
                    "a" * 64,
                ),
            )
            cursor.execute(
                """
                INSERT INTO governance_change_proposals
                    (proposal_id, artifact_id, proposed_version_id, requested_by,
                     rationale, impact_assessment)
                VALUES (%s, %s, %s, 'policy-author', 'approve email policy', %s)
                """,
                (proposal_id, artifact_id, policy_version_id, Jsonb({"risk": "medium"})),
            )
            cursor.execute(
                """
                INSERT INTO governance_authority_grants
                    (authority_grant_id, principal_id, authority_key, scope_key,
                     granted_by, independently_approved_by, valid_from)
                VALUES (%s, %s, 'governance_approver', 'governance_change',
                        'appointing-officer', 'independent-reviewer',
                        now() - interval '1 hour')
                """,
                (governance_grant_id, governance_approver),
            )
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, policy_version_id, authority_grant_id)
                VALUES (%s, 'governance_change', %s, 'policy-author', %s,
                        'approved', 'approve email policy', %s, %s)
                """,
                (
                    uuid4(),
                    str(proposal_id),
                    governance_approver,
                    policy_version_id,
                    governance_grant_id,
                ),
            )
            governance_approval = cursor.execute(
                """
                SELECT approval_id FROM approval_decisions
                 WHERE subject_type = 'governance_change' AND subject_id = %s
                """,
                (str(proposal_id),),
            ).fetchone()[0]
            cursor.execute(
                """
                INSERT INTO policy_version_activations
                    (activation_id, proposal_id, policy_version_id, approval_id,
                     activated_by, effective_at)
                VALUES (%s, %s, %s, %s, %s, now() - interval '1 minute')
                """,
                (
                    uuid4(),
                    proposal_id,
                    policy_version_id,
                    governance_approval,
                    governance_approver,
                ),
            )
            cursor.execute(
                """
                INSERT INTO governance_authority_grants
                    (authority_grant_id, principal_id, authority_key, scope_key,
                     granted_by, independently_approved_by, valid_from)
                VALUES (%s, %s, 'governance_approver', 'email_template',
                        'appointing-officer', 'independent-reviewer',
                        now() - interval '1 hour')
                """,
                (template_grant_id, template_approver),
            )
            cursor.execute(
                """
                INSERT INTO approval_decisions
                    (approval_id, subject_type, subject_id, requested_by, decided_by,
                     decision, rationale, policy_version_id, authority_grant_id)
                VALUES (%s, 'email_template', %s, 'template-author', %s,
                        'approved', 'approve immutable template', %s, %s)
                """,
                (
                    template_approval_id,
                    str(template_id),
                    template_approver,
                    policy_version_id,
                    template_grant_id,
                ),
            )
            cursor.execute(
                """
                INSERT INTO approved_email_templates
                    (template_id, template_key, version, policy_version_id, approval_id,
                     subject_template, body_template, allowed_variables, checksum_sha256)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    template_id,
                    template_key,
                    "1.0.0",
                    policy_version_id,
                    template_approval_id,
                    template.subject_template,
                    template.body_template,
                    Jsonb(sorted(template.allowed_variables)),
                    template.checksum_sha256,
                ),
            )
            cursor.execute(
                """
                INSERT INTO email_consent_records
                    (consent_id, lead_id, recipient_email_ciphertext, recipient_email_hmac,
                     purpose, consent_basis, consent_source, evidence_reference,
                     granted_at, expires_at, captured_by)
                VALUES (%s, %s, %s, %s, 'requested_service_follow_up', 'express',
                        'customer_web_form', 'synthetic-evidence-001',
                        now() - interval '1 minute', now() + interval '30 days',
                        'compliance-admin')
                """,
                (
                    consent_id,
                    lead_id,
                    protector.protect(field_name="recipient_email", plaintext=recipient),
                    recipient_hash,
                ),
            )

        repository = PostgresEmailGovernanceRepository(
            connection, protector=protector, fingerprinter=fingerprinter
        )
        loaded = repository.get_approved_template(template_key=template_key, version="1.0.0")
        assert loaded.checksum_sha256 == template.checksum_sha256
        assert repository.require_current_consent(
            recipient=recipient,
            purpose="requested_service_follow_up",
            lead_id=lead_id,
            actor_id="sales-rep-1",
            manager_scope=False,
        ) == str(consent_id)
        assert not repository.is_suppressed(recipient=recipient)

        fingerprint = fingerprinter.fingerprint(value=b"email-draft-request\0synthetic-request")
        first = repository.reserve(
            idempotency_key="draft-test-001",
            request_fingerprint=fingerprint,
            template=loaded,
            recipient=recipient,
            consent_id=str(consent_id),
            purpose="requested_service_follow_up",
            lead_id=lead_id,
            manager_scope=False,
            requested_by="sales-rep-1",
        )
        assert first.status == "reserved"
        replay = repository.reserve(
            idempotency_key="draft-test-001",
            request_fingerprint=fingerprint,
            template=loaded,
            recipient=recipient,
            consent_id=str(consent_id),
            purpose="requested_service_follow_up",
            lead_id=lead_id,
            manager_scope=False,
            requested_by="sales-rep-1",
        )
        assert replay.status == "pending"
        with pytest.raises(ValueError, match="different_request"):
            repository.reserve(
                idempotency_key="draft-test-001",
                request_fingerprint="f" * 64,
                template=loaded,
                recipient=recipient,
                consent_id=str(consent_id),
                purpose="requested_service_follow_up",
                lead_id=lead_id,
                manager_scope=False,
                requested_by="sales-rep-1",
            )
        repository.mark_reconciliation_required(
            idempotency_key="draft-test-001", reason="synthetic_timeout"
        )
        repository.mark_created(
            idempotency_key="draft-test-001", graph_message_id="graph-message-001"
        )
        completed = repository.reserve(
            idempotency_key="draft-test-001",
            request_fingerprint=fingerprint,
            template=loaded,
            recipient=recipient,
            consent_id=str(consent_id),
            purpose="requested_service_follow_up",
            lead_id=lead_id,
            manager_scope=False,
            requested_by="sales-rep-1",
        )
        assert completed.status == "created"
        assert completed.graph_message_id == "graph-message-001"

        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO email_suppression_records
                    (suppression_id, recipient_email_hmac, reason, source, created_by)
                VALUES (%s, %s, 'unsubscribe', 'customer_request', 'compliance-admin')
                """,
                (uuid4(), recipient_hash),
            )
        assert repository.is_suppressed(recipient=recipient)
        with pytest.raises(PermissionError, match="consent_evidence_missing"):
            repository.require_current_consent(
                recipient="nobody@example.test",
                purpose="requested_service_follow_up",
                lead_id=lead_id,
                actor_id="sales-rep-1",
                manager_scope=False,
            )
        with pytest.raises(RaiseException, match="append-only"):
            with connection.transaction():
                with connection.cursor() as cursor:
                    cursor.execute(
                        """UPDATE email_consent_records
                              SET purpose = 'marketing' WHERE consent_id = %s""",
                        (consent_id,),
                    )
        assert PostgresAuditSink(connection).verify()
