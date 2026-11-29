"""Exercise service identity verification using a real PostgreSQL login in CI."""

from __future__ import annotations

import os

import pytest

from integrations.shared.database_identity import (
    DatabaseIdentityError,
    verify_database_identity,
)

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(DSN is None, reason="DATABASE_URL is required")


def _service_connection():
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    params = conninfo_to_dict(DSN)
    params["user"] = "nexora_crm_ci"
    params["password"] = "ci-only-identity-test-password"
    return psycopg.connect(make_conninfo(**params))


def test_real_database_login_inherits_only_its_crm_role():
    with _service_connection() as connection:
        identity = verify_database_identity(
            connection, expected_service_role="nexora_crm_api"
        )
        assert identity.login_role == "nexora_crm_ci"
        assert identity.service_role == "nexora_crm_api"


def test_real_database_login_cannot_claim_another_service_role():
    with _service_connection() as connection:
        with pytest.raises(
            DatabaseIdentityError, match="database_service_role_membership_mismatch"
        ):
            verify_database_identity(
                connection, expected_service_role="nexora_twilio_intake"
            )
