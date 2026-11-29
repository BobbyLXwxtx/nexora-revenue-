from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
from urllib.parse import urlencode

import pytest

from integrations.twilio.asgi import TwilioInboundASGI
from integrations.twilio.inbound import InboundCallController, TwilioSignatureValidator


class Leads:
    def capture_inbound_enquiry(self, **kwargs: str) -> str:
        return "lead-1"


class Audit:
    def append_call_event(self, **kwargs: str) -> None:
        return None


def sign(token: str, url: str, params: dict[str, str]) -> str:
    material = url + "".join(key + params[key] for key in sorted(params))
    digest = hmac.new(token.encode(), material.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def run_asgi(app, scope, body: bytes = b"", headers=None):
    messages = [{"type": "http.request", "body": body, "more_body": False}]
    sent: list[dict[str, object]] = []

    async def receive() -> dict[str, object]:
        return messages.pop(0)

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    asyncio.run(app(scope | {"headers": headers or []}, receive, send))
    return sent


def test_asgi_voice_route_checks_signature_and_returns_twiml() -> None:
    token = "test-token"
    url = "https://voice.example.test/webhooks/twilio/voice"
    params = {"CallSid": "CA900", "From": "+14035550100", "To": "+14035550200"}
    controller = InboundCallController(
        validator=TwilioSignatureValidator(token),
        lead_intake=Leads(),
        audit=Audit(),
        public_voice_url=url,
        gather_action_url="https://voice.example.test/webhooks/twilio/gather",
    )
    app = TwilioInboundASGI(controller=controller)
    sent = run_asgi(
        app,
        {
            "type": "http",
            "method": "POST",
            "path": "/webhooks/twilio/voice",
        },
        urlencode(params).encode(),
        [
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"x-twilio-signature", sign(token, url, params).encode()),
        ],
    )
    assert sent[0]["status"] == 200
    assert b"application/xml" in dict(sent[0]["headers"])[b"content-type"]
    assert b"automated AI assistant" in sent[1]["body"]


def test_asgi_rejects_repeated_form_fields() -> None:
    controller = InboundCallController(
        validator=TwilioSignatureValidator("test-token"),
        lead_intake=Leads(),
        audit=Audit(),
        public_voice_url="https://voice.example.test/webhooks/twilio/voice",
        gather_action_url="https://voice.example.test/webhooks/twilio/gather",
    )
    app = TwilioInboundASGI(controller=controller)
    sent = run_asgi(
        app,
        {
            "type": "http",
            "method": "POST",
            "path": "/webhooks/twilio/voice",
        },
        b"CallSid=CA1&CallSid=CA2",
        [
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"x-twilio-signature", b"synthetic-invalid-signature"),
        ],
    )
    assert sent[0]["status"] == 400


def test_asgi_rejects_query_strings_and_duplicate_security_headers() -> None:
    controller = InboundCallController(
        validator=TwilioSignatureValidator("test-token"),
        lead_intake=Leads(),
        audit=Audit(),
        public_voice_url="https://voice.example.test/webhooks/twilio/voice",
        gather_action_url="https://voice.example.test/webhooks/twilio/gather",
    )
    app = TwilioInboundASGI(controller=controller)
    base_scope = {
        "type": "http",
        "method": "POST",
        "path": "/webhooks/twilio/voice",
    }
    headers = [
        (b"content-type", b"application/x-www-form-urlencoded"),
        (b"x-twilio-signature", b"one"),
        (b"x-twilio-signature", b"two"),
    ]
    duplicate = run_asgi(app, base_scope, b"", headers)
    query = run_asgi(app, base_scope | {"query_string": b"foo=bar"}, b"", headers[:2])
    assert duplicate[0]["status"] == 400
    assert query[0]["status"] == 400


def test_twilio_application_is_disabled_by_default() -> None:
    from integrations.twilio.application import TwilioDisabledASGI, create_app

    assert isinstance(create_app({}), TwilioDisabledASGI)


def test_twilio_application_fails_startup_when_enabled_without_secrets() -> None:
    from integrations.twilio.application import create_app

    with pytest.raises(RuntimeError, match="missing_required_twilio_configuration"):
        create_app({"NEXORA_TWILIO_ENABLED": "true"})

def test_twilio_rejects_shared_legacy_database_url() -> None:
    from integrations.twilio.application import create_app

    with pytest.raises(
        RuntimeError, match="NEXORA_TWILIO_DATABASE_URL"
    ):
        create_app(
            {
                "NEXORA_TWILIO_ENABLED": "true",
                "NEXORA_DATABASE_URL": "postgresql://shared@example.test/nexora",
            }
        )
