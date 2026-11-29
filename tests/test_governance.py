import pytest

from control_plane.governance import (
    ImmutablePolicyError,
    PolicyVersion,
    require_new_version,
)


def test_policy_version_checksum_is_stable_and_verifiable() -> None:
    version = PolicyVersion.create("CORP-001", "1.0.0", {"rule": "deny_by_default"})
    assert version.verify_integrity()
    assert version.checksum_sha256 == PolicyVersion.create(
        "CORP-001", "1.0.0", {"rule": "deny_by_default"}
    ).checksum_sha256


def test_policy_content_change_requires_a_new_version() -> None:
    current = PolicyVersion.create("CORP-001", "1.0.0", {"rule": "deny_by_default"})
    same_version_changed = PolicyVersion.create(
        "CORP-001", "1.0.0", {"rule": "allow_by_default"}
    )
    with pytest.raises(ImmutablePolicyError, match="policy_version_is_immutable"):
        require_new_version(current, same_version_changed)


def test_amendment_must_keep_artifact_identity_and_change_version() -> None:
    current = PolicyVersion.create("CORP-001", "1.0.0", {"rule": "deny"})
    wrong_artifact = PolicyVersion.create("CORP-002", "2.0.0", {"rule": "allow"})
    with pytest.raises(ImmutablePolicyError, match="amendment_artifact_mismatch"):
        require_new_version(current, wrong_artifact)
    new_version = PolicyVersion.create("CORP-001", "1.1.0", {"rule": "deny"})
    require_new_version(current, new_version)


def test_policy_checksum_detects_mutated_content() -> None:
    version = PolicyVersion.create("CORP-001", "1.0.0", {"rule": "deny"})
    version.content["rule"] = "allow"
    assert not version.verify_integrity()
    with pytest.raises(ImmutablePolicyError, match="policy_version_integrity_failed"):
        require_new_version(
            PolicyVersion.create("CORP-001", "0.9.0", {"rule": "old"}), version
        )
