from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
from urllib.parse import urlencode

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
    messages = [
        {
            "type": "http.request",
            "body": urlencode(params).encode(),
            "more_body": False,
        }
    ]
    sent: list[dict[str, object]] = []

    async def receive() -> dict[str, object]:
        return messages.pop(0)

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    asyncio.run(
        app(
            {
                "type": "http",
                "method": "POST",
                "path": "/webhooks/twilio/voice",
                "headers": [
                    (b"content-type", b"application/x-www-form-urlencoded"),
                    (b"x-twilio-signature", sign(token, url, params).encode()),
                ],
            },
            receive,
            send,
        )
    )
    assert sent[0]["status"] == 200
    assert b"application/xml" in dict(sent[0]["headers"])[b"content-type"]
    assert b"automated AI assistant" in sent[1]["body"]


def test_asgi_rejects_repeated_form_fields() -> None:
    token = "test-token"
    controller = InboundCallController(
        validator=TwilioSignatureValidator(token),
        lead_intake=Leads(),
        audit=Audit(),
        public_voice_url="https://voice.example.test/webhooks/twilio/voice",
        gather_action_url="https://voice.example.test/webhooks/twilio/gather",
    )
    app = TwilioInboundASGI(controller=controller)
    messages = [{"type": "http.request", "body": b"CallSid=CA1&CallSid=CA2"}]
    sent: list[dict[str, object]] = []

    async def receive() -> dict[str, object]:
        return messages.pop(0)

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    asyncio.run(
        app(
            {
                "type": "http",
                "method": "POST",
                "path": "/webhooks/twilio/voice",
                "headers": [(b"content-type", b"application/x-www-form-urlencoded")],
            },
            receive,
            send,
        )
    )
    assert sent[0]["status"] == 400
