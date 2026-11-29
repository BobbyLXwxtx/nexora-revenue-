"""Unit tests for safe assumption records and append-only registry."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from uuid import uuid4

import pytest

from control_plane.assumptions import AssumptionRecord, InMemoryAssumptionRegistry


def assumption(**overrides) -> AssumptionRecord:
    values = {
        "decision_id": str(uuid4()),
        "topic": "dashboard layout choice",
        "scope": "ui_layout",
        "reason": "The approved design system does not prescribe this spacing detail.",
        "decision": "Use the existing spacing token from the approved UI standard.",
        "source_ref": "approved:standard:design-system:v1",
        "confidence_score": 92,
        "policy_version_id": "policy-v1",
        "artifact_digest": "c" * 64,
        "created_by": "design-agent",
    }
    values.update(overrides)
    return AssumptionRecord.create(**values)


def test_safe_assumption_is_frozen_and_append_only() -> None:
    record = assumption()
    registry = InMemoryAssumptionRegistry()
    registry.append(record)
    assert registry.records == (record,)
    with pytest.raises(FrozenInstanceError):
        record.topic = "mutated"
    with pytest.raises(ValueError, match="duplicate_assumption_id"):
        registry.append(record)


@pytest.mark.parametrize(
    "scope",
    ["policy", "legal", "security", "identity", "consent", "budget", "pricing", "production"],
)
def test_governing_or_high_risk_assumptions_are_rejected(scope: str) -> None:
    with pytest.raises(ValueError, match="cannot_override_governance"):
        assumption(scope=scope)


def test_assumption_requires_an_approved_internal_source_reference() -> None:
    with pytest.raises(ValueError, match="approved_internal_evidence"):
        assumption(source_ref="unverified:someone-said-so")


def test_low_confidence_assumption_is_not_accepted_as_a_default() -> None:
    with pytest.raises(ValueError, match="80_to_100"):
        assumption(confidence_score=79)


def test_assumption_requires_a_versioned_sha256_source_context() -> None:
    with pytest.raises(ValueError, match="sha256"):
        assumption(artifact_digest="not-a-hash")
