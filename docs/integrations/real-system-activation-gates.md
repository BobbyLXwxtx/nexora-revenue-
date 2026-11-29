# Real-system integration activation gates

This document separates committed implementation from live external operation.

| Integration | Implemented baseline | Still required before activation |
|---|---|---|
| Internal CRM | PostgreSQL lead schema, encrypted inbound lead repository, list/detail/update actions, optimistic concurrency, role/scope-gated service, idempotency, staff-review task, append-only event history | Approved database instance, production role grants, Entra/OIDC token verification and middleware, authenticated CRM API endpoints, key management/rotation, access and retention review |
| Outlook email | Microsoft Graph draft-only client, Entra token provider, approved-template renderer, consent/suppression checks, encrypted draft outbox | Entra tenant/app registration, admin consent for Mail.ReadWrite only, mailbox-scoped access, secret store, approved templates, consent evidence and suppression operations, sandbox tests; Mail.Send and message sending remain excluded |
| Twilio Voice | Signed inbound webhook controller, bounded ASGI endpoints, disabled-by-default app, encrypted CRM handoff, call audit | Twilio account/number, secret store, public HTTPS hosting, privacy/legal review, approved caller notice/retention, sandbox test, explicit operational activation |
| Azure | Azure target architecture | Subscription, Entra tenant, region/data-residency review, cost estimate, separate spending and deployment approval |
| Payments | Excluded | No payment providers, credentials, APIs, billing execution, or payment actions |

## Approval sequence

Design → implementation → synthetic tests → security review → privacy/compliance review → separately authorized integration sandbox → operational readiness review → explicit activation approval.

Passing CI is not production authorization. A connected CRM record, email address, or phone number is not evidence of consent. Any later outbound contact must be separately authorized by policy, consent/suppression evidence, a validated workflow, and the approval matrix.

No paid services, external contact, Twilio number purchase, Azure provisioning, or production deployment are authorized by this repository work.

## Database service identity gate

The repository now includes `database/roles/bootstrap_service_roles.sql` and
`docs/security/service-role-bootstrap.md`. The bootstrap creates separate
non-login roles for Twilio intake, CRM API, Outlook draft runtime, and read-only
reporting. CI applies the script to an ephemeral PostgreSQL database and runs
negative ACL tests. This is not a live database deployment: an authorized DBA
must apply it to a separately provisioned database, bind unique login principals,
and repeat the checks using those actual principals before any service is enabled.

## Dedicated runtime database identities

CRM, Twilio inbound, and Outlook database scopes now verify their authenticated
PostgreSQL login before repository use. Each must inherit exactly one assigned
NEXORA service role; privileged, shared, impersonated, cross-service, or
non-inheriting identities fail closed. See
`docs/security/runtime-database-identity.md`.

The CI suite creates a synthetic PostgreSQL CRM login and tests both its
permitted and forbidden service identity claims. This remains an ephemeral test:
real environment principals must be provisioned by an authorized DBA, configured
through the approved secret/managed-identity path, and independently verified.
