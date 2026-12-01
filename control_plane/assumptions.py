"""Append-only assumption records for safe autonomous continuation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

SAFE_ASSUMPTION_SCOPES = frozenset(
    {
        "implementation_detail",
        "ui_layout",
        "test_fixture",
        "documentation_format",
        "nonproduction_tooling",
    }
)


@dataclass(frozen=True, slots=True)
class AssumptionRecord:
    assumption_id: str
    decision_id: str
    topic: str
    scope: str
    reason: str
    decision: str
    source_ref: str
    confidence_score: int
    policy_version_id: str
    artifact_digest: str
    created_by: str
    created_at: datetime

    def __post_init__(self) -> None:
        required = (
            self.assumption_id,
            self.decision_id,
            self.topic,
            self.reason,
            self.decision,
            self.source_ref,
            self.policy_version_id,
            self.artifact_digest,
            self.created_by,
        )
        if not all(required):
            raise ValueError("assumption_provenance_fields_required")
        if not self.source_ref.startswith("approved:") or len(self.source_ref) > 512:
            raise ValueError("assumption_source_must_be_approved_internal_evidence")
        if self.scope not in SAFE_ASSUMPTION_SCOPES:
            raise ValueError("assumption_scope_cannot_override_governance")
        if (
            isinstance(self.confidence_score, bool)
            or not isinstance(self.confidence_score, int)
            or not 80 <= self.confidence_score <= 100
        ):
            raise ValueError("assumption_confidence_must_be_80_to_100")
        if len(self.artifact_digest) != 64 or any(
            char not in "0123456789abcdef" for char in self.artifact_digest
        ):
            raise ValueError("assumption_artifact_digest_must_be_sha256")
        if self.created_at.tzinfo is None:
            raise ValueError("assumption_timestamp_must_be_timezone_aware")

    @classmethod
    def create(
        cls,
        *,
        decision_id: str,
        topic: str,
        scope: str,
        reason: str,
        decision: str,
        source_ref: str,
        confidence_score: int,
        policy_version_id: str,
        artifact_digest: str,
        created_by: str,
    ) -> AssumptionRecord:
        return cls(
            assumption_id=str(uuid4()),
            decision_id=decision_id,
            topic=topic,
            scope=scope,
            reason=reason,
            decision=decision,
            source_ref=source_ref,
            confidence_score=confidence_score,
            policy_version_id=policy_version_id,
            artifact_digest=artifact_digest,
            created_by=created_by,
            created_at=datetime.now(UTC),
        )


class AssumptionSink(Protocol):
    def append(self, record: AssumptionRecord) -> None: ...


class InMemoryAssumptionRegistry:
    """Test-only append-only registry; no update/delete API is provided."""

    def __init__(self) -> None:
        self._records: list[AssumptionRecord] = []
        self._ids: set[str] = set()

    def append(self, record: AssumptionRecord) -> None:
        if record.assumption_id in self._ids:
            raise ValueError("duplicate_assumption_id")
        self._records.append(record)
        self._ids.add(record.assumption_id)

    @property
    def records(self) -> tuple[AssumptionRecord, ...]:
        return tuple(self._records)
