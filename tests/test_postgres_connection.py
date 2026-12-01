"""Tests for passwordless and development PostgreSQL connection selection."""

from __future__ import annotations

import pytest

from integrations.shared.postgres_connection import POSTGRES_SCOPE, connect_decision_database


class Token:
    token = "synthetic-access-token"


class Credential:
    def __init__(self, *, client_id=None):
        self.client_id = client_id
        self.closed = False
        self.scopes = None

    def get_token(self, scope):
        self.scopes = scope
        return Token()

    def close(self):
        self.closed = True


def test_azure_connection_uses_managed_identity_and_verified_tls() -> None:
    credential = Credential(client_id="user-assigned-client")
    calls = []

    def connect(**kwargs):
        calls.append(kwargs)
        return object()

    result = connect_decision_database(
        {
            "NEXORA_DECISION_AUTH_MODE": "entra",
            "NEXORA_DECISION_DATABASE_HOST": "nexora-postgres.postgres.database.azure.com",
            "NEXORA_DECISION_DATABASE_NAME": "nexora",
            "NEXORA_DECISION_DATABASE_USER": "nexora_cycle_job",
            "NEXORA_DECISION_DATABASE_PORT": "5432",
            "NEXORA_AZURE_MANAGED_IDENTITY_CLIENT_ID": "user-assigned-client",
        },
        connect_factory=connect,
        credential_factory=lambda **kwargs: credential,
    )
    assert result is not None
    assert credential.scopes == POSTGRES_SCOPE
    assert credential.closed is True
    assert calls == [
        {
            "host": "nexora-postgres.postgres.database.azure.com",
            "port": 5432,
            "dbname": "nexora",
            "user": "nexora_cycle_job",
            "password": "synthetic-access-token",
            "sslmode": "verify-full",
            "sslrootcert": "/etc/ssl/certs/ca-certificates.crt",
            "connect_timeout": 10,
            "application_name": "nexora-engineering-cycle",
        }
    ]


def test_azure_connection_rejects_missing_identity_and_bad_ca_path() -> None:
    with pytest.raises(RuntimeError, match="missing_decision_database"):
        connect_decision_database(
            {"NEXORA_DECISION_AUTH_MODE": "entra"},
            connect_factory=lambda **kwargs: None,
            credential_factory=lambda: Credential(),
        )
    with pytest.raises(RuntimeError, match="ca_path"):
        connect_decision_database(
            {
                "NEXORA_DECISION_AUTH_MODE": "entra",
                "NEXORA_DECISION_DATABASE_HOST": "postgres.example.test",
                "NEXORA_DECISION_DATABASE_NAME": "nexora",
                "NEXORA_DECISION_DATABASE_USER": "nexora_cycle_job",
                "NEXORA_DECISION_DATABASE_SSLROOTCERT": "relative.pem",
            },
            connect_factory=lambda **kwargs: None,
            credential_factory=lambda: Credential(),
        )


def test_development_password_connection_is_explicit_and_parameterized() -> None:
    calls = []
    result = connect_decision_database(
        {
            "NEXORA_DECISION_AUTH_MODE": "password",
            "NEXORA_DECISION_DATABASE_URL": "postgresql://synthetic@localhost/nexora",
        },
        connect_factory=lambda *args, **kwargs: calls.append((args, kwargs)) or object(),
    )
    assert result is not None
    assert calls == [
        (
            ("postgresql://synthetic@localhost/nexora",),
            {"connect_timeout": 10},
        )
    ]


def test_unknown_or_missing_database_auth_mode_fails_closed() -> None:
    with pytest.raises(RuntimeError, match="auth_mode"):
        connect_decision_database({})
    with pytest.raises(RuntimeError, match="auth_mode"):
        connect_decision_database({"NEXORA_DECISION_AUTH_MODE": "trust"})
