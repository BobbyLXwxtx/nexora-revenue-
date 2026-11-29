"""Scheduler-neutral 15-minute autonomous engineering cycle coordinator.

A timer or event host invokes run_once(). The coordinator is deliberately not
a daemon and does not create timers, network listeners, or cloud resources.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any, Protocol
from uuid import NAMESPACE_URL, uuid5

from control_plane.assumptions import AssumptionRecord
from control_plane.decision_engine import (
    DecisionEngine,
    DecisionRequest,
    DecisionResult,
    Recommendation,
)


@dataclass(frozen=True, slots=True)
class CycleObservation:
    observation_id: str
    source_ref: str
    request: DecisionRequest
    assumptions: tuple[AssumptionRecord, ...] = ()

    def __post_init__(self) -> None:
        if not self.observation_id or not self.source_ref:
            raise ValueError("cycle_observation_identity_required")
        if any(item.decision_id != self.request.decision_id for item in self.assumptions):
            raise ValueError("assumption_must_reference_observation_decision")
        if any(
            item.policy_version_id != self.request.policy_version_id
            or item.artifact_digest != self.request.artifact_digest
            for item in self.assumptions
        ):
            raise ValueError("assumption_policy_or_artifact_drift")


@dataclass(frozen=True, slots=True)
class ActionExecutionResult:
    completed: bool
    evidence_ref: str
    summary: str

    def __post_init__(self) -> None:
        if not isinstance(self.completed, bool) or not isinstance(self.evidence_ref, str):
            raise ValueError("execution_result_fields_invalid")
        if self.completed and not self.evidence_ref:
            raise ValueError("completed_execution_requires_evidence")
        if not isinstance(self.summary, str):
            raise ValueError("execution_summary_must_be_text")


class CycleSource(Protocol):
    def collect_due(self, *, limit: int) -> tuple[CycleObservation, ...]: ...

    def acknowledge(self, *, observation_id: str, decision_id: str) -> None: ...

    def release(self) -> None: ...


class DecisionLedger(Protocol):
    def record_decision(
        self, *, request: DecisionRequest, result: DecisionResult
    ) -> None: ...

    def record_assumption(self, *, record: AssumptionRecord) -> None: ...

    def record_cycle(
        self,
        *,
        cycle_id: str,
        trigger_source: str,
        policy_version_id: str,
        started_at: datetime,
        completed_at: datetime,
        status: str,
        observations_reviewed: int,
        decisions_recorded: int,
        work_items_ensured: int,
        summary: dict[str, Any],
        actor_id: str = "system:autonomous-cycle",
    ) -> None: ...

    def create_work_item(self, **kwargs) -> tuple[str, bool]: ...


class ActionExecutor(Protocol):
    """Trusted adapter that revalidates approvals and dispatches registered actions."""

    def execute(
        self,
        *,
        request: DecisionRequest,
        result: DecisionResult,
        idempotency_key: str,
    ) -> ActionExecutionResult: ...


@dataclass(frozen=True, slots=True)
class CycleResult:
    cycle_id: str
    observations_reviewed: int
    decisions_recorded: int
    assumptions_recorded: int
    work_items_ensured: int
    executions_completed: int
    failures: tuple[str, ...]
    status: str


class ContinuousCycleRunner:
    """Evaluate due work, create follow-ups, and acknowledge only durable outcomes."""

    _GATE_TITLES = {
        "policy": "Retrieve and validate the active approved policy version",
        "architecture": "Retrieve the approved architecture decision and validate fit",
        "security": "Complete the required security validation",
        "compliance": "Complete the required compliance validation",
        "budget": "Validate the approved cost and budget boundary",
        "data": "Validate data provenance, classification and access scope",
        "tests": "Create and run the required regression tests",
        "rollback": "Create and verify a rollback or recovery plan",
        "release_authorization": "Obtain the separately authorized release approval",
        "human_approval": "Prepare the independent human approval package",
        "branch_protection": "Verify required branch protection and status checks",
        "code_review": "Obtain independent code review evidence",
        "dependency_scan": "Run and review the dependency and supply-chain scan",
        "security_board_approval": "Obtain the required independent security approval",
        "sandbox_approval": "Prepare the bounded integration sandbox approval",
    }

    def __init__(
        self,
        *,
        source: CycleSource,
        ledger: DecisionLedger,
        executor: ActionExecutor | None = None,
        engine: DecisionEngine | None = None,
        max_observations: int = 100,
    ) -> None:
        if max_observations < 1:
            raise ValueError("max_observations_must_be_positive")
        self._source = source
        self._ledger = ledger
        self._executor = executor
        self._engine = engine or DecisionEngine()
        self._max_observations = max_observations

    def run_once(self, *, trigger_source: str = "interval") -> CycleResult:
        try:
            return self._run_cycle(trigger_source=trigger_source)
        finally:
            release = getattr(self._source, "release", None)
            if callable(release):
                release()

    def _run_cycle(self, *, trigger_source: str) -> CycleResult:
        if trigger_source not in {"interval", "event", "manual_replay"}:
            raise ValueError("cycle_trigger_source_invalid")
        started_at = datetime.now(UTC)
        observations = self._source.collect_due(limit=self._max_observations)
        if len(observations) > self._max_observations:
            raise RuntimeError("cycle_source_exceeded_requested_batch_limit")
        observation_ids = [item.observation_id for item in observations]
        if len(observation_ids) != len(set(observation_ids)):
            raise RuntimeError("cycle_source_returned_duplicate_observations")
        if observations:
            batch_identity = "|".join(
                (
                    trigger_source,
                    *sorted(
                        f"{item.observation_id}:{item.request.decision_id}"
                        for item in observations
                    ),
                )
            )
        else:
            bucket_minute = (started_at.minute // 15) * 15
            bucket = started_at.replace(minute=bucket_minute, second=0, microsecond=0)
            batch_identity = f"{trigger_source}:empty:{bucket.isoformat()}"

        decisions_recorded = 0
        assumptions_recorded = 0
        work_items_ensured = 0
        executions_completed = 0
        failures: list[str] = []
        acknowledgements: list[tuple[str, str]] = []

        for observation in observations:
            try:
                result = self._engine.evaluate(observation.request)
                self._ledger.record_decision(request=observation.request, result=result)
                decisions_recorded += 1

                for assumption in observation.assumptions:
                    self._ledger.record_assumption(record=assumption)
                    assumptions_recorded += 1

                for item in self._follow_up_items(observation, result):
                    self._ledger.create_work_item(**item)
                    work_items_ensured += 1

                if result.execute_allowed:
                    if self._executor is None:
                        self._ledger.create_work_item(
                            **self._work_item(
                                observation,
                                result,
                                "execution_adapter",
                                "Connect a registered, approval-rechecking action handler",
                                (
                                    "The decision is eligible for execution but no trusted "
                                    "runtime adapter is connected."
                                ),
                            )
                        )
                        work_items_ensured += 1
                    else:
                        idempotency_key = sha256(
                            (
                                observation.request.decision_id
                                + ":"
                                + observation.request.action.value
                                + ":"
                                + observation.request.artifact_digest
                            ).encode("utf-8")
                        ).hexdigest()
                        try:
                            execution = self._executor.execute(
                                request=observation.request,
                                result=result,
                                idempotency_key=idempotency_key,
                            )
                        except Exception as exc:
                            execution = ActionExecutionResult(
                                completed=False,
                                evidence_ref="",
                                summary=f"executor_exception:{type(exc).__name__}",
                            )
                        if execution.completed:
                            executions_completed += 1
                        else:
                            self._ledger.create_work_item(
                                **self._work_item(
                                    observation,
                                    result,
                                    "execution_reconciliation",
                                    "Reconcile an incomplete or ambiguous engineering action",
                                    (
                                        "External execution was not confirmed. Reconcile "
                                        "using the idempotency key and trusted "
                                    "source-system evidence."
                                    ),
                                )
                            )
                            work_items_ensured += 1

                acknowledgements.append(
                    (observation.observation_id, observation.request.decision_id)
                )
            except Exception as exc:
                # Keep the observation pending for an idempotent retry.
                # Do not log payloads or secrets.
                failures.append(f"{observation.observation_id}:{type(exc).__name__}")

        completed_at = datetime.now(UTC)
        status = (
            "failed" if failures and not decisions_recorded
            else "partial" if failures
            else "completed"
        )
        summary = {
            "observations_reviewed": len(observations),
            "decisions_recorded": decisions_recorded,
            "assumptions_recorded": assumptions_recorded,
            "work_items_ensured": work_items_ensured,
            "executions_completed": executions_completed,
            "failed_observation_ids": [item.split(":", 1)[0] for item in failures],
            "scheduler_interval_minutes": 15,
        }
        policy_version_id = (
            observations[0].request.policy_version_id if observations else "no-policy-observed"
        )
        cycle_fingerprint = sha256(
            json.dumps(
                {
                    "status": status,
                    "summary": summary,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        cycle_id = str(
            uuid5(
                NAMESPACE_URL,
                f"nexora-cycle:{batch_identity}:{cycle_fingerprint}",
            )
        )
        self._ledger.record_cycle(
            cycle_id=cycle_id,
            trigger_source=trigger_source,
            policy_version_id=policy_version_id,
            started_at=started_at,
            completed_at=completed_at,
            status=status,
            observations_reviewed=len(observations),
            decisions_recorded=decisions_recorded,
            work_items_ensured=work_items_ensured,
            summary=summary,
        )
        for observation_id, decision_id in acknowledgements:
            try:
                self._source.acknowledge(
                    observation_id=observation_id,
                    decision_id=decision_id,
                )
            except Exception as exc:
                failures.append(
                    f"{observation_id}:acknowledgement_{type(exc).__name__}"
                )
        final_status = "partial" if failures and status == "completed" else status
        return CycleResult(
            cycle_id=cycle_id,
            observations_reviewed=len(observations),
            decisions_recorded=decisions_recorded,
            assumptions_recorded=assumptions_recorded,
            work_items_ensured=work_items_ensured,
            executions_completed=executions_completed,
            failures=tuple(failures),
            status=final_status,
        )

    def _follow_up_items(
        self, observation: CycleObservation, result: DecisionResult
    ) -> tuple[dict[str, Any], ...]:
        items: list[dict[str, Any]] = []
        for gate in result.missing_gates:
            title = self._GATE_TITLES.get(
                gate, f"Resolve missing {gate.replace('_', ' ')} evidence"
            )
            items.append(
                self._work_item(
                    observation,
                    result,
                    "evidence",
                    title,
                    (
                        f"Decision {result.decision_id} cannot proceed until gate "
                        f"'{gate}' is validated by its trusted owner."
                    ),
                    discriminator=gate,
                )
            )

        if result.recommendation is Recommendation.HUMAN_APPROVAL_REQUIRED:
            items.append(
                self._work_item(
                    observation,
                    result,
                    "human_approval",
                    "Prepare an independent human approval package",
                    (
                        "Collect evidence, impact, rollback and decision provenance. "
                        "Agents cannot grant this authority."
                    ),
                )
            )
        elif result.recommendation is Recommendation.STOP_AND_ESCALATE:
            items.append(
                self._work_item(
                    observation,
                    result,
                    "governance_conflict",
                    "Resolve a policy, security or compliance conflict",
                    (
                        "Execution is stopped. Preserve evidence and route to the "
                        "formally appointed authority."
                    ),
                )
            )
        elif result.recommendation is Recommendation.CONSENSUS_REVIEW:
            items.append(
                self._work_item(
                    observation,
                    result,
                    "consensus_review",
                    "Obtain the missing independent swarm consensus",
                    (
                        "The decision is not executable until the required distinct reviewer "
                        "roles approve the same artifact and policy version."
                    ),
                )
            )
        elif result.recommendation is Recommendation.EXECUTIVE_AGENT_REVIEW:
            items.append(
                self._work_item(
                    observation,
                    result,
                    "executive_agent_review",
                    "Prepare an advisory executive-agent review",
                    (
                        "The review is advisory and cannot grant human, legal, financial "
                        "or production authority."
                    ),
                )
            )
        elif result.validation_required and result.execute_allowed:
            items.append(
                self._work_item(
                    observation,
                    result,
                    "validation",
                    "Validate the autonomous engineering action",
                    (
                        "Run the required unit, integration, security and architecture "
                        "checks before any merge or release."
                    ),
                )
            )
        return tuple(items)

    @staticmethod
    def _work_item(
        observation: CycleObservation,
        result: DecisionResult,
        work_type: str,
        title: str,
        description: str,
        *,
        discriminator: str = "",
    ) -> dict[str, Any]:
        decision_id = observation.request.decision_id
        source_key = f"{decision_id}:{work_type}:{discriminator}"
        dedupe_key = sha256(source_key.encode("utf-8")).hexdigest()
        work_item_id = str(uuid5(NAMESPACE_URL, "nexora-work-item:" + dedupe_key))
        return {
            "work_item_id": work_item_id,
            "dedupe_key": dedupe_key,
            "work_type": work_type,
            "title": title,
            "description": description,
            "source_ref": observation.source_ref,
            "decision_id": decision_id,
            "policy_version_id": observation.request.policy_version_id,
            "artifact_digest": observation.request.artifact_digest,
            "priority_score": result.priority_score,
            "confidence_score": result.confidence_score,
            "risk_score": result.risk_score,
        }
