"""Immutable policy content primitives for the NEXORA governance boundary."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any


class ImmutablePolicyError(ValueError):
    """Raised when an approved policy is changed instead of amended."""


@dataclass(frozen=True, slots=True)
class PolicyVersion:
    """An immutable canonical JSON snapshot with a verifiable content digest."""

    artifact_key: str
    version: str
    content_json: str
    checksum_sha256: str

    @classmethod
    def create(
        cls, artifact_key: str, version: str, content: dict[str, Any]
    ) -> PolicyVersion:
        if not artifact_key.strip() or not version.strip():
            raise ValueError("policy_identity_required")
        canonical = json.dumps(
            content, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
        checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return cls(artifact_key, version, canonical, checksum)

    @property
    def content(self) -> dict[str, Any]:
        """Return a detached copy; callers cannot mutate the stored snapshot."""
        return json.loads(self.content_json)

    def verify_integrity(self) -> bool:
        actual = hashlib.sha256(self.content_json.encode("utf-8")).hexdigest()
        return actual == self.checksum_sha256


def require_new_version(
    current: PolicyVersion, proposed: PolicyVersion
) -> None:
    """Reject in-place replacement; amendments must use a new version."""
    if current.artifact_key != proposed.artifact_key:
        raise ImmutablePolicyError("amendment_artifact_mismatch")
    if current.version == proposed.version:
        raise ImmutablePolicyError("policy_version_is_immutable")
    if not proposed.verify_integrity():
        raise ImmutablePolicyError("policy_version_integrity_failed")
