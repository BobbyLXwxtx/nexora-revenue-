"""Deterministic NEXORA decision scoring and authority routing.

Scores rank evidence; they never create authority. Missing mandatory evidence produces
work for the swarm, while failed or prohibited gates stop the affected action.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any


class ActionType(StrEnum):
    DOCUMENTATION = "documentation"
    TEST_CREATION = "test_creation"
    DASHBOARD_UPDATE = "dashboard_update"
    CODE_GENERATION = "code_generation"
    CODE_MERGE = "code_merge"
    DATABASE_MIGRATION = "database_migration"
    INTERNAL_REPORT = "internal_report"
    LOCAL_VALIDATION = "local_validation"
    BACKLOG_MAINTENANCE = "backlog_maintenance"
    SANDBOX_INTEGRATION_TEST = "sandbox_integration_test"
    SECURITY_CONFIGURATION = "security_configuration"
    IDENTITY_CONFIGURATION = "identity_configuration"
    PRODUCTION_DEPLOYMENT = "production_deployment"
    EMAIL_SEND = "email_send"
    OUTBOUND_CALL = "outbound_call"
    OUTBOUND_SMS = "outbound_sms"
    CONTRACT_COMMITMENT = "contract_commitment"
    PAYMENT = "payment"
    FINANCIAL_OPERATION = "financial_operation"
    LEGAL_DECISION = "legal_decision"
    POLICY_AMENDMENT = "policy_amendment"


class TargetEnvironment(StrEnum):
    LOCAL = "local"
    CI = "ci"
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"


class GateStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    MISSING = "missing"


class Recommendation(StrEnum):
    EXECUTE = "execute"
    EXECUTE_WITH_VALIDATION = "execute_with_validation"
    EXECUTE_WITH_MONITORING = "execute_with_monitoring"
    CONSENSUS_REVIEW = "consensus_review"
    EXECUTIVE_AGENT_REVIEW = "executive_agent_review"
    HUMAN_APPROVAL_REQUIRED = "human_approval_required"
    CREATE_EVIDENCE_TASKS = "create_evidence_tasks"
    STOP_AND_ESCALATE = "stop_and_escalate"
    REJECT = "reject"
    BLOCKED_BY_CURRENT_SCOPE = "blocked_by_current_scope"


class RiskExposure(StrEnum):
    PRODUCTION_SYSTEM = "production_system"
    CUSTOMER_DATA = "customer_data"
    PII_ACCESS = "pii_access"
    FINANCIAL_TRANSACTION = "financial_transaction"
    SECURITY_CONTROL = "security_control"
    EXTERNAL_INTEGRATION = "external_integration"
    PAYMENT_SYSTEM = "payment_system"
    AUTHENTICATION_SYSTEM = "authentication_system"


REVIEWER_ROLES = frozenset({"architect", "security", "qa", "risk", "compliance"})
HARD_GATES = ("policy", "architecture", "security", "compliance", "budget", "data")
EXTERNAL_ACTIONS_BLOCKED = frozenset(
    {ActionType.EMAIL_SEND, ActionType.OUTBOUND_CALL, ActionType.OUTBOUND_SMS}
)
HUMAN_CONTROLLED_ACTIONS = frozenset(
    {
        ActionType.SECURITY_CONFIGURATION,
        ActionType.IDENTITY_CONFIGURATION,
        ActionType.CONTRACT_COMMITMENT,
        ActionType.PAYMENT,
        ActionType.FINANCIAL_OPERATION,
        ActionType.LEGAL_DECISION,
        ActionType.POLICY_AMENDMENT,
    }
)
SAFE_AUTONOMOUS_ACTIONS = frozenset(
    {
        ActionType.DOCUMENTATION,
        ActionType.TEST_CREATION,
        ActionType.DASHBOARD_UPDATE,
        ActionType.CODE_GENERATION,
        ActionType.INTERNAL_REPORT,
        ActionType.LOCAL_VALIDATION,
        ActionType.BACKLOG_MAINTENANCE,
    }
)
CONFIDENCE_PENALTIES = {
    "missing_requirements": 10,
    "missing_tests": 15,
    "missing_documentation": 5,
    "new_domain_logic": 10,
    "no_historical_similarity": 20,
    "high_complexity": 15,
    "failed_validation": 30,
}
RISK_ADDITIONS = {
    RiskExposure.PRODUCTION_SYSTEM: 20,
    RiskExposure.CUSTOMER_DATA: 15,
    RiskExposure.PII_ACCESS: 20,
    RiskExposure.FINANCIAL_TRANSACTION: 25,
    RiskExposure.SECURITY_CONTROL: 30,
    RiskExposure.EXTERNAL_INTEGRATION: 10,
    RiskExposure.PAYMENT_SYSTEM: 30,
    RiskExposure.AUTHENTICATION_SYSTEM: 35,
}


def _score(value: int, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise ValueError(f"{field}_must_be_integer_0_to_100")


@dataclass(frozen=True, slots=True)
class ConfidenceEvidence:
    source_reliability: int
    evidence_completeness: int
    historical_similarity: int
    validation_success: int

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            _score(value, key)

    def base_score(self, *, agent_agreement: int) -> float:
        _score(agent_agreement, "agent_agreement")
        return (
            self.source_reliability * 0.30
            + self.evidence_completeness * 0.25
            + self.historical_similarity * 0.20
            + self.validation_success * 0.15
            + agent_agreement * 0.10
        )


@dataclass(frozen=True, slots=True)
class RiskEvidence:
    security_risk: int
    financial_risk: int
    operational_risk: int
    customer_impact: int
    compliance_risk: int
    reputational_risk: int
    exposures: frozenset[RiskExposure] = frozenset()

    def __post_init__(self) -> None:
        for key in (
            "security_risk",
            "financial_risk",
            "operational_risk",
            "customer_impact",
            "compliance_risk",
            "reputational_risk",
        ):
            _score(getattr(self, key), key)
        if not all(isinstance(item, RiskExposure) for item in self.exposures):
            raise ValueError("risk_exposures_must_be_registered_values")

    def weighted_score(self) -> float:
        return (
            self.security_risk * 0.25
            + self.financial_risk * 0.20
            + self.operational_risk * 0.20
            + self.customer_impact * 0.15
            + self.compliance_risk * 0.10
            + self.reputational_risk * 0.10
        )


@dataclass(frozen=True, slots=True)
class GateEvidence:
    name: str
    status: GateStatus
    evidence_ref: str | None
    validator_id: str | None
    policy_version_id: str
    artifact_digest: str

    def __post_init__(self) -> None:
        if not self.name or not self.policy_version_id or not self.artifact_digest:
            raise ValueError("gate_identity_and_version_required")
        if not isinstance(self.status, GateStatus):
            raise ValueError("gate_status_must_be_registered_value")
        if len(self.artifact_digest) != 64 or any(
            char not in "0123456789abcdef" for char in self.artifact_digest
        ):
            raise ValueError("gate_artifact_digest_must_be_sha256")
        if self.status in {GateStatus.PASS, GateStatus.FAIL} and not (
            self.evidence_ref and self.validator_id
        ):
            raise ValueError("validated_gate_requires_evidence_and_validator")
        if self.status is GateStatus.MISSING and (self.evidence_ref or self.validator_id):
            raise ValueError("missing_gate_cannot_claim_evidence")


@dataclass(frozen=True, slots=True)
class ReviewerVote:
    role: str
    principal_id: str
    approved: bool
    evidence_ref: str
    policy_version_id: str
    artifact_digest: str

    def __post_init__(self) -> None:
        if (
            self.role not in REVIEWER_ROLES
            or not self.principal_id
            or not self.evidence_ref
            or not self.policy_version_id
        ):
            raise ValueError("reviewer_vote_provenance_required")
        if not isinstance(self.approved, bool):
            raise ValueError("reviewer_vote_approval_must_be_boolean")
        if len(self.artifact_digest) != 64 or any(
            char not in "0123456789abcdef" for char in self.artifact_digest
        ):
            raise ValueError("reviewer_vote_artifact_digest_must_be_sha256")


@dataclass(frozen=True, slots=True)
class DecisionRequest:
    decision_id: str
    requester_id: str
    action: ActionType
    environment: TargetEnvironment
    policy_version_id: str
    artifact_digest: str
    confidence: ConfidenceEvidence
    risk: RiskEvidence
    impact_score: int
    cost_score: int
    gates: tuple[GateEvidence, ...]
    reviewer_votes: tuple[ReviewerVote, ...] = ()
    missing_requirements: bool = False
    missing_tests: bool = False
    missing_documentation: bool = False
    new_domain_logic: bool = False
    high_complexity: bool = False
    failed_validation: bool = False

    def __post_init__(self) -> None:
        if not all(
            (self.decision_id, self.requester_id, self.policy_version_id, self.artifact_digest)
        ):
            raise ValueError("decision_identity_and_version_required")
        if not isinstance(self.action, ActionType) or not isinstance(
            self.environment, TargetEnvironment
        ):
            raise ValueError("decision_action_and_environment_must_be_registered_values")
        if len(self.artifact_digest) != 64 or any(
            char not in "0123456789abcdef" for char in self.artifact_digest
        ):
            raise ValueError("decision_artifact_digest_must_be_sha256")
        for flag in (
            self.missing_requirements,
            self.missing_tests,
            self.missing_documentation,
            self.new_domain_logic,
            self.high_complexity,
            self.failed_validation,
        ):
            if not isinstance(flag, bool):
                raise ValueError("decision_penalty_flags_must_be_boolean")
        if not isinstance(self.confidence, ConfidenceEvidence) or not isinstance(
            self.risk, RiskEvidence
        ):
            raise ValueError("decision_confidence_and_risk_evidence_required")
        _score(self.impact_score, "impact_score")
        _score(self.cost_score, "cost_score")
        if not isinstance(self.gates, tuple) or not all(
            isinstance(gate, GateEvidence) for gate in self.gates
        ):
            raise ValueError("decision_gate_evidence_must_be_validated")
        if not isinstance(self.reviewer_votes, tuple) or not all(
            isinstance(vote, ReviewerVote) for vote in self.reviewer_votes
        ):
            raise ValueError("decision_reviewer_votes_must_be_validated")
        names = [gate.name for gate in self.gates]
        if len(names) != len(set(names)):
            raise ValueError("duplicate_gate_evidence")
        for gate in self.gates:
            if (
                gate.policy_version_id != self.policy_version_id
                or gate.artifact_digest != self.artifact_digest
            ):
                raise ValueError("gate_evidence_version_or_artifact_mismatch")


@dataclass(frozen=True, slots=True)
class DecisionResult:
    decision_id: str
    confidence_score: int
    confidence_level: str
    risk_score: int
    risk_level: str
    impact_score: int
    cost_score: int
    priority_score: float
    policy_compliance_score: int
    recommendation: Recommendation
    execute_allowed: bool
    validation_required: bool
    audit_required: bool
    human_approval_required: bool
    consensus_approvals: int
    consensus_reviewers: int
    reasons: tuple[str, ...]
    missing_gates: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["recommendation"] = self.recommendation.value
        return result


def _confidence_level(score: int) -> str:
    if score >= 95:
        return "very_high"
    if score >= 90:
        return "high"
    if score >= 80:
        return "acceptable"
    if score >= 70:
        return "moderate"
    if score >= 60:
        return "low"
    return "insufficient"


def _risk_level(score: int) -> str:
    if score <= 15:
        return "very_low"
    if score <= 30:
        return "low"
    if score <= 50:
        return "medium"
    if score <= 75:
        return "high"
    return "critical"


def _valid_votes(request: DecisionRequest) -> tuple[ReviewerVote, ...]:
    votes = tuple(
        vote
        for vote in request.reviewer_votes
        if vote.role in REVIEWER_ROLES
        and vote.principal_id
        and vote.principal_id != request.requester_id
        and vote.evidence_ref
        and vote.policy_version_id == request.policy_version_id
        and vote.artifact_digest == request.artifact_digest
    )
    roles = [vote.role for vote in votes]
    principals = [vote.principal_id for vote in votes]
    if len(roles) != len(set(roles)) or len(principals) != len(set(principals)):
        return ()
    return votes


class DecisionEngine:
    """Evaluate evidence deterministically; never infer or grant authority."""

    def evaluate(self, request: DecisionRequest) -> DecisionResult:
        votes = _valid_votes(request)
        approvals = sum(vote.approved for vote in votes)
        agreement = round(approvals * 100 / len(REVIEWER_ROLES))
        confidence = request.confidence.base_score(agent_agreement=agreement)
        penalties = {
            "missing_requirements": request.missing_requirements,
            "missing_tests": request.missing_tests,
            "missing_documentation": request.missing_documentation,
            "new_domain_logic": request.new_domain_logic,
            "no_historical_similarity": request.confidence.historical_similarity == 0,
            "high_complexity": request.high_complexity,
            "failed_validation": request.failed_validation,
        }
        reasons = [
            f"confidence_penalty:{name}:{CONFIDENCE_PENALTIES[name]}"
            for name, enabled in penalties.items()
            if enabled
        ]
        confidence -= sum(
            CONFIDENCE_PENALTIES[name] for name, enabled in penalties.items() if enabled
        )
        confidence_score = max(0, min(100, round(confidence)))

        exposures = set(request.risk.exposures)
        if request.environment is TargetEnvironment.PRODUCTION:
            exposures.add(RiskExposure.PRODUCTION_SYSTEM)
        if request.action in EXTERNAL_ACTIONS_BLOCKED | {ActionType.SANDBOX_INTEGRATION_TEST}:
            exposures.add(RiskExposure.EXTERNAL_INTEGRATION)
        if request.action in {ActionType.PAYMENT, ActionType.FINANCIAL_OPERATION}:
            exposures.add(RiskExposure.FINANCIAL_TRANSACTION)
        if request.action is ActionType.PAYMENT:
            exposures.add(RiskExposure.PAYMENT_SYSTEM)
        if request.action is ActionType.IDENTITY_CONFIGURATION:
            exposures.add(RiskExposure.AUTHENTICATION_SYSTEM)
        if request.action is ActionType.SECURITY_CONFIGURATION:
            exposures.add(RiskExposure.SECURITY_CONTROL)
        risk_value = request.risk.weighted_score() + sum(
            RISK_ADDITIONS[item] for item in exposures
        )
        risk_score = max(0, min(100, round(risk_value)))
        priority = max(
            0.0,
            min(
                100.0,
                round(
                    request.impact_score * confidence_score / 100
                    - risk_score * 0.5
                    - request.cost_score * 0.25,
                    2,
                ),
            ),
        )

        gates = {gate.name: gate for gate in request.gates}
        action = request.action
        required = set(HARD_GATES)
        if action is ActionType.DATABASE_MIGRATION:
            required.add("rollback")
            if request.environment in {TargetEnvironment.STAGING, TargetEnvironment.PRODUCTION}:
                required.add("human_approval")
        elif action is ActionType.CODE_MERGE:
            required.update({"tests", "code_review", "dependency_scan", "branch_protection"})
        elif action is ActionType.PRODUCTION_DEPLOYMENT:
            required.update(
                {
                    "tests",
                    "rollback",
                    "release_authorization",
                    "branch_protection",
                    "human_approval",
                }
            )
        elif action in {
            ActionType.SECURITY_CONFIGURATION,
            ActionType.IDENTITY_CONFIGURATION,
        }:
            required.update({"tests", "security_board_approval", "human_approval"})
        elif action in HUMAN_CONTROLLED_ACTIONS:
            required.add("human_approval")
        elif action is ActionType.SANDBOX_INTEGRATION_TEST:
            required.add("sandbox_approval")

        failed = sorted(
            name
            for name in required
            if name in gates and gates[name].status is GateStatus.FAIL
        )
        missing = sorted(
            name
            for name in required
            if name not in gates or gates[name].status is GateStatus.MISSING
        )
        policy_score = (
            100 if gates.get("policy") and gates["policy"].status is GateStatus.PASS else 0
        )

        # Failed governing gates have precedence over scoring and action classes.
        if failed:
            reasons.extend(f"gate_failed:{name}" for name in failed)
            stop = bool(set(failed) & {"policy", "security", "compliance"})
            recommendation = (
                Recommendation.STOP_AND_ESCALATE if stop else Recommendation.REJECT
            )
            return self._result(
                request,
                confidence_score,
                risk_score,
                recommendation,
                False,
                True,
                stop,
                approvals,
                len(votes),
                reasons,
                (),
                priority,
                policy_score,
            )

        # Current NEXORA product scope has no outbound send/call/SMS capability.
        if action in EXTERNAL_ACTIONS_BLOCKED:
            reasons.append("current_nexora_scope_prohibits_outbound_customer_contact")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.BLOCKED_BY_CURRENT_SCOPE,
                False,
                True,
                True,
                approvals,
                len(votes),
                reasons,
                (),
                priority,
                policy_score,
            )

        if action in HUMAN_CONTROLLED_ACTIONS:
            reasons.append("separate_human_authority_and_governed_workflow_required")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.HUMAN_APPROVAL_REQUIRED,
                False,
                True,
                True,
                approvals,
                len(votes),
                reasons,
                tuple(missing),
                priority,
                policy_score,
            )

        if action in {
            ActionType.PRODUCTION_DEPLOYMENT,
            ActionType.SECURITY_CONFIGURATION,
            ActionType.IDENTITY_CONFIGURATION,
        } and missing:
            reasons.append("independent_human_security_or_release_authority_required")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.HUMAN_APPROVAL_REQUIRED,
                False,
                True,
                True,
                approvals,
                len(votes),
                reasons,
                tuple(missing),
                priority,
                policy_score,
            )

        if (
            action is ActionType.DATABASE_MIGRATION
            and request.environment in {TargetEnvironment.STAGING, TargetEnvironment.PRODUCTION}
        ):
            reasons.append("non_ci_database_migration_requires_dba_and_release_authority")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.HUMAN_APPROVAL_REQUIRED,
                False,
                True,
                True,
                approvals,
                len(votes),
                reasons,
                tuple(missing),
                priority,
                policy_score,
            )

        if confidence_score < 70 or risk_score > 70:
            reasons.append("human_approval_threshold_reached")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.HUMAN_APPROVAL_REQUIRED,
                False,
                True,
                True,
                approvals,
                len(votes),
                reasons,
                tuple(missing),
                priority,
                policy_score,
            )

        if missing:
            reasons.extend(f"gate_evidence_missing:{name}" for name in missing)
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.CREATE_EVIDENCE_TASKS,
                False,
                True,
                False,
                approvals,
                len(votes),
                reasons,
                tuple(missing),
                priority,
                policy_score,
            )

        if action is ActionType.PRODUCTION_DEPLOYMENT:
            if confidence_score < 95 or risk_score > 20:
                reasons.append("production_release_threshold_not_met")
                return self._result(
                    request,
                    confidence_score,
                    risk_score,
                    Recommendation.HUMAN_APPROVAL_REQUIRED,
                    False,
                    True,
                    True,
                    approvals,
                    len(votes),
                    reasons,
                    (),
                    priority,
                    policy_score,
                )
            reasons.append("human_authorized_release_may_proceed_with_canary_and_rollback")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.EXECUTE_WITH_MONITORING,
                True,
                True,
                False,
                approvals,
                len(votes),
                reasons,
                (),
                priority,
                policy_score,
            )

        if action is ActionType.DATABASE_MIGRATION:
            if confidence_score < 97 or risk_score > 15:
                reasons.append("database_migration_threshold_not_met")
                return self._result(
                    request,
                    confidence_score,
                    risk_score,
                    Recommendation.CONSENSUS_REVIEW,
                    False,
                    True,
                    False,
                    approvals,
                    len(votes),
                    reasons,
                    (),
                    priority,
                    policy_score,
                )

        if action is ActionType.SANDBOX_INTEGRATION_TEST and request.environment not in {
            TargetEnvironment.CI,
            TargetEnvironment.DEVELOPMENT,
        }:
            reasons.append("sandbox_tests_are_limited_to_ci_or_development")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.HUMAN_APPROVAL_REQUIRED,
                False,
                True,
                True,
                approvals,
                len(votes),
                reasons,
                (),
                priority,
                policy_score,
            )

        if action not in SAFE_AUTONOMOUS_ACTIONS | {
            ActionType.CODE_MERGE,
            ActionType.DATABASE_MIGRATION,
            ActionType.SANDBOX_INTEGRATION_TEST,
        }:
            reasons.append("action_has_no_registered_autonomous_execution_policy")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.HUMAN_APPROVAL_REQUIRED,
                False,
                True,
                True,
                approvals,
                len(votes),
                reasons,
                (),
                priority,
                policy_score,
            )

        if request.environment in {TargetEnvironment.STAGING, TargetEnvironment.PRODUCTION}:
            reasons.append("autonomous_changes_are_limited_to_nonproduction_environments")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.HUMAN_APPROVAL_REQUIRED,
                False,
                True,
                True,
                approvals,
                len(votes),
                reasons,
                (),
                priority,
                policy_score,
            )

        if 70 <= confidence_score <= 79:
            reasons.append("executive_agent_review_is_advisory_not_authorizing")
            return self._result(
                request,
                confidence_score,
                risk_score,
                Recommendation.EXECUTIVE_AGENT_REVIEW,
                False,
                True,
                False,
                approvals,
                len(votes),
                reasons,
                (),
                priority,
                policy_score,
            )

        if action is ActionType.CODE_MERGE:
            if confidence_score < 90 or risk_score > 25:
                reasons.append("code_merge_score_threshold_not_met")
                return self._result(
                    request, confidence_score, risk_score,
                    Recommendation.CONSENSUS_REVIEW, False, True, False,
                    approvals, len(votes), reasons, (), priority, policy_score
                )
            if len(votes) != len(REVIEWER_ROLES) or approvals < 4:
                reasons.append("merge_requires_four_of_five_independent_reviewer_votes")
                return self._result(
                    request, confidence_score, risk_score,
                    Recommendation.CONSENSUS_REVIEW, False, True, False,
                    approvals, len(votes), reasons, (), priority, policy_score
                )
            recommendation = (
                Recommendation.EXECUTE
                if approvals == 5 and confidence_score >= 95 and risk_score <= 20
                else Recommendation.EXECUTE_WITH_MONITORING
            )
            reasons.append("merge_controls_and_independent_review_evidence_passed")
            return self._result(
                request, confidence_score, risk_score, recommendation, True, False, False,
                approvals, len(votes), reasons, (), priority, policy_score
            )

        # Specific action thresholds take precedence over generic consensus bands.
        if action is ActionType.CODE_GENERATION:
            if confidence_score < 90 or risk_score > 25:
                reasons.append("code_generation_threshold_requires_confidence_90_and_risk_25_or_lower")
                return self._result(
                    request, confidence_score, risk_score,
                    Recommendation.CONSENSUS_REVIEW, False, True, False,
                    approvals, len(votes), reasons, (), priority, policy_score
                )
            reasons.append("code_generation_requires_post_generation_validation")
            return self._result(
                request, confidence_score, risk_score,
                Recommendation.EXECUTE_WITH_VALIDATION, True, True, False,
                approvals, len(votes), reasons, (), priority, policy_score
            )

        if action is ActionType.DATABASE_MIGRATION:
            if confidence_score < 97 or risk_score > 15:
                reasons.append("database_migration_threshold_not_met")
                return self._result(
                    request, confidence_score, risk_score,
                    Recommendation.CONSENSUS_REVIEW, False, True, False,
                    approvals, len(votes), reasons, (), priority, policy_score
                )
            reasons.append("database_migration_requires_post_apply_verification")
            return self._result(
                request, confidence_score, risk_score,
                Recommendation.EXECUTE_WITH_VALIDATION, True, True, False,
                approvals, len(votes), reasons, (), priority, policy_score
            )

        if action is ActionType.INTERNAL_REPORT:
            if confidence_score < 98 or risk_score > 10:
                reasons.append("internal_report_requires_confidence_98_and_risk_10_or_lower")
                return self._result(
                    request, confidence_score, risk_score,
                    Recommendation.CONSENSUS_REVIEW, False, True, False,
                    approvals, len(votes), reasons, (), priority, policy_score
                )
            reasons.append("internal_report_prepared_for_validated_publication")
            return self._result(
                request, confidence_score, risk_score,
                Recommendation.EXECUTE_WITH_VALIDATION, True, True, False,
                approvals, len(votes), reasons, (), priority, policy_score
            )

        if 80 <= confidence_score <= 89 and risk_score <= 50:
            if len(votes) != len(REVIEWER_ROLES):
                reasons.append("complete_five_role_consensus_required")
                return self._result(
                    request,
                    confidence_score,
                    risk_score,
                    Recommendation.CONSENSUS_REVIEW,
                    False,
                    True,
                    False,
                    approvals,
                    len(votes),
                    reasons,
                    (),
                    priority,
                    policy_score,
                )
            if approvals == 5:
                recommendation = Recommendation.EXECUTE
                allowed = True
            elif approvals == 4:
                recommendation = Recommendation.EXECUTE_WITH_MONITORING
                allowed = True
            elif approvals == 3:
                recommendation = Recommendation.CONSENSUS_REVIEW
                allowed = False
            else:
                recommendation = Recommendation.REJECT
                allowed = False
            reasons.append(f"independent_consensus:{approvals}_of_5")
            return self._result(
                request,
                confidence_score,
                risk_score,
                recommendation,
                allowed,
                True,
                False,
                approvals,
                len(votes),
                reasons,
                (),
                priority,
                policy_score,
            )

        if confidence_score >= 95 and risk_score <= 20:
            recommendation = Recommendation.EXECUTE
            allowed = True
        elif confidence_score >= 90 and risk_score <= 35:
            recommendation = Recommendation.EXECUTE_WITH_VALIDATION
            allowed = True
        else:
            recommendation = Recommendation.CONSENSUS_REVIEW
            allowed = False
            reasons.append("decision_falls_outside_autonomous_score_bands")

        return self._result(
            request,
            confidence_score,
            risk_score,
            recommendation,
            allowed,
            recommendation is not Recommendation.EXECUTE,
            False,
            approvals,
            len(votes),
            reasons,
            (),
            priority,
            policy_score,
        )

    @staticmethod
    def _result(
        request: DecisionRequest,
        confidence: int,
        risk: int,
        recommendation: Recommendation,
        allowed: bool,
        validation: bool,
        human: bool,
        approvals: int,
        reviewers: int,
        reasons: list[str],
        missing: tuple[str, ...],
        priority: float,
        policy_score: int,
    ) -> DecisionResult:
        return DecisionResult(
            decision_id=request.decision_id,
            confidence_score=confidence,
            confidence_level=_confidence_level(confidence),
            risk_score=risk,
            risk_level=_risk_level(risk),
            impact_score=request.impact_score,
            cost_score=request.cost_score,
            priority_score=priority,
            policy_compliance_score=policy_score,
            recommendation=recommendation,
            execute_allowed=allowed,
            validation_required=validation,
            audit_required=True,
            human_approval_required=human,
            consensus_approvals=approvals,
            consensus_reviewers=reviewers,
            reasons=tuple(reasons),
            missing_gates=missing,
        )
