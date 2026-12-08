# Internal CRM API

## Status

The authenticated internal CRM API is implemented as a mountable ASGI application and remains disabled by default. No Entra tenant or CRM API app registration is connected. The unified entry point is `integrations.application:app`; it routes CRM requests and Twilio webhooks while keeping both integrations disabled unless their independent flags and secrets are configured.

## Routes

| Method | Route | Action |
|---|---|---|
| GET | `/crm/leads` | Paginated lead summaries; optional status, limit, offset |
| GET | `/crm/metrics` | Role-scoped aggregate pipeline counts; does not return lead PII |
| GET | `/crm/leads/{lead_id}` | Lead detail, including decrypted contact/enquiry fields, subject to role and record scope |
| PATCH | `/crm/leads/{lead_id}` | Update status and/or owner with required optimistic `expected_version` |

Lead creation is performed by the signed Twilio inbound path. The API exposes no lead deletion, no consent modification, no verification timestamp modification, no outbound call, no email-send, and no payment route.

## Authentication

`integrations/crm/identity.py` validates Microsoft Entra delegated access tokens using RS256, cached tenant JWKS, exact issuer, audience, tenant ID, expiry, `azp` authorized-party claim against `NEXORA_ENTRA_ALLOWED_CLIENT_IDS`, and the required `scp=access_as_user` delegated scope. Tokens missing that scope or containing only unrelated scopes are rejected. Unknown app roles are rejected rather than silently accepted. It maps the verified `oid`/subject and Entra app-role claims into a CRM actor. Request JSON and arbitrary headers cannot supply actor identity, scopes or roles.

The Entra app registration must expose the CRM API audience and define the following app roles:

- `CEO_OWNER`
- `ADMINISTRATOR`
- `CRO`
- `SALES_MANAGER`
- `SALES_REPRESENTATIVE`
- `COMPLIANCE_ADMINISTRATOR`
- `READ_ONLY_ANALYST`

Assign roles only through separately approved identity governance. Sales representatives are restricted to their assigned lead queue and assigned lead records. Managers can reassign leads. Read-only analysts can list summary fields but cannot retrieve personal lead details or update records. Every list, detail, update, and aggregate metrics operation is audited. Sales representatives receive aggregate counts limited to their own assigned records; management and analyst roles receive organization-level aggregate counts according to the service role matrix.

The Entra API audience is configured separately as `NEXORA_ENTRA_CRM_API_CLIENT_ID`; the comma-separated `NEXORA_ENTRA_ALLOWED_CLIENT_IDS` setting restricts which client applications may call the API. The allowlist must contain only approved application IDs and must be reviewed when an app is added or retired.  the Microsoft Graph client application uses `NEXORA_ENTRA_CLIENT_ID`. They are not assumed to be the same registration.

## Database and security boundary

Each request uses a request-scoped PostgreSQL connection through the dedicated `NEXORA_CRM_API_DATABASE_URL` identity. Do not reuse the Twilio intake or Outlook runtime database credentials. The CRM identity must not own tables or mutate consent, source, or immutable history fields. The request then passes through the governed CRM service. Lead personal data is encrypted at rest with AES-256-GCM. Database triggers enforce source immutability, consent/verification workflow boundaries, finite status transitions, optimistic version increments, and append-only history.

The API is disabled unless `NEXORA_CRM_API_ENABLED=true` and the database, Entra tenant/audience, exact `NEXORA_ENTRA_CRM_API_SCOPE=api://<API-APP-ID>/access_as_user`, encryption key, and fingerprint key are present. Each verified access token must carry the exact delegated `access_as_user` scope in its space-delimited `scp` claim. The runtime host must additionally enforce TLS, network access restrictions, rate limiting, request timeouts, and trusted reverse-proxy behavior. JWKS retrieval is cached; allow only the required Entra identity metadata/JWKS access through the platform's controlled egress policy.

## Activation prerequisites

1. Provision an Entra tenant and a dedicated CRM API app registration.
2. Configure the exact API audience and app roles; assign roles to formally appointed people.
3. Configure the approved database and separate runtime/audit DB privileges.
4. Place encryption and fingerprint keys in a secret manager.
5. Implement and populate an approved Entra user registry so owner assignments can be validated against active users; current owner IDs are not yet checked against a synchronized directory.
6. Complete Alberta PIPA privacy review, retention policy, access review, and security testing.
7. Run synthetic integration tests, then a separately authorized internal pilot.

No live API endpoint is deployed or enabled. Entra tenant creation, role assignments, Azure provisioning, and production deployment remain separate approvals.
