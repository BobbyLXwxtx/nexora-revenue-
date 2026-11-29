"""Tests for deterministic decision scoring and authority boundaries."""

# ruff: noqa: I001

from __future__ import annotations

from uuid import uuid4

import pytest

from control_plane.decision_engine import (
    ActionType,
    ConfidenceEvidence,
    DecisionEngine,
    DecisionRequest,
    GateEvidence,
    GateStatus,
    Recommendation,
    ReviewerVote,
    RiskEvidence,
    RiskExposure,
    TargetEnvironment,
)


DIGEST = "a" * 64
POLICY = "policy-v1"


def gates(*names: str) -> tuple[GateEvidence, ...]:
    selected = names or ("policy", "architecture", "security", "compliance", "budget", "data")
    return tuple(
        GateEvidence(
            name=name,
            status=GateStatus.PASS,
            evidence_ref=f"evidence:{name}",
            validator_id=f"validator:{name}",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        for name in selected
    )


def votes(approvals: int = 5) -> tuple[ReviewerVote, ...]:
    roles = ("architect", "security", "qa", "risk", "compliance")
    return tuple(
        ReviewerVote(
            role=role,
            principal_id=f"reviewer-{index}",
            approved=index < approvals,
            evidence_ref=f"review:{role}",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        )
        for index, role in enumerate(roles)
    )


def request(
    *,
    action: ActionType = ActionType.DOCUMENTATION,
    environment: TargetEnvironment = TargetEnvironment.DEVELOPMENT,
    confidence: ConfidenceEvidence | None = None,
    risk: RiskEvidence | None = None,
    approvals: int = 5,
    reviewer_votes: tuple[ReviewerVote, ...] | None = None,
    gate_evidence: tuple[GateEvidence, ...] | None = None,
    **flags,
) -> DecisionRequest:
    return DecisionRequest(
        decision_id=str(uuid4()),
        requester_id="engineering-agent",
        action=action,
        environment=environment,
        policy_version_id=POLICY,
        artifact_digest=DIGEST,
        confidence=confidence or ConfidenceEvidence(100, 100, 100, 100),
        risk=risk or RiskEvidence(0, 0, 0, 0, 0, 0),
        impact_score=70,
        cost_score=5,
        gates=gate_evidence if gate_evidence is not None else gates(),
        reviewer_votes=reviewer_votes if reviewer_votes is not None else votes(approvals),
        **flags,
    )


def test_high_confidence_low_risk_documentation_can_execute() -> None:
    result = DecisionEngine().evaluate(request())
    assert result.confidence_score == 100
    assert result.risk_score == 0
    assert result.recommendation is Recommendation.EXECUTE
    assert result.execute_allowed is True
    assert result.policy_compliance_score == 100
    assert result.audit_required is True


def test_confidence_penalties_are_deterministic_and_additive() -> None:
    result = DecisionEngine().evaluate(
        request(
            missing_requirements=True,
            missing_tests=True,
            missing_documentation=True,
            new_domain_logic=True,
            high_complexity=True,
            failed_validation=True,
        )
    )
    # All five independent reviewers approve; configured deductions total 85.
    assert result.confidence_score == 15
    assert result.recommendation is Recommendation.HUMAN_APPROVAL_REQUIRED


def test_risk_weights_and_dynamic_exposure_adjustments_are_clamped() -> None:
    risk = RiskEvidence(
        security_risk=100,
        financial_risk=100,
        operational_risk=100,
        customer_impact=100,
        compliance_risk=100,
        reputational_risk=100,
    )
    result = DecisionEngine().evaluate(request(risk=risk))
    assert result.risk_score == 100
    assert result.risk_level == "critical"
    assert result.recommendation is Recommendation.HUMAN_APPROVAL_REQUIRED


def test_missing_gate_creates_follow_up_evidence_work_instead_of_guessing() -> None:
    result = DecisionEngine().evaluate(
        request(gate_evidence=gates("policy", "architecture", "security", "compliance", "budget"))
    )
    assert result.recommendation is Recommendation.CREATE_EVIDENCE_TASKS
    assert result.execute_allowed is False
    assert result.missing_gates == ("data",)


def test_failed_security_or_policy_gate_stops_and_escalates() -> None:
    evidence = list(gates())
    evidence[2] = GateEvidence(
        name="security",
        status=GateStatus.FAIL,
        evidence_ref="scan:critical",
        validator_id="security-validator",
        policy_version_id=POLICY,
        artifact_digest=DIGEST,
    )
    result = DecisionEngine().evaluate(request(gate_evidence=tuple(evidence)))
    assert result.recommendation is Recommendation.STOP_AND_ESCALATE
    assert result.execute_allowed is False


@pytest.mark.parametrize(
    ("approvals", "expected"),
    [
        (5, Recommendation.EXECUTE),
        (4, Recommendation.EXECUTE_WITH_MONITORING),
        (3, Recommendation.CONSENSUS_REVIEW),
        (2, Recommendation.REJECT),
    ],
)
def test_five_role_consensus_thresholds(approvals: int, expected: Recommendation) -> None:
    evidence = ConfidenceEvidence(85, 85, 85, 85)
    result = DecisionEngine().evaluate(
        request(confidence=evidence, approvals=approvals)
    )
    assert result.recommendation is expected
    assert result.consensus_approvals == approvals


def test_incomplete_or_self_referential_consensus_cannot_execute() -> None:
    reviewer_votes = votes()
    reviewer_votes = reviewer_votes[:-1] + (
        ReviewerVote(
            role="compliance",
            principal_id="engineering-agent",
            approved=True,
            evidence_ref="review:compliance",
            policy_version_id=POLICY,
            artifact_digest=DIGEST,
        ),
    )
    result = DecisionEngine().evaluate(
        request(
            confidence=ConfidenceEvidence(85, 85, 85, 85),
            reviewer_votes=reviewer_votes,
        )
    )
    assert result.consensus_reviewers == 4
    assert result.execute_allowed is False
    assert result.recommendation is Recommendation.CONSENSUS_REVIEW


def test_code_generation_enforces_its_tighter_risk_limit() -> None:
    risk = RiskEvidence(0, 0, 100, 0, 0, 0, frozenset())
    result = DecisionEngine().evaluate(request(action=ActionType.CODE_GENERATION, risk=risk))
    assert result.risk_score == 20
    assert result.recommendation is Recommendation.EXECUTE_WITH_VALIDATION
    above_limit = DecisionEngine().evaluate(
        request(
            action=ActionType.CODE_GENERATION,
            risk=RiskEvidence(
                0, 0, 100, 0, 0, 0,
                frozenset({RiskExposure.EXTERNAL_INTEGRATION}),
            ),
        )
    )
    assert above_limit.risk_score == 30
    assert above_limit.execute_allowed is False


def test_database_migration_requires_97_confidence_15_risk_and_rollback() -> None:
    migration = request(
        action=ActionType.DATABASE_MIGRATION,
        confidence=ConfidenceEvidence(100, 100, 100, 100),
        gate_evidence=gates(
            "policy", "architecture", "security", "compliance", "budget", "data", "rollback"
        ),
    )
    result = DecisionEngine().evaluate(migration)
    assert result.confidence_score == 100
    assert result.risk_score == 0
    assert result.execute_allowed is True
    assert result.validation_required is True


def test_production_deployment_requires_independent_release_authorization() -> None:
    required = (
        "policy", "architecture", "security", "compliance", "budget", "data",
        "tests", "rollback", "branch_protection", "release_authorization", "human_approval",
    )
    missing = DecisionEngine().evaluate(
        request(
            action=ActionType.PRODUCTION_DEPLOYMENT,
            environment=TargetEnvironment.PRODUCTION,
            gate_evidence=gates(*required[:-1]),
        )
    )
    assert missing.recommendation is Recommendation.HUMAN_APPROVAL_REQUIRED
    assert missing.human_approval_required is True
    approved = DecisionEngine().evaluate(
        request(
            action=ActionType.PRODUCTION_DEPLOYMENT,
            environment=TargetEnvironment.PRODUCTION,
            gate_evidence=gates(*required),
        )
    )
    assert approved.recommendation is Recommendation.EXECUTE_WITH_MONITORING
    assert approved.execute_allowed is True
    assert approved.risk_score == 20


@pytest.mark.parametrize(
    "action",
    [ActionType.EMAIL_SEND, ActionType.OUTBOUND_CALL, ActionType.OUTBOUND_SMS],
)
def test_outbound_customer_contact_is_blocked_by_current_scope(action: ActionType) -> None:
    result = DecisionEngine().evaluate(request(action=action))
    assert result.recommendation is Recommendation.BLOCKED_BY_CURRENT_SCOPE
    assert result.execute_allowed is False
    assert result.human_approval_required is True


@pytest.mark.parametrize(
    "action",
    [
        ActionType.PAYMENT,
        ActionType.FINANCIAL_OPERATION,
        ActionType.LEGAL_DECISION,
        ActionType.CONTRACT_COMMITMENT,
        ActionType.POLICY_AMENDMENT,
        ActionType.SECURITY_CONFIGURATION,
        ActionType.IDENTITY_CONFIGURATION,
    ],
)
def test_critical_actions_never_become_agent_authorized(action: ActionType) -> None:
    result = DecisionEngine().evaluate(request(action=action))
    assert result.recommendation is Recommendation.HUMAN_APPROVAL_REQUIRED
    assert result.execute_allowed is False
    assert result.human_approval_required is True


def test_staging_and_production_do_not_use_generic_auto_execution() -> None:
    result = DecisionEngine().evaluate(
        request(action=ActionType.DOCUMENTATION, environment=TargetEnvironment.PRODUCTION)
    )
    assert result.recommendation is Recommendation.HUMAN_APPROVAL_REQUIRED
    assert result.execute_allowed is False


def test_vote_artifact_or_policy_drift_invalidates_consensus() -> None:
    invalid = votes()
    invalid = invalid[:-1] + (
        ReviewerVote(
            role="compliance",
            principal_id="reviewer-4",
            approved=True,
            evidence_ref="review:compliance",
            policy_version_id="old-policy",
            artifact_digest=DIGEST,
        ),
    )
    result = DecisionEngine().evaluate(
        request(confidence=ConfidenceEvidence(85, 85, 85, 85), reviewer_votes=invalid)
    )
    assert result.consensus_reviewers == 4
    assert result.execute_allowed is False


def test_code_merge_requires_high_score_protected_branch_and_four_reviewers() -> None:
    required = (
        "policy", "architecture", "security", "compliance", "budget", "data",
        "tests", "code_review", "dependency_scan", "branch_protection",
    )
    approved = DecisionEngine().evaluate(
        request(
            action=ActionType.CODE_MERGE,
            gate_evidence=gates(*required),
            approvals=4,
        )
    )
    assert approved.confidence_score == 98
    assert approved.recommendation is Recommendation.EXECUTE_WITH_MONITORING
    assert approved.execute_allowed is True
    assert approved.validation_required is False

    three_votes = DecisionEngine().evaluate(
        request(
            action=ActionType.CODE_MERGE,
            gate_evidence=gates(*required),
            approvals=3,
        )
    )
    assert three_votes.recommendation is Recommendation.CONSENSUS_REVIEW
    assert three_votes.execute_allowed is False


def test_code_generation_migration_and_internal_report_keep_their_own_thresholds() -> None:
    moderate = ConfidenceEvidence(85, 85, 85, 85)
    assert DecisionEngine().evaluate(
        request(action=ActionType.CODE_GENERATION, confidence=moderate, approvals=5)
    ).execute_allowed is False
    migration_gates = gates(
        "policy", "architecture", "security", "compliance", "budget", "data", "rollback"
    )
    assert DecisionEngine().evaluate(
        request(
            action=ActionType.DATABASE_MIGRATION,
            confidence=moderate,
            gate_evidence=migration_gates,
            approvals=5,
        )
    ).execute_allowed is False
    assert DecisionEngine().evaluate(
        request(action=ActionType.INTERNAL_REPORT, confidence=moderate, approvals=5)
    ).execute_allowed is False


def test_internal_reporting_requires_98_confidence_and_risk_10_or_lower() -> None:
    result = DecisionEngine().evaluate(request(action=ActionType.INTERNAL_REPORT))
    assert result.confidence_score == 100
    assert result.risk_score == 0
    assert result.execute_allowed is True
    assert result.validation_required is True
    higher_risk = DecisionEngine().evaluate(
        request(
            action=ActionType.INTERNAL_REPORT,
            risk=RiskEvidence(0, 0, 55, 0, 0, 0),
        )
    )
    assert higher_risk.risk_score == 11
    assert higher_risk.execute_allowed is False


def test_out_of_range_scores_and_gate_version_drift_are_rejected() -> None:
    with pytest.raises(ValueError, match="0_to_100"):
        ConfidenceEvidence(101, 100, 100, 100)
    wrong_gate = GateEvidence(
        name="policy",
        status=GateStatus.PASS,
        evidence_ref="evidence:policy",
        validator_id="policy-validator",
        policy_version_id="older-policy",
        artifact_digest=DIGEST,
    )
    with pytest.raises(ValueError, match="version_or_artifact_mismatch"):
        request(gate_evidence=(wrong_gate,))
