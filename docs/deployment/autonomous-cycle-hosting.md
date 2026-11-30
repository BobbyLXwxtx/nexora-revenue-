# NEXORA autonomous engineering cycle — host deployment contract

**Status:** the one-shot scheduler CLI, PostgreSQL inbox, receipt normalizer and Azure Container Apps Job template are implemented. No Azure resource, recurring scheduler, public webhook, agent worker pool or production action adapter is deployed.

## What the 15-minute job does

On each scheduled invocation, the CLI:

1. Uses its dedicated managed identity to obtain a PostgreSQL Entra token and connects with TLS certificate validation.
2. Normalizes pending authenticated GitHub receipts only under the active version of the dedicated immutable policy artifact `artifact_type=engineering_policy`, `artifact_key=NEXORA-ENGINEERING-EXECUTION`. A receipt becomes a deduplicated review-only engineering backlog item bound to that policy version and the exact signed-body SHA-256. An unrelated policy activation cannot authorize it. If the dedicated engineering policy is absent, expired or revoked, the receipt remains pending.
3. Acquires the PostgreSQL single-runner lease for the internal observation inbox.
4. Evaluates version-pinned internal observations, appends decision and assumption evidence, creates missing-evidence/approval/validation tasks, and acknowledges only after the cycle ledger is committed.
5. Emits a small JSON summary and exits.

A GitHub review state, passing check, workflow run or webhook signature is not an NEXORA approval. The normalizer does not create an execution request, merge a branch, deploy, contact a customer or run code. It writes only a review task for an approved worker to inspect.

## Azure host configuration

The Bicep template defines a scheduled Azure Container Apps Job with:
- cron `*/15 * * * *` (UTC);
- one parallel replica and one completion;
- 900-second replica timeout and no platform retry;
- system resource sizing of 0.25 CPU / 0.5 GiB;
- private/internal Container Apps environment attached to an existing delegated infrastructure subnet;
- immutable ACR image reference;
- user-assigned managed identity for database access and ACR pull only.

Microsoft documents five-field cron expressions for scheduled jobs and specifies that they are evaluated in UTC: [Azure Container Apps Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs).

## Two-stage identity provisioning

The user-assigned identity is intentionally separated from the scheduled job so the database role can be created first.

**Stage 1 — identity only:** deploy with `deployResources=true`, `createCycleJobIdentity=true`, `enableCycleJob=false`. Record the Bicep outputs:
- `cycleJobIdentityName`
- `cycleJobIdentityPrincipalId`
- `cycleJobIdentityClientId`

An appointed PostgreSQL Entra administrator maps the identity to the dedicated database group:

```sql
SELECT * FROM pgaadauth_create_principal('<cycleJobIdentityName>', false, false);
GRANT nexora_decision_runtime TO "<cycleJobIdentityName>";
```

The `nexora_decision_runtime` group has narrow control-plane ledger and event-review access. It does not have CRM lead, policy mutation, approval, merge, or production deployment permissions.

**Stage 2 — schedule:** after the DBA verifies the principal and group mapping, the image digest is available in ACR, the private subnet/DNS/egress are validated, and cost/security approvals are recorded, deploy with `deployResources=true`, `createCycleJobIdentity=true`, `enableCycleJob=true`.

The job's user-assigned client ID is injected to Azure Identity. The app obtains a token for `https://ossrdbms-aad.database.windows.net/.default` and uses it as the PostgreSQL password with `sslmode=verify-full`. No database password is stored in job configuration. See [Microsoft's PostgreSQL managed identity guide](https://learn.microsoft.com/en-us/azure/postgresql/security/security-connect-with-managed-identity).

## Retry and failure policy

The platform schedule has no automatic replica retries. This avoids duplicate overlapping runs when a database transaction completed but the container did not exit cleanly. Recovery relies on:
- stable observation/event IDs and unique deduplication keys;
- PostgreSQL transaction boundaries and append-only acknowledgement events;
- one session-level inbox lease;
- receipt normalization unique per receipt;
- idempotent work-item creation;
- pending unacknowledged observations being re-read on the next schedule.

A non-zero exit, queue age increase, absent active policy, database connection error or audit-write failure must alert the designated operator. The job must not bypass a failed gate or silently mark an event complete.

## Event publisher path

The separate GitHub webhook receiver is disabled by default. After it receives a valid HMAC signature, allowlisted repository, allowlisted event/action and unique delivery/body hash, it stores a sanitized receipt. The 15-minute job then normalizes it into a review task under the current active policy. The receipt body itself is not stored.

The public webhook path still requires a provisioned HTTPS WAF/rate-limiting edge and approved endpoint/secret configuration. The local Nginx rate limiter is not a deployed Azure ingress. Until that edge is deployed and tested, keep `enableGithubWebhook=false`.

## Current execution boundary

The scheduler currently has no external side-effect executor. It can normalize external event receipts into review tasks, evaluate trusted internal observations, record assumptions, and create evidence/approval/validation tasks. It cannot autonomously merge code, apply production migrations, deploy, send email/SMS, call customers, make payments or make commitments.

Before connecting future code-generation or merge workers, each adapter must revalidate the active policy version, exact artifact digest, workflow state, authenticated actor, current approval authority, budget, compliance and idempotency immediately before acting. Agents do not grant themselves authority.

## Go-live checklist

- [ ] Approved Azure subscription, resource group, cost estimate and deployment sign-off.
- [ ] Existing ACR, digest-pinned image and supply-chain scan.
- [ ] Private VNet, delegated Container Apps infrastructure subnet, DNS and approved egress.
- [ ] User-assigned managed identity created and PostgreSQL principal mapped.
- [ ] Migrations 0001–0018 and DBA role bootstrap applied by appointed database administrator.
- [ ] Verify runtime identity can read/append only required decision, receipt and work ledger records.
- [ ] Test token acquisition, PostgreSQL TLS hostname validation and credential rotation.
- [ ] Run duplicate delivery, overlapping scheduler, crash-before-ack, audit failure and recovery drills.
- [ ] Configure alerts for job failures, pending receipt age and pending observation age.
- [ ] Independent security, Alberta privacy/legal, data residency, backups and restore reviews.
- [ ] Signed authority and release approvals.
