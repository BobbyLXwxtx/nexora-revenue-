"""Fail-closed, inbound-only Twilio Voice webhook core.

This module is framework agnostic. The HTTP adapter must pass the exact externally
configured webhook URL and the raw form fields after parsing application/x-www-form-urlencoded.
It deliberately has no Twilio REST client and cannot initiate outbound calls.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
from dataclasses import dataclass
from html import escape
from typing import Protocol


class LeadIntakePort(Protocol):
    """Governed CRM boundary. Implementations must be idempotent by provider event ID."""

    def capture_inbound_enquiry(
        self,
        *,
        provider_event_id: str,
        caller_e164: str,
        dialed_number: str,
        enquiry_text: str,
    ) -> str: ...


class CallAuditPort(Protocol):
    """Append-only audit boundary; implementations must not log secrets or full phone data."""

    def append_call_event(
        self, *, provider_event_id: str, event_type: str, outcome: str
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class InboundCallResult:
    status_code: int
    content_type: str
    body: str


class TwilioSignatureValidator:
    """Validate X-Twilio-Signature using Twilio's documented HMAC-SHA1 scheme."""

    def __init__(self, auth_token: str) -> None:
        if not auth_token or not auth_token.strip():
            raise ValueError("A Twilio auth token is required")
        self._auth_token = auth_token

    def validate(self, *, url: str, params: dict[str, str], signature: str) -> bool:
        if not url.startswith("https://") or not signature:
            return False
        # Twilio's validator sorts parameter names and appends each value to the URL.
        material = url + "".join(
            key + params[key] for key in sorted(params)
        )
        digest = hmac.new(
            self._auth_token.encode("utf-8"),
            material.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        expected = base64.b64encode(digest).decode("ascii")
        return hmac.compare_digest(expected, signature)


class InboundCallController:
    """Generate TwiML for inbound enquiry capture; never records or dials calls."""

    def __init__(
        self,
        *,
        validator: TwilioSignatureValidator,
        lead_intake: LeadIntakePort,
        audit: CallAuditPort,
        public_voice_url: str,
        gather_action_url: str,
        language: str = "en-CA",
    ) -> None:
        for value in (public_voice_url, gather_action_url):
            if not value.startswith("https://"):
                raise ValueError("Twilio webhook URLs must be HTTPS")
        self._validator = validator
        self._lead_intake = lead_intake
        self._audit = audit
        self._public_voice_url = public_voice_url
        self._gather_action_url = gather_action_url
        self._language = language

    def handle_voice(
        self, *, params: dict[str, str], signature: str
    ) -> InboundCallResult:
        if not self._verified(self._public_voice_url, params, signature):
            return self._rejected()
        call_sid = params.get("CallSid", "")
        if not call_sid or not params.get("From") or not params.get("To"):
            return self._rejected()
        self._audit.append_call_event(
            provider_event_id=call_sid, event_type="inbound_call.received", outcome="accepted"
        )
        action = escape(self._gather_action_url, quote=True)
        lang = escape(self._language, quote=True)
        body = (
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<Response><Say>Thank you for calling. I am NEXORA's automated AI assistant. "
            "I can take your enquiry and arrange for our team to follow up. Please do not "
            "share payment card or banking information.</Say>"
            f"<Gather input=\"speech\" action=\"{action}\" method=\"POST\" "
            f"language=\"{lang}\" speechTimeout=\"auto\" timeout=\"5\">"
            "<Say>Please briefly tell me how we can help.</Say></Gather>"
            "<Say>I did not receive an enquiry. Please call again during business hours.</Say>"
            "<Hangup/></Response>"
        )
        return InboundCallResult(200, "application/xml; charset=utf-8", body)

    def handle_gather(
        self, *, params: dict[str, str], signature: str
    ) -> InboundCallResult:
        if not self._verified(self._gather_action_url, params, signature):
            return self._rejected()
        call_sid = params.get("CallSid", "")
        caller = params.get("From", "")
        dialed = params.get("To", "")
        speech = params.get("SpeechResult", "").strip()
        if not call_sid or not self._valid_phone(caller) or not dialed or not speech:
            self._audit.append_call_event(
                provider_event_id=call_sid or "unknown",
                event_type="inbound_call.capture_rejected",
                outcome="missing_or_invalid_fields",
            )
            return InboundCallResult(
                200,
                "application/xml; charset=utf-8",
                self._twiml("We could not capture that enquiry. Please call again."),
            )
        try:
            lead_id = self._lead_intake.capture_inbound_enquiry(
                provider_event_id=call_sid,
                caller_e164=caller,
                dialed_number=dialed,
                enquiry_text=speech,
            )
        except Exception:
            self._audit.append_call_event(
                provider_event_id=call_sid,
                event_type="inbound_call.crm_handoff_failed",
                outcome="retry_or_staff_review_required",
            )
            return InboundCallResult(
                503,
                "application/xml; charset=utf-8",
                self._twiml("We are unable to save your enquiry right now. Please try again."),
            )
        self._audit.append_call_event(
            provider_event_id=call_sid,
            event_type="inbound_call.crm_handoff_completed",
            outcome="captured",
        )
        # Lead ID is intentionally not spoken or returned to the caller.
        _ = lead_id
        return InboundCallResult(
            200,
            "application/xml; charset=utf-8",
            self._twiml("Thank you. Your enquiry has been passed to our team for follow-up. Goodbye."),
        )

    def _verified(self, url: str, params: dict[str, str], signature: str) -> bool:
        return self._validator.validate(url=url, params=params, signature=signature)

    @staticmethod
    def _valid_phone(value: str) -> bool:
        return bool(re.fullmatch(r"\+[1-9]\d{7,14}", value))

    @staticmethod
    def _twiml(message: str) -> str:
        return (
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            f"<Response><Say>{escape(message)}</Say><Hangup/></Response>"
        )

    @staticmethod
    def _rejected() -> InboundCallResult:
        # Do not disclose whether a call ID, number, or signature was incorrect.
        return InboundCallResult(403, "text/plain; charset=utf-8", "Forbidden")
