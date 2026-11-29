import pytest

from control_plane.audit import InMemoryAuditChain
from control_plane.execution import MockExecutionGateway
from control_plane.policy import Decision, PolicyEngine, PolicyEvidence
from control_plane.workflow import WorkflowInstance, WorkflowState, transition


def approved_evidence() -> PolicyEvidence:
    return PolicyEvidence("POL-TEST-001", "1.0.0", "approved", "mock.record_test_event",
                          "user-test", compliance_validated=True, budget_validated=True,
                          data_validated=True)


def test_policy_fails_closed_when_evidence_missing() -> None:
    result = PolicyEngine().evaluate(None)
    assert result.decision is Decision.DENY
    assert result.reason == "policy_evidence_missing"


def test_policy_requires_approved_and_validated_evidence() -> None:
    engine = PolicyEngine()
    assert engine.evaluate(approved_evidence()).decision is Decision.ALLOW
    invalid = PolicyEvidence("P", "1", "draft", "action", "user",
                             compliance_validated=True, budget_validated=True, data_validated=True)
    assert engine.evaluate(invalid).decision is Decision.DENY


def test_workflow_rejects_skipped_states() -> None:
    instance = WorkflowInstance("wf-1", WorkflowState.REQUESTED)
    with pytest.raises(ValueError, match="invalid_transition"):
        transition(instance, WorkflowState.APPROVED)


def test_workflow_increments_version() -> None:
    updated = transition(WorkflowInstance("wf-1", WorkflowState.REQUESTED),
                         WorkflowState.POLICY_VALIDATED)
    assert updated.version == 2
    assert updated.state is WorkflowState.POLICY_VALIDATED


def test_gateway_is_idempotent_and_mock_only() -> None:
    audit = InMemoryAuditChain()
    gateway = MockExecutionGateway(PolicyEngine(), audit)
    args = dict(request_id="req-1", actor_id="requester", action="mock.record_test_event",
                payload={"case": "synthetic"}, evidence=approved_evidence(), approved_by="approver")
    first = gateway.execute(**args)
    assert gateway.execute(**args) == first
    assert first.status == "simulated"
    assert len(audit.events) == 1
    assert audit.verify()


def test_gateway_blocks_self_approval() -> None:
    gateway = MockExecutionGateway(PolicyEngine(), InMemoryAuditChain())
    result = gateway.execute(request_id="req-2", actor_id="same-user",
                             action="mock.record_test_event", payload={},
                             evidence=approved_evidence(), approved_by="same-user")
    assert result.status == "blocked"
    assert result.reason == "self_approval_forbidden"


def test_audit_chain_verifies() -> None:
    audit = InMemoryAuditChain()
    audit.append("e1", "test.created", "tester", {"x": 1})
    audit.append("e2", "test.checked", "tester", {"x": 2})
    assert audit.verify()
