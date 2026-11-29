"""Fail-closed policy boundary. Production evidence must come from trusted records."""
from dataclasses import dataclass
from enum import StrEnum


class Decision(StrEnum):
    ALLOW = "allow"
    DENY = "deny"


@dataclass(frozen=True, slots=True)
class PolicyEvidence:
    policy_id: str
    version: str
    status: str
    action: str
    subject_id: str
    approval_id: str | None = None
    compliance_validated: bool = False
    budget_validated: bool = False
    data_validated: bool = False


@dataclass(frozen=True, slots=True)
class PolicyResult:
    decision: Decision
    reason: str
    policy_id: str | None = None
    policy_version: str | None = None


class PolicyEngine:
    """Minimal deterministic policy evaluator; unknowns always deny."""

    def evaluate(self, evidence: PolicyEvidence | None) -> PolicyResult:
        if evidence is None:
            return PolicyResult(Decision.DENY, "policy_evidence_missing")
        if not evidence.policy_id or not evidence.version or not evidence.subject_id:
            return PolicyResult(Decision.DENY, "policy_identity_incomplete")
        if evidence.status != "approved":
            return PolicyResult(
                Decision.DENY, "policy_not_approved", evidence.policy_id, evidence.version
            )
        if not evidence.action:
            return PolicyResult(
                Decision.DENY, "action_missing", evidence.policy_id, evidence.version
            )
        validations_present = (
            evidence.compliance_validated
            and evidence.budget_validated
            and evidence.data_validated
        )
        if not validations_present:
            return PolicyResult(
                Decision.DENY,
                "mandatory_validation_missing",
                evidence.policy_id,
                evidence.version,
            )
        return PolicyResult(Decision.ALLOW, "validated", evidence.policy_id, evidence.version)
