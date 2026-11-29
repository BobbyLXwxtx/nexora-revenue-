"""Role-gated CRM application service.

Only call this service with a principal created by a trusted authentication middleware after
signature, issuer, audience, tenant, expiry, and role-claim validation. Never build CRMActor from
request JSON or an unverified token payload.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4


@dataclass(frozen=True, slots=True)
class CRMActor:
    principal_id: str
    issuer: str
    tenant_id: str
    roles: frozenset[str]
    expires_at: datetime


class CRMAccessDenied(PermissionError):
    """Raised when a verified actor lacks permission for a CRM action."""


class CRMRepository(Protocol):
    def list_leads(
        self,
        *,
        status: str | None = None,
        owner_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ): ...

    def get_lead(self, *, lead_id: str): ...

    def metrics(self, *, owner_id: str | None = None) -> dict[str, int]: ...

    def update_lead(
        self,
        *,
        lead_id: str,
        actor_id: str,
        expected_version: int,
        status: str | None = None,
        owner_id: str | None = None,
    ): ...


class AuditWriter(Protocol):
    def append(
        self, *, event_id: str, event_type: str, actor_id: str, payload: dict[str, Any]
    ) -> str: ...


class CRMLeadService:
    """Enforces role and record-scope rules before CRM repository operations."""

    _SUMMARY_ROLES = frozenset(
        {
            "CEO_OWNER",
            "ADMINISTRATOR",
            "CRO",
            "SALES_MANAGER",
            "SALES_REPRESENTATIVE",
            "COMPLIANCE_ADMINISTRATOR",
            "READ_ONLY_ANALYST",
        }
    )
    _DETAIL_ROLES = frozenset(
        {
            "CEO_OWNER",
            "ADMINISTRATOR",
            "CRO",
            "SALES_MANAGER",
            "SALES_REPRESENTATIVE",
            "COMPLIANCE_ADMINISTRATOR",
        }
    )
    _MANAGER_ROLES = frozenset({"CEO_OWNER", "ADMINISTRATOR", "CRO", "SALES_MANAGER"})
    _UPDATE_ROLES = _MANAGER_ROLES | frozenset({"SALES_REPRESENTATIVE"})

    def __init__(self, repository: CRMRepository, audit: AuditWriter) -> None:
        self._repository = repository
        self._audit = audit

    def list_leads(
        self,
        *,
        actor: CRMActor,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ):
        self._require(actor, self._SUMMARY_ROLES)
        owner_filter = (
            actor.principal_id
            if "SALES_REPRESENTATIVE" in actor.roles
            and not (actor.roles & self._MANAGER_ROLES)
            else None
        )
        leads = self._repository.list_leads(
            status=status, owner_id=owner_filter, limit=limit, offset=offset
        )
        self._audit.append(
            event_id=str(uuid4()),
            event_type="crm.leads.listed",
            actor_id=actor.principal_id,
            payload={
                "status_filter": status,
                "owner_filter": owner_filter,
                "limit": limit,
                "offset": offset,
                "result_count": len(leads),
            },
        )
        return leads

    def metrics(self, *, actor: CRMActor) -> dict[str, int]:
        """Return aggregate-only pipeline metrics within the actor's permitted record scope."""
        self._require(actor, self._SUMMARY_ROLES)
        owner_filter = (
            actor.principal_id
            if "SALES_REPRESENTATIVE" in actor.roles
            and not (actor.roles & self._MANAGER_ROLES)
            else None
        )
        metrics = self._repository.metrics(owner_id=owner_filter)
        required = {"total", "needs_review", "in_progress", "qualified", "closed", "unassigned"}
        if set(metrics) != required or any(
            not isinstance(value, int) or isinstance(value, bool) or value < 0
            for value in metrics.values()
        ):
            raise RuntimeError("crm_metrics_repository_contract_invalid")
        if metrics["total"] != sum(
            metrics[key] for key in ("needs_review", "in_progress", "qualified", "closed")
        ):
            raise RuntimeError("crm_metrics_status_totals_inconsistent")
        self._audit.append(
            event_id=str(uuid4()),
            event_type="crm.metrics.viewed",
            actor_id=actor.principal_id,
            payload={"owner_filter": owner_filter, "total": metrics["total"]},
        )
        return metrics

    def get_lead(self, *, actor: CRMActor, lead_id: str):
        self._require(actor, self._DETAIL_ROLES)
        lead = self._repository.get_lead(lead_id=lead_id)
        if lead is None:
            return None
        if "SALES_REPRESENTATIVE" in actor.roles and not (
            actor.roles & self._MANAGER_ROLES
        ):
            if lead.summary.owner_id != actor.principal_id:
                raise CRMAccessDenied("crm_lead_out_of_assigned_scope")
        self._audit.append(
            event_id=str(uuid4()),
            event_type="crm.lead.viewed",
            actor_id=actor.principal_id,
            payload={"lead_id": lead_id, "classification": "personal"},
        )
        return lead

    def update_lead(
        self,
        *,
        actor: CRMActor,
        lead_id: str,
        expected_version: int,
        status: str | None = None,
        owner_id: str | None = None,
    ):
        self._require(actor, self._UPDATE_ROLES)
        if owner_id is not None and not (actor.roles & self._MANAGER_ROLES):
            raise CRMAccessDenied("crm_owner_assignment_requires_manager")
        if "SALES_REPRESENTATIVE" in actor.roles and not (
            actor.roles & self._MANAGER_ROLES
        ):
            current = self._repository.get_lead(lead_id=lead_id)
            if current is None:
                raise LookupError("crm_lead_not_found")
            if current.summary.owner_id != actor.principal_id:
                raise CRMAccessDenied("crm_lead_out_of_assigned_scope")
        return self._repository.update_lead(
            lead_id=lead_id,
            actor_id=actor.principal_id,
            expected_version=expected_version,
            status=status,
            owner_id=owner_id,
        )

    @staticmethod
    def _require(actor: CRMActor, allowed_roles: frozenset[str]) -> None:
        now = datetime.now(UTC)
        if (
            not actor.principal_id
            or not actor.issuer
            or not actor.tenant_id
            or actor.expires_at.tzinfo is None
            or actor.expires_at <= now
        ):
            raise CRMAccessDenied("crm_authenticated_identity_invalid_or_expired")
        if not actor.roles.intersection(allowed_roles):
            raise CRMAccessDenied("crm_role_not_authorized")
