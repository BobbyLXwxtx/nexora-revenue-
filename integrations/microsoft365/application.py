"""Disabled-by-default Microsoft Graph draft API composition root."""

from __future__ import annotations

import base64
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from integrations.crm.identity import EntraJWTActorResolver
from integrations.microsoft365.asgi import OutlookDraftASGI
from integrations.microsoft365.drafts import OutlookDraftService
from integrations.microsoft365.entra import EntraClientCredentialTokenProvider
from integrations.microsoft365.graph_mail import MicrosoftGraphDraftClient


class OutlookDraftDisabledASGI:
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
                "body": b'{"error":"outlook_draft_api_disabled"}',
            }
        )


def create_app(environ: Mapping[str, str] | None = None):
    settings = os.environ if environ is None else environ
    if settings.get("NEXORA_GRAPH_MAIL_ENABLED", "false").lower() != "true":
        return OutlookDraftDisabledASGI()

    required = (
        "NEXORA_OUTLOOK_DATABASE_URL",
        "NEXORA_ENTRA_TENANT_ID",
        "NEXORA_ENTRA_CLIENT_ID",
        "NEXORA_ENTRA_CLIENT_SECRET",
        "NEXORA_ENTRA_CRM_API_CLIENT_ID",
        "NEXORA_ENTRA_ALLOWED_CLIENT_IDS",
        "NEXORA_OUTLOOK_MAILBOX_USER_ID",
        "NEXORA_CRM_ENCRYPTION_KEY",
        "NEXORA_CRM_FINGERPRINT_KEY",
    )
    missing = [name for name in required if not settings.get(name)]
    if missing:
        raise RuntimeError("missing_required_outlook_configuration:" + ",".join(missing))

    try:
        encryption_key = base64.b64decode(
            settings["NEXORA_CRM_ENCRYPTION_KEY"], validate=True
        )
        fingerprint_key = base64.b64decode(
            settings["NEXORA_CRM_FINGERPRINT_KEY"], validate=True
        )
    except (ValueError, TypeError) as exc:
        raise RuntimeError("outlook_crm_keys_must_be_valid_base64") from exc
    if len(encryption_key) != 32 or len(fingerprint_key) < 32:
        raise RuntimeError("outlook_crm_key_lengths_invalid")

    tenant_id = settings["NEXORA_ENTRA_TENANT_ID"]
    crm_audience = settings["NEXORA_ENTRA_CRM_API_CLIENT_ID"]
    graph_tokens = EntraClientCredentialTokenProvider(
        tenant_id=tenant_id,
        client_id=settings["NEXORA_ENTRA_CLIENT_ID"],
        client_secret=settings["NEXORA_ENTRA_CLIENT_SECRET"],
    )
    graph = MicrosoftGraphDraftClient(token_provider=graph_tokens)
    allowed_client_ids = frozenset(
        value.strip()
        for value in settings["NEXORA_ENTRA_ALLOWED_CLIENT_IDS"].split(",")
        if value.strip()
    )
    if not allowed_client_ids:
        raise RuntimeError("entra_allowed_client_ids_must_not_be_empty")
    actor_resolver = EntraJWTActorResolver(
        tenant_id=tenant_id,
        client_id=crm_audience,
        allowed_client_ids=allowed_client_ids,
    )
    dsn = settings["NEXORA_OUTLOOK_DATABASE_URL"]
    mailbox = settings["NEXORA_OUTLOOK_MAILBOX_USER_ID"]

    @contextmanager
    def service_scope() -> Iterator[OutlookDraftService]:
        import psycopg

        from integrations.crm.postgres import AesGcmFieldProtector, HmacRequestFingerprinter
        from integrations.microsoft365.postgres import PostgresEmailGovernanceRepository

        with psycopg.connect(dsn) as connection:
            from integrations.shared.database_identity import verify_database_identity

            verify_database_identity(connection, expected_service_role="nexora_email_draft_runtime")
            protector = AesGcmFieldProtector(encryption_key)
            fingerprinter = HmacRequestFingerprinter(fingerprint_key)
            repository = PostgresEmailGovernanceRepository(
                connection, protector=protector, fingerprinter=fingerprinter
            )
            yield OutlookDraftService(
                mailbox_user_id=mailbox,
                graph=graph,
                templates=repository,
                consent=repository,
                outbox=repository,
                fingerprinter=fingerprinter,
            )

    return OutlookDraftASGI(
        actor_resolver=actor_resolver,
        service_factory=service_scope,
    )


app = create_app()
