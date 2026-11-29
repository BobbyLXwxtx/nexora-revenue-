from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from integrations.crm.service import CRMAccessDenied, CRMActor, CRMLeadService


@dataclass
class Summary:
    owner_id: str


@dataclass
class Lead:
    summary: Summary


class FakeRepository:
    def __init__(self) -> None:
        self.lead = Lead(Summary(owner_id="rep-1"))
        self.updates: list[dict[str, object]] = []
        self.list_queries: list[dict[str, object]] = []
        self.metric_queries: list[dict[str, object]] = []

    def list_leads(self, **kwargs):
        self.list_queries.append(kwargs)
        return [self.lead]

    def metrics(self, **kwargs):
        self.metric_queries.append(kwargs)
        return {
            "total": 4,
            "needs_review": 1,
            "in_progress": 1,
            "qualified": 1,
            "closed": 1,
            "unassigned": 1,
        }

    def get_lead(self, *, lead_id: str):
        if lead_id == "lead-2":
            return Lead(Summary(owner_id="rep-2"))
        return self.lead

    def update_lead(self, **kwargs):
        self.updates.append(kwargs)
        return "updated"


class FakeAudit:
    def __init__(self) -> None:
        self.events: list[dict[str, object]] = []

    def append(self, **kwargs):
        self.events.append(kwargs)
        return "hash"


def actor(principal_id: str, *roles: str, expiry=None) -> CRMActor:
    return CRMActor(
        principal_id=principal_id,
        issuer="https://issuer.example.test",
        tenant_id="tenant-test",
        roles=frozenset(roles),
        expires_at=expiry or datetime.now(UTC) + timedelta(minutes=5),
    )


def test_sales_rep_can_read_and_update_only_assigned_leads() -> None:
    repository, audit = FakeRepository(), FakeAudit()
    service = CRMLeadService(repository, audit)
    rep = actor("rep-1", "SALES_REPRESENTATIVE")
    assert service.get_lead(actor=rep, lead_id="lead-1") is repository.lead
    assert service.list_leads(actor=rep) == [repository.lead]
    assert repository.list_queries[-1]["owner_id"] == "rep-1"
    assert service.update_lead(
        actor=rep, lead_id="lead-1", expected_version=1, status="in_progress"
    ) == "updated"
    assert repository.updates[0]["actor_id"] == "rep-1"
    assert audit.events[0]["event_type"] == "crm.lead.viewed"

    with pytest.raises(CRMAccessDenied, match="out_of_assigned_scope"):
        service.get_lead(actor=rep, lead_id="lead-2")
    with pytest.raises(CRMAccessDenied, match="out_of_assigned_scope"):
        service.update_lead(actor=rep, lead_id="lead-2", expected_version=1, status="closed")


def test_read_only_analyst_cannot_access_personal_lead_detail_or_update() -> None:
    service = CRMLeadService(FakeRepository(), FakeAudit())
    analyst = actor("analyst-1", "READ_ONLY_ANALYST")
    assert len(service.list_leads(actor=analyst)) == 1
    with pytest.raises(CRMAccessDenied, match="role_not_authorized"):
        service.get_lead(actor=analyst, lead_id="lead-1")
    with pytest.raises(CRMAccessDenied, match="role_not_authorized"):
        service.update_lead(actor=analyst, lead_id="lead-1", expected_version=1, status="closed")


def test_sales_rep_cannot_reassign_owner_and_manager_can() -> None:
    repository, audit = FakeRepository(), FakeAudit()
    service = CRMLeadService(repository, audit)
    rep = actor("rep-1", "SALES_REPRESENTATIVE")
    with pytest.raises(CRMAccessDenied, match="assignment_requires_manager"):
        service.update_lead(
            actor=rep, lead_id="lead-1", expected_version=1, owner_id="rep-2"
        )
    manager = actor("manager-1", "SALES_MANAGER")
    service.update_lead(
        actor=manager, lead_id="lead-1", expected_version=1, owner_id="rep-2"
    )
    assert repository.updates[-1]["owner_id"] == "rep-2"


def test_expired_or_unverified_identity_context_is_denied() -> None:
    service = CRMLeadService(FakeRepository(), FakeAudit())
    expired = actor(
        "rep-1",
        "SALES_REPRESENTATIVE",
        expiry=datetime.now(UTC) - timedelta(seconds=1),
    )
    with pytest.raises(CRMAccessDenied, match="invalid_or_expired"):
        service.list_leads(actor=expired)
    incomplete = CRMActor(
        principal_id="rep-1",
        issuer="",
        tenant_id="tenant",
        roles=frozenset({"SALES_REPRESENTATIVE"}),
        expires_at=datetime.now(UTC) + timedelta(minutes=1),
    )
    with pytest.raises(CRMAccessDenied, match="invalid_or_expired"):
        service.list_leads(actor=incomplete)



def test_pipeline_metrics_are_aggregated_audited_and_scoped_for_sales_reps() -> None:
    repository, audit = FakeRepository(), FakeAudit()
    service = CRMLeadService(repository, audit)
    metrics = service.metrics(actor=actor("rep-1", "SALES_REPRESENTATIVE"))
    assert metrics["total"] == 4
    assert repository.metric_queries[-1]["owner_id"] == "rep-1"
    assert audit.events[-1]["event_type"] == "crm.metrics.viewed"


def test_read_only_analyst_can_view_aggregate_metrics_but_not_personal_details() -> None:
    service = CRMLeadService(FakeRepository(), FakeAudit())
    metrics = service.metrics(actor=actor("analyst-1", "READ_ONLY_ANALYST"))
    assert metrics["total"] == 4


def test_metrics_reject_inconsistent_repository_totals() -> None:
    repository = FakeRepository()
    repository.metrics = lambda **kwargs: {
        "total": 10,
        "needs_review": 1,
        "in_progress": 1,
        "qualified": 1,
        "closed": 1,
        "unassigned": 1,
    }
    service = CRMLeadService(repository, FakeAudit())
    with pytest.raises(RuntimeError, match="status_totals_inconsistent"):
        service.metrics(actor=actor("manager-1", "SALES_MANAGER"))
