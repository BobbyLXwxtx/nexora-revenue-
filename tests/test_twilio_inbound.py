from __future__ import annotations

import base64
import hashlib
import hmac

from integrations.twilio.inbound import InboundCallController, TwilioSignatureValidator


class FakeLeadIntake:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []
        self.fail = False

    def capture_inbound_enquiry(self, **kwargs: str) -> str:
        if self.fail:
            raise RuntimeError("CRM unavailable")
        self.calls.append(kwargs)
        return "lead-test-001"


class FakeAudit:
    def __init__(self) -> None:
        self.events: list[dict[str, str]] = []

    def append_call_event(self, **kwargs: str) -> None:
        self.events.append(kwargs)


def signature(token: str, url: str, params: dict[str, str]) -> str:
    material = url + "".join(key + params[key] for key in sorted(params))
    digest = hmac.new(token.encode(), material.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def controller() -> tuple[InboundCallController, FakeLeadIntake, FakeAudit, str]:
    token = "test-token-only"
    voice_url = "https://voice.example.test/twilio/voice"
    gather_url = "https://voice.example.test/twilio/gather"
    leads, audit = FakeLeadIntake(), FakeAudit()
    instance = InboundCallController(
        validator=TwilioSignatureValidator(token),
        lead_intake=leads,
        audit=audit,
        public_voice_url=voice_url,
        gather_action_url=gather_url,
    )
    return instance, leads, audit, token


def test_voice_webhook_requires_valid_twilio_signature_and_discloses_ai() -> None:
    app, _, audit, token = controller()
    params = {"CallSid": "CA123", "From": "+14035550100", "To": "+14035550200"}
    bad = app.handle_voice(params=params, signature="invalid")
    assert bad.status_code == 403
    assert audit.events == []
    good = app.handle_voice(
        params=params,
        signature=signature(token, "https://voice.example.test/twilio/voice", params),
    )
    assert good.status_code == 200
    assert "automated AI assistant" in good.body
    assert "<Record" not in good.body
    assert "<Dial" not in good.body
    assert "<Gather" in good.body


def test_gather_captures_enquiry_through_governed_crm_port() -> None:
    app, leads, audit, token = controller()
    params = {
        "CallSid": "CA123",
        "From": "+14035550100",
        "To": "+14035550200",
        "SpeechResult": "My furnace stopped working",
    }
    result = app.handle_gather(
        params=params,
        signature=signature(token, "https://voice.example.test/twilio/gather", params),
    )
    assert result.status_code == 200
    assert len(leads.calls) == 1
    assert leads.calls[0]["provider_event_id"] == "CA123"
    assert leads.calls[0]["enquiry_text"] == "My furnace stopped working"
    assert audit.events[-1]["outcome"] == "captured"


def test_gather_fails_closed_when_crm_unavailable() -> None:
    app, leads, audit, token = controller()
    leads.fail = True
    params = {
        "CallSid": "CA124",
        "From": "+14035550100",
        "To": "+14035550200",
        "SpeechResult": "Need plumbing service",
    }
    result = app.handle_gather(
        params=params,
        signature=signature(token, "https://voice.example.test/twilio/gather", params),
    )
    assert result.status_code == 503
    assert not leads.calls
    assert audit.events[-1]["outcome"] == "retry_or_staff_review_required"


def test_invalid_phone_is_not_sent_to_crm() -> None:
    app, leads, audit, token = controller()
    params = {
        "CallSid": "CA125",
        "From": "4035550100",
        "To": "+14035550200",
        "SpeechResult": "Need a quote",
    }
    result = app.handle_gather(
        params=params,
        signature=signature(token, "https://voice.example.test/twilio/gather", params),
    )
    assert result.status_code == 200
    assert not leads.calls
    assert audit.events[-1]["outcome"] == "missing_or_invalid_fields"


def test_signature_validator_rejects_http_urls_and_tampering() -> None:
    validator = TwilioSignatureValidator("secret")
    assert not validator.validate(url="http://example.test", params={}, signature="x")
    assert not validator.validate(
        url="https://example.test", params={"CallSid": "CA1"}, signature="wrong"
    )
