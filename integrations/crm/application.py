"""Disabled-by-default CRM API composition root."""

from __future__ import annotations

import base64
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from integrations.crm.asgi import CRMASGI
from integrations.crm.identity import EntraJWTActorResolver
from integrations.crm.service import CRMLeadService


class CRMAPIDisabledASGI:
    """Reject CRM API requests until Entra and database configuration are approved."""

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": b'{"error":"crm_api_disabled"}',
            }
        )


def create_app(environ: Mapping[str, str] | None = None):
    settings = os.environ if environ is None else environ
    if settings.get("NEXORA_CRM_API_ENABLED", "false").lower() != "true":
        return CRMAPIDisabledASGI()

    required = (
        "NEXORA_CRM_API_DATABASE_URL",
        "NEXORA_ENTRA_TENANT_ID",
        "NEXORA_ENTRA_CRM_API_CLIENT_ID",
        "NEXORA_ENTRA_ALLOWED_CLIENT_IDS",
        "NEXORA_ENTRA_CRM_API_SCOPE",
        "NEXORA_CRM_ENCRYPTION_KEY",
        "NEXORA_CRM_FINGERPRINT_KEY",
    )
    missing = [name for name in required if not settings.get(name)]
    if missing:
        raise RuntimeError("missing_required_crm_api_configuration:" + ",".join(missing))

    try:
        encryption_key = base64.b64decode(
            settings["NEXORA_CRM_ENCRYPTION_KEY"], validate=True
        )
        fingerprint_key = base64.b64decode(
            settings["NEXORA_CRM_FINGERPRINT_KEY"], validate=True
        )
    except (ValueError, TypeError) as exc:
        raise RuntimeError("crm_api_keys_must_be_valid_base64") from exc
    if len(encryption_key) != 32 or len(fingerprint_key) < 32:
        raise RuntimeError("crm_api_key_lengths_invalid")

    dsn = settings["NEXORA_CRM_API_DATABASE_URL"]
    tenant_id = settings["NEXORA_ENTRA_TENANT_ID"]
    client_id = settings["NEXORA_ENTRA_CRM_API_CLIENT_ID"]
    allowed_client_ids = frozenset(
        value.strip()
        for value in settings["NEXORA_ENTRA_ALLOWED_CLIENT_IDS"].split(",")
        if value.strip()
    )
    if not allowed_client_ids:
        raise RuntimeError("entra_allowed_client_ids_must_not_be_empty")
    api_scope = settings["NEXORA_ENTRA_CRM_API_SCOPE"].strip()
    if (
        len(api_scope) > 256
        or not api_scope.startswith(f"api://{client_id}/")
        or api_scope.rsplit("/", 1)[-1] != "access_as_user"
    ):
        raise RuntimeError("entra_crm_api_delegated_scope_invalid")
    actor_resolver = EntraJWTActorResolver(
        tenant_id=tenant_id,
        client_id=client_id,
        allowed_client_ids=allowed_client_ids,
        required_scope="access_as_user",
    )

    @contextmanager
    def service_scope() -> Iterator[CRMLeadService]:
        import psycopg

        from control_plane.postgres_audit import PostgresAuditSink
        from integrations.crm.postgres import (
            AesGcmFieldProtector,
            HmacRequestFingerprinter,
            PostgresCrmLeadIntake,
        )

        with psycopg.connect(dsn) as connection:
            from integrations.shared.database_identity import verify_database_identity

            verify_database_identity(connection, expected_service_role="nexora_crm_api")
            repository = PostgresCrmLeadIntake(
                connection,
                protector=AesGcmFieldProtector(encryption_key),
                fingerprinter=HmacRequestFingerprinter(fingerprint_key),
            )
            yield CRMLeadService(repository, PostgresAuditSink(connection))

    return CRMASGI(actor_resolver=actor_resolver, service_factory=service_scope)


app = create_app()
