"""Deterministic workflow state machine. Unknown transitions fail closed."""
from dataclasses import dataclass
from enum import StrEnum


class WorkflowState(StrEnum):
    REQUESTED = "requested"
    POLICY_VALIDATED = "policy_validated"
    VALIDATED = "validated"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    EXECUTED = "executed"
    REJECTED = "rejected"


_TRANSITIONS: dict[WorkflowState, frozenset[WorkflowState]] = {
    WorkflowState.REQUESTED: frozenset({WorkflowState.POLICY_VALIDATED, WorkflowState.REJECTED}),
    WorkflowState.POLICY_VALIDATED: frozenset({WorkflowState.VALIDATED, WorkflowState.REJECTED}),
    WorkflowState.VALIDATED: frozenset({WorkflowState.AWAITING_APPROVAL, WorkflowState.REJECTED}),
    WorkflowState.AWAITING_APPROVAL: frozenset({WorkflowState.APPROVED, WorkflowState.REJECTED}),
    WorkflowState.APPROVED: frozenset({WorkflowState.EXECUTED, WorkflowState.REJECTED}),
    WorkflowState.EXECUTED: frozenset(),
    WorkflowState.REJECTED: frozenset(),
}


@dataclass(frozen=True, slots=True)
class WorkflowInstance:
    instance_id: str
    state: WorkflowState
    version: int = 1


def transition(instance: WorkflowInstance, target: WorkflowState) -> WorkflowInstance:
    if target not in _TRANSITIONS.get(instance.state, frozenset()):
        raise ValueError(f"invalid_transition:{instance.state.value}->{target.value}")
    return WorkflowInstance(instance.instance_id, target, instance.version + 1)
