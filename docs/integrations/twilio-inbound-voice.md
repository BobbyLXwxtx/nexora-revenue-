# Twilio inbound voice integration

## Decision and boundary

Twilio is the selected provider for NEXORA inbound voice. This integration is inbound-only. It contains no Twilio REST client, outbound dial capability, SMS capability, payment API, call recording, or audio storage. Speech recognition is used only to capture the caller's live enquiry through Twilio `<Gather>`; it is not an audio recording.

The webhook core is in `integrations/twilio/inbound.py`; the mountable HTTP boundary is `integrations/twilio/asgi.py` (`TwilioInboundASGI`). The ASGI app exposes POST-only voice and gather paths, enforces a 64 KiB default body limit, requires URL-encoded form content, rejects repeated fields, and validates `X-Twilio-Signature` through the controller before accepting the event. Mount it into the future NEXORA ASGI server with the exact canonical HTTPS URLs supplied to the controller.

The hosting layer must still apply TLS, rate limiting, request timeouts, trusted-proxy configuration, health checks, and safe operational logging. The validator uses the exact configured external URL; do not construct that URL from arbitrary `Forwarded` or `X-Forwarded-*` headers. If Twilio URL query parameters are used, include the exact query string in the configured canonical URL. Do not silently rewrite the URL between Twilio and the application.

## Call flow

`Twilio inbound call → HTTPS ASGI endpoint → signature verification → AI disclosure → speech Gather → signature verification → validated enquiry → governed CRM LeadIntakePort → append-only audit event → caller confirmation`.

The AI assistant identifies itself at the beginning. It only captures an enquiry and passes it to staff. It must not quote prices, promise availability, book appointments, make service guarantees, collect card/banking data, or make contractual commitments. No call recording is enabled. If CRM handoff fails, the webhook returns a retry message and a failure audit event; it must not claim the enquiry was saved.

`LeadIntakePort.capture_inbound_enquiry` is the integration contract for the internal CRM service. The concrete CRM repository and production data-protection controls remain a separate implementation gate. It must be idempotent on `(provider, provider_event_id)` (Twilio CallSid), validate and normalize phone numbers, classify and minimize personal information, attach source/provenance metadata, and create a staff-review task. It must not directly trigger outbound email, SMS, or calls. A CRM record is not a permission to contact someone.

`CallAuditPort` must append an event to the NEXORA audit chain. Audit payloads should contain event IDs, event type, outcome, timestamps, and minimal references; do not store full phone numbers or raw speech in ordinary logs. Retention and restricted access must be approved before live use.

## Required configuration (names only; no secrets committed)

- `NEXORA_TWILIO_ACCOUNT_SID`
- `NEXORA_TWILIO_AUTH_TOKEN` (secret; local secret store or Azure Key Vault only)
- `NEXORA_TWILIO_VOICE_WEBHOOK_URL` (canonical HTTPS URL)
- `NEXORA_TWILIO_GATHER_WEBHOOK_URL` (canonical HTTPS URL)
- `NEXORA_TWILIO_ENABLED=false` (must remain false until approvals and a live endpoint exist)

The account SID is an identifier, not an authentication credential. Never commit tokens, phone numbers, customer data, or webhook signatures. Rotate a token if it is exposed. Validate webhook signatures on every inbound webhook, including status callbacks if later added.

## Twilio Console configuration — deferred

After privacy/legal review and explicit activation approval, configure the purchased/assigned Twilio number's **A Call Comes In** webhook to the canonical voice URL using POST. Configure the Gather action URL in application settings. Do not configure outbound Voice APIs, messaging, recording, transcription, or paid add-ons. No number purchase or account activation is part of this implementation.

## Canada / Alberta release gates

Before accepting real callers, obtain qualified review of the precise call flow under Alberta PIPA and applicable federal privacy/telecommunications requirements. Publish an appropriate privacy notice, define purpose and retention, restrict access, document processors and cross-border data flows, and establish a caller request/complaint path. The greeting discloses that the caller is speaking with an automated AI assistant. If recording or storing audio is ever proposed, treat it as a separate design and approval decision; it is not enabled here. Confirm Twilio processing locations, subprocessors, contractual terms, and data residency against the actual account configuration; an Alberta business location does not itself guarantee Alberta data residency.

## Testing

- `tests/test_twilio_inbound.py`: signature rejection, caller disclosure, no recording/dial TwiML, CRM handoff, CRM outage behavior, invalid caller number rejection, and signature tampering.
- `tests/test_twilio_asgi.py`: route behavior, signed request, XML response, and repeated-field rejection.

Tests use synthetic values and do not contact Twilio.

## Explicitly not authorized

No Twilio account creation, number purchase, paid usage, external contact, outbound calls, SMS, recording, production credentials, Azure provisioning, production deployment, or payment functionality.
