"""Mock-only execution boundary; no external adapters are implemented."""
from dataclasses import dataclass
from threading import Lock
from typing import Any

from control_plane.audit import InMemoryAuditChain
from control_plane.policy import Decision, PolicyEngine, PolicyEvidence


@dataclass(frozen=True, slots=True)
class ExecutionResult:
    request_id: str
    status: str
    reason: str
    output: dict[str, Any]


class MockExecutionGateway:
    def __init__(self, policy: PolicyEngine, audit: InMemoryAuditChain) -> None:
        self._policy = policy
        self._audit = audit
        self._results: dict[str, ExecutionResult] = {}
        self._lock = Lock()

    def execute(self, *, request_id: str, actor_id: str, action: str,
                payload: dict[str, Any], evidence: PolicyEvidence | None,
                approved_by: str | None) -> ExecutionResult:
        if not request_id or not actor_id or not action:
            raise ValueError("execution_identity_required")
        with self._lock:
            if request_id in self._results:
                return self._results[request_id]
            decision = self._policy.evaluate(evidence)
            if decision.decision is Decision.DENY:
                result = ExecutionResult(request_id, "denied", decision.reason, {})
                self._audit.append(f"{request_id}:denied", "execution.denied", actor_id,
                                   {"action": action, "reason": decision.reason})
            elif not approved_by:
                result = ExecutionResult(request_id, "blocked", "approval_missing", {})
                self._audit.append(f"{request_id}:blocked", "execution.blocked", actor_id,
                                   {"action": action, "reason": "approval_missing"})
            elif approved_by == actor_id:
                result = ExecutionResult(request_id, "blocked", "self_approval_forbidden", {})
                self._audit.append(f"{request_id}:blocked", "execution.blocked", actor_id,
                                   {"action": action, "reason": "self_approval_forbidden"})
            else:
                result = ExecutionResult(request_id, "simulated", "mock_adapter_only",
                                         {"accepted_action": action, "input": payload})
                self._audit.append(f"{request_id}:simulated", "execution.simulated", actor_id,
                                   {"action": action, "approved_by": approved_by,
                                    "result": result.output})
            self._results[request_id] = result
            return result
