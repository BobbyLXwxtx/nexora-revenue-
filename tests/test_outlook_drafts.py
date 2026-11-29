from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from integrations.crm.service import CRMActor
from integrations.microsoft365.drafts import (
    ApprovedEmailTemplate,
    DraftReservation,
    EmailDraftError,
    EmailDraftInProgress,
    EmailDraftReconciliationRequired,
    OutlookDraftService,
)
from integrations.microsoft365.graph_mail import GraphDraft, GraphMailHTTPError


def template() -> ApprovedEmailTemplate:
    item = ApprovedEmailTemplate(
        template_id="00000000-0000-0000-0000-000000000001",
        template_key="service_follow_up",
        version="1.0.0",
        status="approved",
        subject_template="Following up with {{company}}",
        body_template="Hello {{first_name}}, we received your enquiry.",
        allowed_variables=frozenset({"company", "first_name"}),
        checksum_sha256="",
    )
    return ApprovedEmailTemplate(
        template_id=item.template_id,
        template_key=item.template_key,
        version=item.version,
        status=item.status,
        subject_template=item.subject_template,
        body_template=item.body_template,
        allowed_variables=item.allowed_variables,
        checksum_sha256=item.calculate_checksum(),
    )


class Templates:
    def get_approved_template(self, **kwargs):
        return template()


class Consent:
    def __init__(self) -> None:
        self.suppressed = False
        self.consent = True

    def is_suppressed(self, **kwargs) -> bool:
        return self.suppressed

    def require_current_consent(self, **kwargs) -> str:
        if not self.consent:
            raise PermissionError("email_consent_evidence_missing_or_inactive")
        return "consent-1"


class Fingerprinter:
    def fingerprint(self, *, value: bytes) -> str:
        return hmac.new(b"f" * 32, value, hashlib.sha256).hexdigest()


class Outbox:
    def __init__(self, status: str = "reserved") -> None:
        self.status = status
        self.graph_message_id = None
        self.transitions = []

    def reserve(self, **kwargs) -> DraftReservation:
        return DraftReservation(self.status, self.graph_message_id)

    def mark_created(self, *, idempotency_key: str, graph_message_id: str) -> None:
        self.transitions.append(("created", graph_message_id))
        self.status = "created"
        self.graph_message_id = graph_message_id

    def mark_reconciliation_required(self, *, idempotency_key: str, reason: str) -> None:
        self.transitions.append(("reconciliation_required", reason))
        self.status = "reconciliation_required"

    def mark_failed(self, *, idempotency_key: str, reason: str) -> None:
        self.transitions.append(("failed", reason))
        self.status = "failed"


class Graph:
    def __init__(self, result=None, error=None) -> None:
        self.result = result or GraphDraft("graph-draft-1", None)
        self.error = error
        self.calls = 0

    def create_draft(self, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


def actor() -> CRMActor:
    return CRMActor(
        principal_id="sales-1",
        issuer="https://issuer.example.test",
        tenant_id="tenant-test",
        roles=frozenset({"SALES_REPRESENTATIVE"}),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def build_service(*, graph=None, consent=None, outbox=None):
    graph = graph or Graph()
    consent = consent or Consent()
    outbox = outbox or Outbox()
    service = OutlookDraftService(
        mailbox_user_id="nexora@example.test",
        graph=graph,
        templates=Templates(),
        consent=consent,
        outbox=outbox,
        fingerprinter=Fingerprinter(),
    )
    return service, graph, consent, outbox


def request(service):
    return service.create_draft(
        actor=actor(),
        recipient="Customer@Example.test",
        purpose="requested_service_follow_up",
        lead_id="00000000-0000-0000-0000-000000000001",
        template_key="service_follow_up",
        template_version="1.0.0",
        variables={"company": "Example HVAC", "first_name": "Taylor"},
        idempotency_key="request-001",
    )


def test_outlook_draft_requires_approved_template_and_consent_then_creates_draft() -> None:
    service, graph, _, outbox = build_service()
    result = request(service)
    assert result.status == "created"
    assert result.graph_message_id == "graph-draft-1"
    assert graph.calls == 1
    assert outbox.transitions == [("created", "graph-draft-1")]


def test_outlook_draft_never_bypasses_suppression_or_missing_consent() -> None:
    consent = Consent()
    consent.suppressed = True
    service, graph, _, outbox = build_service(consent=consent)
    with pytest.raises(EmailDraftError, match="recipient_suppressed"):
        request(service)
    assert graph.calls == 0
    assert not outbox.transitions

    consent = Consent()
    consent.consent = False
    service, graph, _, outbox = build_service(consent=consent)
    with pytest.raises(PermissionError, match="consent_evidence_missing"):
        request(service)
    assert graph.calls == 0
    assert not outbox.transitions


def test_outlook_draft_replay_and_pending_outbox_never_create_duplicates() -> None:
    outbox = Outbox(status="created")
    outbox.graph_message_id = "existing-graph-draft"
    service, graph, _, _ = build_service(outbox=outbox)
    result = request(service)
    assert result.graph_message_id == "existing-graph-draft"
    assert graph.calls == 0

    outbox = Outbox(status="pending")
    service, graph, _, _ = build_service(outbox=outbox)
    with pytest.raises(EmailDraftInProgress):
        request(service)
    assert graph.calls == 0


def test_ambiguous_graph_timeout_requires_reconciliation_not_retry() -> None:
    graph = Graph(error=httpx.TimeoutException("synthetic timeout"))
    service, _, _, outbox = build_service(graph=graph)
    with pytest.raises(EmailDraftReconciliationRequired):
        request(service)
    assert outbox.status == "reconciliation_required"
    assert outbox.transitions[0][0] == "reconciliation_required"


def test_graph_client_rejection_marks_request_failed() -> None:
    graph = Graph(error=GraphMailHTTPError(400))
    service, _, _, outbox = build_service(graph=graph)
    with pytest.raises(EmailDraftError, match="request_rejected"):
        request(service)
    assert outbox.status == "failed"


def test_template_checksum_and_placeholder_set_are_enforced() -> None:
    approved = template()
    subject, body = approved.render({"company": "Example", "first_name": "Alex"})
    assert subject == "Following up with Example"
    assert body == "Hello Alex, we received your enquiry."
    changed = ApprovedEmailTemplate(
        template_id=approved.template_id,
        template_key=approved.template_key,
        version=approved.version,
        status=approved.status,
        subject_template="Changed {{company}}",
        body_template=approved.body_template,
        allowed_variables=approved.allowed_variables,
        checksum_sha256=approved.checksum_sha256,
    )
    with pytest.raises(ValueError, match="drifted"):
        changed.render({"company": "Example", "first_name": "Alex"})
    with pytest.raises(ValueError, match="variable_set_mismatch"):
        approved.render({"company": "Example"})
