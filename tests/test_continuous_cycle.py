"""Tests for the scheduler-neutral autonomous engineering cycle."""

from __future__ import annotations

from uuid import uuid4

from control_plane.assumptions import AssumptionRecord
from control_plane.continuous_cycle import (
    ActionExecutionResult,
    ContinuousCycleRunner,
    CycleObservation,
)
from control_plane.decision_engine import (
    ActionType,
    ConfidenceEvidence,
    DecisionRequest,
    GateEvidence,
    GateStatus,
    ReviewerVote,
    RiskEvidence,
    TargetEnvironment,
)

DIGEST = "d" * 64
POLICY = "engineering-policy-v1"


def build_request(*, action=ActionType.DOCUMENTATION, include_data_gate=True):
    required = ["policy", "architecture", "security", "compliance", "budget"]
    if include_data_gate:
        required.append("data")
    gates = tuple(
        GateEvidence(
            name=name,
            status=GateStatus.PASS,
            evidence_ref=f"gate-evidence:{name}",
            validator_id=f"validator:{name}",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        for name in required
    )
    roles = ("architect", "security", "qa", "risk", "compliance")
    votes = tuple(
        ReviewerVote(
            role=role,
            principal_id=f"reviewer-{index}",
            approved=True,
            evidence_ref=f"review:{role}",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        for index, role in enumerate(roles)
    )
    return DecisionRequest(
        decision_id=str(uuid4()),
        requester_id="engineering-planner",
        action=action,
        environment=TargetEnvironment.DEVELOPMENT,
        policy_version_id=POLICY,
        artifact_digest=DIGEST,
        confidence=ConfidenceEvidence(100, 100, 100, 100),
        risk=RiskEvidence(0, 0, 0, 0, 0, 0),
        impact_score=60,
        cost_score=5,
        gates=gates,
        reviewer_votes=votes,
    )


class FakeSource:
    def __init__(self, observations):
        self.observations = observations
        self.acknowledged = []

    def collect_due(self, *, limit):
        return tuple(self.observations[:limit])

    def acknowledge(self, *, observation_id, decision_id):
        self.acknowledged.append((observation_id, decision_id))


class FakeLedger:
    def __init__(self):
        self.decisions = []
        self.assumptions = []
        self.items = {}
        self.cycles = []

    def record_decision(self, *, request, result):
        self.decisions.append((request, result))

    def record_assumption(self, *, record):
        self.assumptions.append(record)

    def record_cycle(self, **kwargs):
        self.cycles.append(kwargs)

    def create_work_item(self, **kwargs):
        key = kwargs["dedupe_key"]
        if key in self.items:
            existing = self.items[key]
            if existing["title"] != kwargs["title"]:
                raise ValueError("dedupe_content_conflict")
            return existing["work_item_id"], False
        self.items[key] = kwargs
        return kwargs["work_item_id"], True


class FailingExecutor:
    def execute(self, *, request, result, idempotency_key):
        assert result.execute_allowed is True
        assert len(idempotency_key) == 64
        return ActionExecutionResult(
            completed=False,
            evidence_ref="",
            summary="Execution adapter timed out; reconciliation is required.",
        )


def test_missing_gate_becomes_deduplicated_evidence_work_without_a_question() -> None:
    request = build_request(include_data_gate=False)
    observation = CycleObservation(
        observation_id="event-1",
        source_ref="engineering-event:story-1",
        request=request,
    )
    source, ledger = FakeSource([observation]), FakeLedger()
    runner = ContinuousCycleRunner(source=source, ledger=ledger)
    result = runner.run_once()
    assert result.status == "completed"
    assert result.decisions_recorded == 1
    assert result.work_items_ensured == 1
    assert len(ledger.items) == 1
    item = next(iter(ledger.items.values()))
    assert item["work_type"] == "evidence"
    assert item["title"] == "Validate data provenance, classification and access scope"
    assert source.acknowledged == [("event-1", request.decision_id)]
    assert ledger.cycles[0]["summary"]["scheduler_interval_minutes"] == 15


def test_safe_assumption_is_persisted_but_does_not_replace_policy_gates() -> None:
    request = build_request(include_data_gate=False)
    assumption = AssumptionRecord.create(
        decision_id=request.decision_id,
        topic="dashboard spacing",
        scope="ui_layout",
        reason="The approved design system leaves this layout detail open.",
        decision="Reuse the existing spacing token.",
        source_ref="approved-standard:design-system:v1",
        confidence_score=95,
        policy_version_id=POLICY,
        artifact_digest=DIGEST,
        created_by="design-agent",
    )
    observation = CycleObservation(
        observation_id="event-2",
        source_ref="engineering-event:story-2",
        request=request,
        assumptions=(assumption,),
    )
    source, ledger = FakeSource([observation]), FakeLedger()
    result = ContinuousCycleRunner(source=source, ledger=ledger).run_once()
    assert result.assumptions_recorded == 1
    assert ledger.assumptions == [assumption]
    assert result.work_items_ensured == 1
    assert ledger.decisions[0][1].execute_allowed is False


def test_missing_execution_adapter_creates_work_instead_of_claiming_completion() -> None:
    request = build_request()
    observation = CycleObservation(
        observation_id="event-3",
        source_ref="engineering-event:story-3",
        request=request,
    )
    source, ledger = FakeSource([observation]), FakeLedger()
    result = ContinuousCycleRunner(source=source, ledger=ledger).run_once()
    assert result.executions_completed == 0
    assert result.work_items_ensured == 1
    assert next(iter(ledger.items.values()))["work_type"] == "execution_adapter"


def test_ambiguous_execution_creates_reconciliation_work() -> None:
    request = build_request()
    observation = CycleObservation(
        observation_id="event-4",
        source_ref="engineering-event:story-4",
        request=request,
    )
    source, ledger = FakeSource([observation]), FakeLedger()
    result = ContinuousCycleRunner(
        source=source, ledger=ledger, executor=FailingExecutor()
    ).run_once()
    assert result.executions_completed == 0
    assert result.work_items_ensured == 1
    assert next(iter(ledger.items.values()))["work_type"] == "execution_reconciliation"


def test_cycle_acknowledges_only_after_persistence_succeeds() -> None:
    class FailingLedger(FakeLedger):
        def record_decision(self, *, request, result):
            raise RuntimeError("storage unavailable")

    request = build_request()
    observation = CycleObservation(
        observation_id="event-5",
        source_ref="engineering-event:story-5",
        request=request,
    )
    source, ledger = FakeSource([observation]), FailingLedger()
    result = ContinuousCycleRunner(source=source, ledger=ledger).run_once()
    assert result.status == "failed"
    assert result.failures == ("event-5:RuntimeError",)
    assert source.acknowledged == []
    assert ledger.cycles[0]["status"] == "failed"


def test_cycle_identity_is_stable_for_same_batch_and_result() -> None:
    request = build_request(include_data_gate=False)
    observation = CycleObservation(
        observation_id="event-replay",
        source_ref="engineering-event:story-replay",
        request=request,
    )
    source, ledger = FakeSource([observation]), FakeLedger()
    runner = ContinuousCycleRunner(source=source, ledger=ledger)
    first = runner.run_once()
    second = runner.run_once()
    assert first.cycle_id == second.cycle_id
    assert first.status == second.status == "completed"
    assert first.work_items_ensured == second.work_items_ensured == 1


def test_observation_acknowledgement_occurs_after_cycle_persistence() -> None:
    class AckSource(FakeSource):
        def __init__(self, observations):
            super().__init__(observations)
            self.failed_once = False

        def acknowledge(self, *, observation_id, decision_id):
            if not self.failed_once:
                self.failed_once = True
                raise RuntimeError("source unavailable")
            super().acknowledge(
                observation_id=observation_id,
                decision_id=decision_id,
            )

    request = build_request(include_data_gate=False)
    observation = CycleObservation(
        observation_id="event-ack",
        source_ref="engineering-event:story-ack",
        request=request,
    )
    source, ledger = AckSource([observation]), FakeLedger()
    runner = ContinuousCycleRunner(source=source, ledger=ledger)
    first = runner.run_once()
    assert first.status == "partial"
    assert first.failures == ("event-ack:acknowledgement_RuntimeError",)
    assert source.acknowledged == []
    second = runner.run_once()
    assert second.status == "completed"
    assert second.cycle_id == first.cycle_id
    assert source.acknowledged == [("event-ack", request.decision_id)]


def test_assumption_with_unapproved_source_cannot_enter_cycle() -> None:
    from control_plane.assumptions import AssumptionRecord

    request = build_request()
    valid = AssumptionRecord.create(
        decision_id=request.decision_id,
        topic="a layout detail",
        scope="ui_layout",
        reason="A small implementation choice is not specified.",
        decision="Reuse the existing approved spacing token.",
        source_ref="approved:design-system:v1",
        confidence_score=91,
        policy_version_id=POLICY,
        artifact_digest=DIGEST,
        created_by="design-agent",
    )
    object.__setattr__(valid, "source_ref", "unverified:free-text")
    try:
        CycleObservation(
            observation_id="event-unapproved-assumption",
            source_ref="engineering-event:story-unapproved",
            request=request,
            assumptions=(valid,),
        )
    except ValueError as exc:
        assert "approved_internal_evidence" in str(exc)
    else:
        raise AssertionError("unapproved assumption source must be rejected")


def test_oversized_observation_batch_fails_closed() -> None:
    request = build_request()
    observations = [
        CycleObservation(str(index), f"event:{index}", request)
        for index in range(2)
    ]
    runner = ContinuousCycleRunner(
        source=FakeSource(observations),
        ledger=FakeLedger(),
        max_observations=1,
    )
    try:
        runner.run_once()
    except RuntimeError as exc:
        assert "batch_limit" in str(exc)
    else:
        raise AssertionError("oversized observation batch must be rejected")
