"""Environment-configured Twilio ASGI entry point; disabled by default."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager

from integrations.twilio.asgi import TwilioInboundASGI
from integrations.twilio.inbound import InboundCallController, TwilioSignatureValidator


class TwilioDisabledASGI:
    """Return unavailable until explicit activation and all required secrets are present."""

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        result = InboundCallController._rejected()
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
        await send({"type": "http.response.body", "body": b"Twilio inbound integration disabled"})


def create_app(environ: Mapping[str, str] | None = None):
    """Build a request-scoped app; no network listener or cloud resource is created."""
    settings = os.environ if environ is None else environ
    if settings.get("NEXORA_TWILIO_ENABLED", "false").lower() != "true":
        return TwilioDisabledASGI()

    required = (
        "NEXORA_DATABASE_URL",
        "NEXORA_TWILIO_AUTH_TOKEN",
        "NEXORA_TWILIO_VOICE_WEBHOOK_URL",
        "NEXORA_TWILIO_GATHER_WEBHOOK_URL",
        "NEXORA_CRM_ENCRYPTION_KEY",
        "NEXORA_CRM_FINGERPRINT_KEY",
    )
    missing = [name for name in required if not settings.get(name)]
    if missing:
        raise RuntimeError("missing_required_twilio_configuration:" + ",".join(missing))

    dsn = settings["NEXORA_DATABASE_URL"]
    token = settings["NEXORA_TWILIO_AUTH_TOKEN"]
    voice_url = settings["NEXORA_TWILIO_VOICE_WEBHOOK_URL"]
    gather_url = settings["NEXORA_TWILIO_GATHER_WEBHOOK_URL"]
    encryption_key = settings["NEXORA_CRM_ENCRYPTION_KEY"]
    fingerprint_key = settings["NEXORA_CRM_FINGERPRINT_KEY"]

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
            controller = InboundCallController(
                validator=TwilioSignatureValidator(token),
                lead_intake=PostgresCrmLeadIntake(
                    connection,
                    protector=AesGcmFieldProtector.from_base64(encryption_key),
                    fingerprinter=HmacRequestFingerprinter(
                        __import__("base64").b64decode(fingerprint_key, validate=True)
                    ),
                ),
                audit=PostgresTwilioCallAudit(connection),
                public_voice_url=voice_url,
                gather_action_url=gather_url,
            )
            yield controller

    return TwilioInboundASGI(controller_factory=controller_scope)


app = create_app()
