"""Passwordless Azure PostgreSQL connection via workload managed identity."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from typing import Any

POSTGRES_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"
DEFAULT_CA_BUNDLE = "/etc/ssl/certs/ca-certificates.crt"


def connect_decision_database(
    environ: Mapping[str, str] | None = None,
    *,
    connect_factory: Callable[..., Any] | None = None,
    credential_factory: Callable[..., Any] | None = None,
) -> Any:
    """Connect with a dedicated managed identity or explicitly configured dev DSN.

    Azure production mode requires PostgreSQL Entra authentication and certificate-
    verified TLS. No password/connection-string secret is required by the job.
    """
    settings = os.environ if environ is None else environ
    mode = settings.get("NEXORA_DECISION_AUTH_MODE", "").strip().lower()

    if mode == "password":
        dsn = settings.get("NEXORA_DECISION_DATABASE_URL", "").strip()
        if not dsn:
            raise RuntimeError("decision_database_url_not_configured")
        if connect_factory is None:
            import psycopg

            connect_factory = psycopg.connect
        return connect_factory(dsn, connect_timeout=10)

    if mode != "entra":
        raise RuntimeError("decision_database_auth_mode_must_be_explicit")

    required = (
        "NEXORA_DECISION_DATABASE_HOST",
        "NEXORA_DECISION_DATABASE_NAME",
        "NEXORA_DECISION_DATABASE_USER",
    )
    missing = [key for key in required if not settings.get(key, "").strip()]
    if missing:
        raise RuntimeError("missing_decision_database_identity_configuration")

    port_text = settings.get("NEXORA_DECISION_DATABASE_PORT", "5432")
    try:
        port = int(port_text)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("decision_database_port_invalid") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("decision_database_port_invalid")

    sslrootcert = settings.get("NEXORA_DECISION_DATABASE_SSLROOTCERT", DEFAULT_CA_BUNDLE)
    if not sslrootcert.startswith("/"):
        raise RuntimeError("decision_database_ca_path_must_be_absolute")

    if credential_factory is None:
        from azure.identity import ManagedIdentityCredential

        credential_factory = ManagedIdentityCredential
    if connect_factory is None:
        import psycopg

        connect_factory = psycopg.connect

    client_id = settings.get("NEXORA_AZURE_MANAGED_IDENTITY_CLIENT_ID", "").strip()
    credential = credential_factory(client_id=client_id) if client_id else credential_factory()
    try:
        token = credential.get_token(POSTGRES_SCOPE)
        if not isinstance(token.token, str) or not token.token:
            raise RuntimeError("decision_database_managed_identity_token_missing")
        return connect_factory(
            host=settings["NEXORA_DECISION_DATABASE_HOST"].strip(),
            port=port,
            dbname=settings["NEXORA_DECISION_DATABASE_NAME"].strip(),
            user=settings["NEXORA_DECISION_DATABASE_USER"].strip(),
            password=token.token,
            sslmode="verify-full",
            sslrootcert=sslrootcert,
            connect_timeout=10,
            application_name="nexora-engineering-cycle",
        )
    finally:
        close = getattr(credential, "close", None)
        if callable(close):
            close()


def connect_event_ingress_database(
    environ: Mapping[str, str] | None = None,
    *,
    connect_factory: Callable[..., Any] | None = None,
    credential_factory: Callable[..., Any] | None = None,
) -> Any:
    """Connect to the isolated webhook receipt schema using password or managed identity."""
    settings = os.environ if environ is None else environ
    mode = settings.get("NEXORA_ENGINEERING_INGRESS_AUTH_MODE", "").strip().lower()
    if mode == "password":
        dsn = settings.get("NEXORA_ENGINEERING_INGRESS_DATABASE_URL", "").strip()
        if not dsn:
            raise RuntimeError("engineering_ingress_database_url_not_configured")
        if connect_factory is None:
            import psycopg

            connect_factory = psycopg.connect
        return connect_factory(dsn, connect_timeout=10)
    if mode != "entra":
        raise RuntimeError("engineering_ingress_auth_mode_must_be_explicit")

    mapped = {
        "NEXORA_DECISION_AUTH_MODE": "entra",
        "NEXORA_DECISION_DATABASE_HOST": settings.get(
            "NEXORA_ENGINEERING_INGRESS_DATABASE_HOST", ""
        ),
        "NEXORA_DECISION_DATABASE_PORT": settings.get(
            "NEXORA_ENGINEERING_INGRESS_DATABASE_PORT", "5432"
        ),
        "NEXORA_DECISION_DATABASE_NAME": settings.get(
            "NEXORA_ENGINEERING_INGRESS_DATABASE_NAME", ""
        ),
        "NEXORA_DECISION_DATABASE_USER": settings.get(
            "NEXORA_ENGINEERING_INGRESS_DATABASE_USER", ""
        ),
        "NEXORA_DECISION_DATABASE_SSLROOTCERT": settings.get(
            "NEXORA_ENGINEERING_INGRESS_DATABASE_SSLROOTCERT",
            DEFAULT_CA_BUNDLE,
        ),
        "NEXORA_AZURE_MANAGED_IDENTITY_CLIENT_ID": settings.get(
            "NEXORA_AZURE_MANAGED_IDENTITY_CLIENT_ID", ""
        ),
    }
    return connect_decision_database(
        mapped,
        connect_factory=connect_factory,
        credential_factory=credential_factory,
    )
