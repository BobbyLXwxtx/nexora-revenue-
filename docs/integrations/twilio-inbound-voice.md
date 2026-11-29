# Twilio inbound voice integration

## Decision and boundary

Twilio is NEXORA's selected provider for inbound voice. The implementation is inbound-only. It contains no outbound dial capability, SMS capability, payment API, call recording, or audio storage. Twilio speech recognition captures a live enquiry through `<Gather>`; it does not store an audio recording.

## Implemented components

- `integrations/twilio/inbound.py`: signature verification, caller disclosure, enquiry capture controller, fail-closed responses.
- `integrations/twilio/asgi.py`: bounded POST-only ASGI webhook routes, duplicate-header/form rejection, no query-string ambiguity, async thread dispatch.
- `integrations/twilio/application.py`: environment-driven composition root, request-scoped PostgreSQL connections, disabled by default.
- `integrations/crm/postgres.py`: encrypted CRM lead persistence, list/detail reads, guarded status/owner updates, HMAC-keyed idempotency fingerprints, staff-review task creation, idempotent Twilio call audit.
- `database/migrations/0007_crm_inbound_voice.sql`: CRM leads, follow-up tasks, append-only CRM/call events and indexes.
- `database/migrations/0008_crm_provenance_fields.sql`: record ownership and explicit unverified state.
- `database/migrations/0009_crm_lead_lifecycle_guards.sql`: optimistic versioning, finite status transitions, protected source fields, and delete/truncate guards.

The CRM stores caller number, dialed number, and speech transcript as AES-256-GCM ciphertext. A separate HMAC key fingerprints the request for duplicate detection without storing raw PII or a plain SHA hash. The key material must be supplied through a secret manager; no key is committed. The app refuses to start when enabled without its dedicated `NEXORA_TWILIO_DATABASE_URL`, Twilio, canonical URL, encryption, and fingerprint configuration. This database identity must be restricted to inbound intake inserts and audit writes; it must not be shared with the CRM API or email runtime.

Each unique Twilio CallSid creates one lead and one staff-review task. Replays with the same content return the same lead. Reuse of a CallSid with changed content is rejected. Contact permission remains `unknown`; receiving an inbound call is not treated as permission for later marketing contact. CRM creation and its audit event are committed transactionally.

The CRM repository also supports paginated lead queue reads, decrypted lead detail reads, and optimistic-concurrency updates to owner and status. The finite status path is `needs_review → in_progress → qualified → closed`, with `needs_review → closed` and `in_progress → closed` allowed for closure. Stale versions and invalid transitions are rejected. Source identity, original encrypted intake fields, consent status, and verification timestamps cannot be changed through the general update method. Contact permission and verification require separate evidence-backed workflows. These repository methods must only be called behind a future authenticated CRM service/API; no public CRM CRUD endpoint is exposed yet.

## Call flow

`Twilio inbound call → HTTPS ASGI endpoint → X-Twilio-Signature validation → AI disclosure → speech Gather → signature validation → encrypted CRM lead + staff-review task → append-only audit → caller confirmation`.

The greeting identifies NEXORA's assistant as AI and tells callers not to share card or banking information. The system only captures an enquiry and passes it to staff. It must not quote prices, promise availability, book appointments, make service guarantees, collect payment information, or make contractual commitments. No recording is enabled.

If CRM persistence fails, the caller is not told that the enquiry was saved. The handler returns a retry response. A repeated webhook with the same CallSid and same payload is idempotent.

## Configuration

Required when `NEXORA_TWILIO_ENABLED=true`:

- `NEXORA_TWILIO_DATABASE_URL`
- `NEXORA_TWILIO_AUTH_TOKEN` — Twilio auth token; secret
- `NEXORA_TWILIO_VOICE_WEBHOOK_URL` — exact canonical HTTPS URL
- `NEXORA_TWILIO_GATHER_WEBHOOK_URL` — exact canonical HTTPS URL
- `NEXORA_CRM_ENCRYPTION_KEY` — base64-encoded 32-byte AES-256 key
- `NEXORA_CRM_FINGERPRINT_KEY` — base64-encoded key of at least 32 bytes

`NEXORA_TWILIO_ENABLED=false` is the repository default. Store keys in a local secret manager during development and Azure Key Vault if Azure is later approved and provisioned. Do not use `.env.example` for real credentials. Rotate keys through a separately designed key-versioned migration process; current encryption has no automated key rotation.

## HTTP and deployment requirements

The ASGI application is mountable but is not deployed or exposed to the internet. A future hosting layer must provide TLS, rate limits, request timeouts, trusted proxy configuration, health checks, restricted network access, and safe operational logging. The signature validator must use the exact external URL Twilio called. The ASGI adapter rejects query strings to avoid URL canonicalization ambiguity. Do not construct external URLs from arbitrary forwarded headers.

## Canada / Alberta release gates

Before live callers are accepted, obtain qualified review of the exact call flow under Alberta PIPA and applicable federal privacy/telecommunications requirements. Approve the privacy notice, collection purpose, retention schedule, access roles, breach process, caller request/complaint path, and cross-border processor/data-flow assessment. Confirm Twilio processing locations, subprocessors, and contractual terms; an Alberta business location does not guarantee Alberta data residency.

No Twilio account creation, phone-number purchase, paid usage, production credentials, Azure provisioning, production deployment, outbound calls, SMS, recording, or payment functionality is authorized by this implementation.

## Testing

Synthetic tests cover webhook signature verification, AI disclosure, no recording/dial TwiML, CRM handoff failure, request limits and header/form ambiguity, disabled-by-default startup, AES-GCM field encryption, keyed fingerprints, persistent lead idempotency, staff-review task creation, PII exclusion from audit payloads, and audit-chain integrity. CI tests use disposable PostgreSQL; they do not contact Twilio or use real customer data.
