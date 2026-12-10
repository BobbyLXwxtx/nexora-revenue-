# NEXORA Composio-First Funding Intelligence Core

## Architecture decision

PostgreSQL is the canonical system of record for NEXORA funding operations. Composio is the only supported external integration and execution boundary for the funding product. The Base44 application is a customer/operations interface; it is not a second CRM or a second source of funding data.

No app-specific Gmail, Outlook, OneDrive, Google Drive, Dropbox, Notion, Slack, CRM, calendar, or messaging adapter should be added directly to NEXORA. Provider access, user-granted credentials, and provider API execution are routed through Composio. NEXORA stores only Composio connection references and operational metadata; it never stores provider access tokens or refresh tokens.

The legacy Microsoft 365 and Twilio code packages remain in the repository for historical compatibility, but the unified ASGI entry point no longer routes requests to those direct adapters. Their former routes return HTTP 410. The active external boundary is the Composio webhook ingress and the governed Composio execution gateway.

## Canonical relational model

The core is intentionally relational and normalized. PostgreSQL 16 is used for operational records, foreign keys, unique constraints, transactions, search indexes, provenance, approval relationships and audit linkage. Do not introduce a graph database, event broker, microservices or a second SaaS CRM for V1.

| Table | Responsibility |
|---|---|
| `organizations` | Legal/operating applicant identity, organization type, sector, jurisdiction and protected contact details. |
| `funding_profiles` | Current funding mandate and a versioned single source of truth for matching. |
| `opportunities` | Source-linked grants, contributions, tax credits, financing and public procurement notices. |
| `opportunity_scores` | Explainable, versioned scores for one organization/profile against one opportunity. |
| `funding_pipeline` | Main organization-to-opportunity pursuit record and lifecycle. |
| `applications` | Requested amount, draft/review/submission state and human approval evidence. |
| `documents` | Metadata and provider file IDs only; document bytes stay in the connected document service. |
| `tasks` | Human and agent work queues, deadlines, ownership and required approvals. |
| `composio_connections` | Organization/user-to-Composio connected-account references and connection state. |
| `agent_runs` | Agent/workflow execution trace, linked to the persistent workflow/execution control plane. |
| `communications` | Provider message/thread IDs and approval/status metadata; no unnecessary message body archive. |
| `awards` | Verified award decision and amount linked to an application. |
| `payments` | Expected/received grant disbursements linked to an award; not NEXORA subscription billing. |
| `activity_log` | Redacted domain event history linked to the hash-chained `audit_events` ledger. |

### Relationship map

```text
organizations
  ├── funding_profiles
  ├── composio_connections
  ├── funding_pipeline ── opportunities
  │      ├── opportunity_scores
  │      ├── applications
  │      │      ├── documents (external file references)
  │      │      └── awards ── payments
  │      ├── tasks
  │      └── communications
  ├── agent_runs
  └── activity_log

Composio webhook
  └── composio_webhook_events (idempotent inbox)
        └── funding runtime claims/processes event
              └── approved workflow / agent decision
                    └── execution_request
                          └── approval + active policy
                                └── Composio action
                                      └── redacted result + activity/audit event
```

## Matching and outcome semantics

- `fit_score` is an evidence-based eligibility/strategic fit score from 0–100. It is not a probability of award.
- `win_probability` and `success_probability` remain NULL until a versioned, evaluated and calibrated model is supported by enough verified outcome data. Database checks reject probability values without model version and validation timestamp.
- Effort and competition scores have independent meanings and evidence. Competition is not guessed from fit.
- PostgreSQL enforces a source URL and source-check timestamp before an opportunity can be marked open. Human-verified status additionally requires a verifier. Missing or unknown eligibility criteria remain unknown; agents cannot silently infer them.
- Every score records the funding-profile version, model/score version, evidence references, missing information, confidence and explanation. A fit score is never a predicted award probability.
- Winning/award patterns are built only from verified award and rejection outcomes, not from unverified notices or synthetic records.

## Pipeline lifecycle

The supported stages are:

`discovered → qualified → analyzing → preparing → drafting → review → ready → submitted → under_review → approved/rejected → funded`

A pipeline item can also be withdrawn or closed. Each state transition should be recorded with actor, prior/new state, version, timestamp, reason and evidence. Optimistic version checks prevent concurrent agents or staff from overwriting each other.

Submission is a controlled state transition, not an AI side effect. A record cannot enter `submitted` unless a human-reviewed application has a matching persisted approval decision and a submission reference/time. Award state likewise requires a verifiable award source. Payment records represent award instalments and reconciliation, not grant probability or NEXORA SaaS billing.

## Composio execution contract

