"""Governed Outlook draft creation from approved templates and verified consent."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

import httpx

from integrations.crm.service import CRMActor
from integrations.microsoft365.graph_mail import (
    GraphDraft,
    GraphMailError,
    GraphMailHTTPError,
    MicrosoftGraphDraftClient,
)


@dataclass(frozen=True, slots=True)
class ApprovedEmailTemplate:
    template_id: str
    template_key: str
    version: str
    status: str
    subject_template: str
    body_template: str
    allowed_variables: frozenset[str]
    checksum_sha256: str

    def calculate_checksum(self) -> str:
        canonical = json.dumps(
            {
                "template_key": self.template_key,
                "version": self.version,
                "subject_template": self.subject_template,
                "body_template": self.body_template,
                "allowed_variables": sorted(self.allowed_variables),
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def render(self, variables: dict[str, str]) -> tuple[str, str]:
        if self.status != "approved" or self.calculate_checksum() != self.checksum_sha256:
            raise ValueError("approved_email_template_invalid_or_drifted")
        combined = self.subject_template + self.body_template
        placeholders = set(re.findall(r"\{\{([a-z][a-z0-9_]*)\}\}", combined))
        if not placeholders.issubset(self.allowed_variables):
            raise ValueError("email_template_variables_not_approved")
        if set(variables) != placeholders:
            raise ValueError("email_template_variable_set_mismatch")
        for value in variables.values():
            if not isinstance(value, str) or len(value) > 500:
                raise ValueError("email_template_variable_value_invalid")
        subject = self._render_text(self.subject_template, variables)
        body = self._render_text(self.body_template, variables)
        if "{{" in subject or "}}" in subject or "{{" in body or "}}" in body:
            raise ValueError("email_template_placeholder_unresolved")
        if not subject or len(subject) > 200 or "\r" in subject or "\n" in subject:
            raise ValueError("email_subject_invalid")
        if not body or len(body) > 8000:
            raise ValueError("email_body_invalid")
        return subject, body

    @staticmethod
    def _render_text(template: str, variables: dict[str, str]) -> str:
        return re.sub(
            r"\{\{([a-z][a-z0-9_]*)\}\}",
            lambda match: variables[match.group(1)],
            template,
        )


@dataclass(frozen=True, slots=True)
class DraftReservation:
    status: str
    graph_message_id: str | None = None


@dataclass(frozen=True, slots=True)
class EmailDraftResult:
    status: str
    graph_message_id: str
    web_link: str | None


class EmailDraftError(RuntimeError):
    pass


class EmailDraftInProgress(EmailDraftError):
    pass


class EmailDraftReconciliationRequired(EmailDraftError):
    pass


class TemplateRepository(Protocol):
    def get_approved_template(
        self, *, template_key: str, version: str
    ) -> ApprovedEmailTemplate: ...


class ConsentRepository(Protocol):
    def require_current_consent(
        self,
        *,
        recipient: str,
        purpose: str,
        lead_id: str,
        actor_id: str,
        manager_scope: bool,
    ) -> str: ...

    def is_suppressed(self, *, recipient: str) -> bool: ...


class DraftOutboxRepository(Protocol):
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
    ) -> DraftReservation: ...

    def mark_created(self, *, idempotency_key: str, graph_message_id: str) -> None: ...

    def mark_reconciliation_required(self, *, idempotency_key: str, reason: str) -> None: ...

    def mark_failed(self, *, idempotency_key: str, reason: str) -> None: ...


class EmailRequestFingerprinter(Protocol):
    def fingerprint(self, *, value: bytes) -> str: ...


class OutlookDraftService:
    """Create staff-reviewed Outlook drafts. It never sends email."""

    _ALLOWED_ROLES = frozenset(
        {"CEO_OWNER", "ADMINISTRATOR", "CRO", "SALES_MANAGER", "SALES_REPRESENTATIVE"}
    )

    def __init__(
        self,
        *,
        mailbox_user_id: str,
        graph: MicrosoftGraphDraftClient,
        templates: TemplateRepository,
        consent: ConsentRepository,
        outbox: DraftOutboxRepository,
        fingerprinter: EmailRequestFingerprinter,
    ) -> None:
        if not mailbox_user_id:
            raise ValueError("outlook_mailbox_identity_required")
        self._mailbox = mailbox_user_id
        self._graph = graph
        self._templates = templates
        self._consent = consent
        self._outbox = outbox
        self._fingerprinter = fingerprinter

    def create_draft(
        self,
        *,
        actor: CRMActor,
        recipient: str,
        purpose: str,
        lead_id: str,
        template_key: str,
        template_version: str,
        variables: dict[str, str],
        idempotency_key: str,
    ) -> EmailDraftResult:
        self._require_actor(actor)
        normalized_recipient = recipient.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized_recipient):
            raise ValueError("email_recipient_invalid")
        if not purpose or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", idempotency_key):
            raise ValueError("email_draft_request_identity_invalid")
        lead_id = str(UUID(lead_id))

        template = self._templates.get_approved_template(
            template_key=template_key, version=template_version
        )
        if template.template_key != template_key or template.version != template_version:
            raise ValueError("approved_email_template_identity_mismatch")
        subject, body = template.render(variables)
        if self._consent.is_suppressed(recipient=normalized_recipient):
            raise EmailDraftError("recipient_suppressed")
        manager_scope = bool(actor.roles & {"CEO_OWNER", "ADMINISTRATOR", "CRO", "SALES_MANAGER"})
        consent_id = self._consent.require_current_consent(
            recipient=normalized_recipient,
            purpose=purpose,
            lead_id=lead_id,
            actor_id=actor.principal_id,
            manager_scope=manager_scope,
        )

        canonical = json.dumps(
            {
                "recipient": normalized_recipient,
                "purpose": purpose,
                "lead_id": lead_id,
                "template_key": template_key,
                "template_version": template_version,
                "consent_id": consent_id,
                "variables": variables,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        fingerprint = self._fingerprinter.fingerprint(
            value=b"email-draft-request\0" + canonical
        )
        reservation = self._outbox.reserve(
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            template=template,
            recipient=normalized_recipient,
            consent_id=consent_id,
            purpose=purpose,
            lead_id=lead_id,
            manager_scope=manager_scope,
            requested_by=actor.principal_id,
        )
        if reservation.status == "created" and reservation.graph_message_id:
            return EmailDraftResult("created", reservation.graph_message_id, None)
        if reservation.status == "pending":
            raise EmailDraftInProgress("email_draft_already_in_progress")
        if reservation.status == "reconciliation_required":
            raise EmailDraftReconciliationRequired("email_draft_requires_reconciliation")
        if reservation.status == "failed":
            raise EmailDraftError("email_draft_request_previously_failed")
        if reservation.status != "reserved":
            raise EmailDraftError("email_draft_outbox_state_invalid")

        try:
            graph_draft: GraphDraft = self._graph.create_draft(
                mailbox_user_id=self._mailbox,
                recipient=normalized_recipient,
                subject=subject,
                body_text=body,
                idempotency_key=idempotency_key,
            )
        except GraphMailHTTPError as exc:
            if exc.status_code >= 500 or exc.status_code == 429:
                self._outbox.mark_reconciliation_required(
                    idempotency_key=idempotency_key, reason="graph_server_outcome_uncertain"
                )
                raise EmailDraftReconciliationRequired(
                    "email_draft_graph_outcome_uncertain"
                ) from exc
            self._outbox.mark_failed(
                idempotency_key=idempotency_key, reason="graph_rejected_draft_request"
            )
            raise EmailDraftError("email_draft_graph_request_rejected") from exc
        except (httpx.TransportError, GraphMailError) as exc:
            self._outbox.mark_reconciliation_required(
                idempotency_key=idempotency_key, reason="graph_transport_outcome_uncertain"
            )
            raise EmailDraftReconciliationRequired(
                "email_draft_graph_outcome_uncertain"
            ) from exc

        try:
            self._outbox.mark_created(
                idempotency_key=idempotency_key, graph_message_id=graph_draft.message_id
            )
        except Exception as exc:
            try:
                self._outbox.mark_reconciliation_required(
                    idempotency_key=idempotency_key, reason="outbox_commit_after_graph_uncertain"
                )
            except Exception:
                pass
            raise EmailDraftReconciliationRequired(
                "graph_draft_created_outbox_reconciliation_required"
            ) from exc
        return EmailDraftResult("created", graph_draft.message_id, graph_draft.web_link)

    @classmethod
    def _require_actor(cls, actor: CRMActor) -> None:
        if (
            not actor.principal_id
            or not actor.issuer
            or not actor.tenant_id
            or actor.expires_at.tzinfo is None
            or actor.expires_at <= datetime.now(UTC)
        ):
            raise PermissionError("email_authenticated_identity_invalid_or_expired")
        if not actor.roles.intersection(cls._ALLOWED_ROLES):
            raise PermissionError("email_role_not_authorized")
