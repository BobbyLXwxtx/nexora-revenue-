"""Unit tests for fail-closed PostgreSQL service identity checks."""

from __future__ import annotations

from integrations.shared.database_identity import (
    DatabaseIdentityError,
    verify_database_identity,
)


class FakeCursor:
    def __init__(self, row):
        self.row = row
        self.query = None
        self.parameters = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, query, parameters):
        self.query = query
        self.parameters = parameters

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, row):
        self.fake_cursor = FakeCursor(row)

    def cursor(self):
        return self.fake_cursor


def valid_row(
    *, login="nexora_crm_login", current=None, memberships=None, usable=None
):
    return (
        login,
        current or login,
        True,
        False,
        False,
        False,
        False,
        False,
        memberships if memberships is not None else ["nexora_crm_api"],
        usable if usable is not None else ["nexora_crm_api"],
    )


def test_database_identity_accepts_exact_unprivileged_service_role():
    connection = FakeConnection(valid_row())
    identity = verify_database_identity(
        connection, expected_service_role="nexora_crm_api"
    )
    assert identity.login_role == "nexora_crm_login"
    assert identity.service_role == "nexora_crm_api"
    assert "pg_has_role" in connection.fake_cursor.query


def test_database_identity_rejects_set_role_impersonation():
    connection = FakeConnection(valid_row(current="nexora_twilio_intake"))
    try:
        verify_database_identity(
            connection, expected_service_role="nexora_crm_api"
        )
    except DatabaseIdentityError as exc:
        assert "impersonated" in str(exc)
    else:
        raise AssertionError("SET ROLE impersonation must be rejected")


def test_database_identity_rejects_membership_in_multiple_service_roles():
    connection = FakeConnection(
        valid_row(memberships=["nexora_crm_api", "nexora_twilio_intake"])
    )
    try:
        verify_database_identity(
            connection, expected_service_role="nexora_crm_api"
        )
    except DatabaseIdentityError as exc:
        assert "membership_mismatch" in str(exc)
    else:
        raise AssertionError("multiple service roles must be rejected")


def test_database_identity_rejects_privileged_login_roles():
    row = list(valid_row())
    row[3] = True
    connection = FakeConnection(tuple(row))
    try:
        verify_database_identity(
            connection, expected_service_role="nexora_crm_api"
        )
    except DatabaseIdentityError as exc:
        assert "privileged_or_impersonated" in str(exc)
    else:
        raise AssertionError("superuser login must be rejected")


def test_database_identity_rejects_unknown_expected_role():
    connection = FakeConnection(valid_row())
    try:
        verify_database_identity(connection, expected_service_role="postgres")
    except ValueError as exc:
        assert "unknown_nexora_service_role" in str(exc)
    else:
        raise AssertionError("unknown service roles must be rejected")


def test_database_identity_rejects_non_inherited_service_role():
    connection = FakeConnection(valid_row(usable=[]))
    try:
        verify_database_identity(
            connection, expected_service_role="nexora_crm_api"
        )
    except DatabaseIdentityError as exc:
        assert "membership_mismatch" in str(exc)
    else:
        raise AssertionError("non-inherited service role must be rejected")
