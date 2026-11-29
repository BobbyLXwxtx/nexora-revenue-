"""Environment-configured Twilio ASGI entry point; disabled by default."""

from __future__ import annotations

import base64
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from integrations.twilio.asgi import TwilioInboundASGI
from integrations.twilio.inbound import InboundCallController, TwilioSignatureValidator


class TwilioDisabledASGI:
    """Return unavailable until explicit activation and all required secrets are present."""

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", b"text/plain; charset=utf-8"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send(
            {"type": "http.response.body", "body": b"Twilio inbound integration disabled"}
        )


def create_app(environ: Mapping[str, str] | None = None):
    """Build a request-scoped app; no network listener or cloud resource is created."""
    settings = os.environ if environ is None else environ
    if settings.get("NEXORA_TWILIO_ENABLED", "false").lower() != "true":
        return TwilioDisabledASGI()

    required = (
        "NEXORA_TWILIO_DATABASE_URL",
        "NEXORA_TWILIO_AUTH_TOKEN",
        "NEXORA_TWILIO_VOICE_WEBHOOK_URL",
        "NEXORA_TWILIO_GATHER_WEBHOOK_URL",
        "NEXORA_CRM_ENCRYPTION_KEY",
        "NEXORA_CRM_FINGERPRINT_KEY",
    )
    missing = [name for name in required if not settings.get(name)]
    if missing:
        raise RuntimeError("missing_required_twilio_configuration:" + ",".join(missing))

    dsn = settings["NEXORA_TWILIO_DATABASE_URL"]
    token = settings["NEXORA_TWILIO_AUTH_TOKEN"]
    voice_url = settings["NEXORA_TWILIO_VOICE_WEBHOOK_URL"]
    gather_url = settings["NEXORA_TWILIO_GATHER_WEBHOOK_URL"]
    try:
        encryption_key = base64.b64decode(
            settings["NEXORA_CRM_ENCRYPTION_KEY"], validate=True
        )
        fingerprint_key = base64.b64decode(
            settings["NEXORA_CRM_FINGERPRINT_KEY"], validate=True
        )
    except (ValueError, TypeError) as exc:
        raise RuntimeError("crm_keys_must_be_valid_base64") from exc
    if len(encryption_key) != 32 or len(fingerprint_key) < 32:
        raise RuntimeError("crm_key_lengths_invalid")
    if not voice_url.startswith("https://") or not gather_url.startswith("https://"):
        raise RuntimeError("twilio_webhook_urls_must_be_https")

    @contextmanager
    def controller_scope() -> Iterator[InboundCallController]:
        import psycopg

        from integrations.crm.postgres import (
            AesGcmFieldProtector,
            HmacRequestFingerprinter,
            PostgresCrmLeadIntake,
            PostgresTwilioCallAudit,
        )

        with psycopg.connect(dsn) as connection:
            from integrations.shared.database_identity import verify_database_identity

            verify_database_identity(connection, expected_service_role="nexora_twilio_intake")
            controller = InboundCallController(
                validator=TwilioSignatureValidator(token),
                lead_intake=PostgresCrmLeadIntake(
                    connection,
                    protector=AesGcmFieldProtector(encryption_key),
                    fingerprinter=HmacRequestFingerprinter(fingerprint_key),
                ),
                audit=PostgresTwilioCallAudit(connection),
                public_voice_url=voice_url,
                gather_action_url=gather_url,
            )
            yield controller

    return TwilioInboundASGI(controller_factory=controller_scope)


app = create_app()