Composio's Execute Tool API uses a project API key and a provider connected-account reference. NEXORA's adapter targets the current v3.1 API and uses the exact Composio tool slug and schema approved in a server-side allowlist. The tool slug is never accepted from browser/client input. (See [Composio API reference](https://docs.composio.dev/reference/api-reference) and [tool execution reference](https://docs.composio.dev/reference/api-reference/tools/execute-tool).)

Each approved action definition contains:
- NEXORA action key;
- exact Composio toolkit slug and tool slug;
- exact tool version or `latest`;
- exact JSON input schema, required properties and allowed properties;
- review notes for the tool's data access, permissions and side effects.

The allowlist is empty by default. No external action can execute until the exact tool schema is retrieved, reviewed and checked into the server-owned registry. A Composio toolkit's presence in search results is not proof that the user's customer account is connected or authorised.

### Execute sequence

1. A verified user or signed Composio trigger creates a domain request.
2. NEXORA records a minimal, redacted request and idempotency digest in PostgreSQL.
3. A deterministic workflow validates required fields, applicant authority, source evidence, privacy, budget and compliance requirements.
4. The request enters approval and waits for an authorised, independent human decision.
5. The gateway checks the persistent workflow state, exact approval binding, authority grant, effective policy version, action allowlist and organization-scoped active Composio connection.
6. The request is committed as `running` before the network call. No DB transaction is held open across the remote request.
7. Composio executes the allowlisted tool for the stored connected account/user.
8. Success, rejection or uncertain outcome is persisted with a redacted result summary, provider log ID, correlation ID and audit event.
9. Domain records/pipeline stages are updated only by a separately validated workflow step, not by trusting arbitrary external tool response text.

### Idempotency and uncertain outcomes

- The caller supplies a unique idempotency key. Reusing it with a different actor, organization, action, connection, workflow, approval or argument digest is rejected.
- A request in `running` after process interruption is moved to `reconciliation_required`. It is never automatically submitted again.
- Network timeouts, HTTP 5xx, malformed responses and ambiguous tool results are treated as uncertain. Human or system reconciliation checks the provider-side result before a fresh action can be authorised.
- Provider tool output is untrusted data, not executable instructions. Only required, redacted fields are persisted.
- External sends, application submissions, payments, permission changes and connection revocations must have explicit policy and approval treatment. No autonomous self-approval.

## Composio webhook contract

The ingress path is `POST /webhooks/composio`, disabled unless explicitly configured. It accepts only bounded JSON payloads and verifies Composio's HMAC-SHA256 signature over:

```text
webhook-id + "." + webhook-timestamp + "." + raw_body
```

The `webhook-signature`, `webhook-id` and `webhook-timestamp` headers are required. Signatures are compared in constant time and timestamps are limited to a five-minute tolerance. The exact raw body is used for signature calculation. See [Composio webhook delivery and verification](https://docs.composio.dev/docs/setting-up-triggers/subscribing-to-events).

The signed event is then inserted into `composio_webhook_events` using `webhook-id` as the idempotency key. The inbox stores a payload digest and redacted routing metadata only; raw event bodies, email contents, documents and credentials are not archived. The HTTP endpoint acknowledges queue acceptance; processing belongs in a separate worker.

Composio documents retry delivery for failed webhook responses and stable webhook IDs across attempts. NEXORA therefore deduplicates at ingress and keeps processing idempotent. Connection activation/expiry and trigger-message events enter the same inbox; a worker must update connection state or create a workflow only after validating event type, tenant binding and source data.

## Data and security boundaries

- The schema provides ciphertext columns and an HMAC lookup column for organization contact details, but the encryption/decryption, key-management, rotation and field-access adapter is not implemented or tested. Do not write plaintext contact PII or enable organization-contact writes until that adapter is in place.
- Provider credentials live only in Composio. NEXORA stores `connected_account_id`, toolkit slug, Composio user identity and status.
- Documents table stores external file IDs, URLs and metadata only. Actual content remains in Google Drive, OneDrive/SharePoint, Dropbox or another user-authorised provider through Composio.
- Communications store provider message IDs, thread IDs, direction, status and approval reference; avoid storing full email/message bodies.
- Audit events are hash chained and append-only. Domain activity records are append-only. Redact payloads and do not include API keys, access tokens, refresh tokens or unnecessary personal data in logs.
- Separate NOLOGIN roles isolate funding CRUD, Composio execution and webhook ingress. The webhook role can only add/query redacted event envelopes, audit events and activity log entries; it cannot execute workflows or change funding records.
- Webhook ingress and action execution are disabled until the relevant database roles, secrets, public HTTPS endpoint and Composio account connections are configured.

## Current delivery status

Committed on `feature/composio-funding-intelligence-core`:
- Migrations `0016_funding_intelligence_core.sql`, `0017_composio_execution.sql` and `0018_composio_webhook_inbox.sql`;
- dedicated least-privilege Funding Runtime, Composio Executor and Composio Webhook roles;
- Composio v3.1 HTTP adapter, strict server-side action registry and schema validation;
- approval/policy-gated execution gateway with idempotency and reconciliation handling;
- signed webhook verifier, idempotent metadata-only inbox and disabled-by-default ASGI route;
- tests for adapter request shape, registry schema checks, signature verification and disabled legacy routes.

Not yet activated:
- migrations have not been applied to a database;
- new service role principals have not been provisioned;
- no NEXORA Composio project key or webhook signing secret is stored;
- no organization-specific connected accounts have been verified as active in the NEXORA database;
- the action allowlist contains no production tool definitions;
- no event consumer has been deployed to process the webhook inbox into funding workflows;
- no database, API, trigger subscription, public webhook, deployment or external action has been activated.

The next implementation unit is a bounded opportunity-intake worker using a verified source-search action and source extraction action, followed by human-reviewed organization matching. Do not enable outbound email, customer file writes, submissions, or payments as part of this first worker.
