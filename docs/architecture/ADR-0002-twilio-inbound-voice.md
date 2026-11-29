# ADR-0002: Twilio for inbound voice

- Status: Accepted for implementation; operational activation pending approvals
- Date: 2026-11-29
- Decision owner: NEXORA executive direction

## Context

NEXORA requires an inbound voice path for its internal revenue engine. The product is internal-first, the CRM is an internal NEXORA system, and the operating baseline prohibits autonomous outbound AI solicitation. The implementation must obey immutable governance, fail closed, and avoid paid resources or production deployment.

## Decision

Use Twilio Programmable Voice for inbound calls only. Keep provider-specific webhook verification and TwiML generation behind a framework-agnostic adapter. Pass captured enquiries to the internal CRM through a governed, idempotent `LeadIntakePort`. Record minimal call lifecycle events through an append-only audit port.

## Constraints

- No outbound dialing, SMS, payment processing, payment credentials, call recording, or audio storage.
- Disclose AI identity at call start.
- Verify `X-Twilio-Signature` against the exact canonical HTTPS URL and form parameters before processing.
- CRM intake must be idempotent on Twilio CallSid and must create a staff-review item, not an automatic contact action.
- Missing/invalid data, signature failure, policy failure, or CRM unavailability must fail closed.
- No call booking, quotes, service guarantees, pricing promises, or commitments.
- No secrets in source control; live credentials belong in an approved secret store.
- Live operation requires privacy/compliance review, Twilio account configuration, approved retention, and explicit activation authorization.

## Consequences

The webhook core can be tested without a Twilio account or cloud resources. A small HTTP adapter and CRM implementation remain to be integrated. The current repository does not yet contain an HTTP server or CRM schema; this ADR does not imply a live phone number, reachable endpoint, or completed CRM connection.
