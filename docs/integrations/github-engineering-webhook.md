# GitHub engineering webhook — registration and safety runbook

**Status:** code and database receipt schema are implemented. The webhook is disabled in local Compose and Azure Bicep defaults. No live GitHub webhook or public URL has been configured.

## Endpoint and secret

Future endpoint (not deployed):

```
https://<approved-nexora-domain>/webhooks/engineering/github
```

Configure GitHub's webhook as:
- Content type: `application/json`
- Secret: a randomly generated secret of at least 32 bytes, stored in the authorized Azure Key Vault secret store; never put it in Git, an issue, a PR, a chat message or a parameter file.
- SSL verification: enabled.
- Events: select only the events listed below.

The receiver verifies GitHub's `X-Hub-Signature-256` HMAC-SHA256 header over the exact raw request body using constant-time comparison. It enforces the exact repository allowlist, delivery UUID, action allowlist, body size limit, safe ref/commit syntax and duplicate-key JSON rejection.

## Accepted events

| GitHub event | Accepted action | Internal receipt mapping |
|---|---|---|
| `issues` | `opened`, `reopened` | `engineering.story.created` |
| `push` | push (branch deletion rejected) | `engineering.implementation.started` |
| `pull_request` | `opened`, `reopened`, `synchronize`, `ready_for_review` | `engineering.pr.created` |
| `pull_request_review` | `submitted` | `engineering.code.reviewed` |
| `check_run` | `completed` | `engineering.test.completed` |
| `workflow_run` | `completed` | `engineering.build.completed` |

Unknown event types/actions are rejected. The GitHub webhook `ping` event is not part of the application allowlist; do not select it as a production event source.

## Data minimization

The receiver does not persist the raw webhook body, issue/PR title or body, comments, review text, usernames, email addresses or profile data. It stores only:
- repository name, provider event/action, object kind/number;
- bounded source reference and commit SHA;
- allowlisted outcome/conclusion;
- SHA-256 digest of the exact signed body;
- GitHub delivery UUID and receive timestamp.

The delivery UUID and signed-body SHA-256 are unique in PostgreSQL. A repeated delivery with the same ID and body returns `202 duplicate`; reuse of either identifier with different signed content is rejected. The raw body is only held in request memory for signature verification and then discarded.

## Database separation

The webhook app connects as a distinct Entra managed identity / PostgreSQL principal and inherits only `nexora_event_ingress`. That group can append/read the receipt table and append audit records. It cannot read CRM data, decision records, policy versions or the internal observation queue; it cannot create work items, approvals or execution requests.

The scheduled job runs as a separate managed identity with `nexora_decision_runtime`. It reads receipts and, only when the current version of the dedicated `engineering_policy` artifact `NEXORA-ENGINEERING-EXECUTION` is effective, creates a review-only engineering work item and an append-only normalization event. An unrelated policy activation cannot authorize an event. The work item is tied to the exact policy version and receipt SHA-256. If the dedicated engineering policy is absent, expired or revoked, the receipt remains pending.

A GitHub review marked "approved" is not a NEXORA approval. A passing CI result is not permission to merge or release. Webhook events cannot authorize actions.

## Required public-ingress safeguards

Do not enable `NEXORA_GITHUB_WEBHOOK_ENABLED` or Bicep `enableGithubWebhook` until:
1. An approved HTTPS domain, TLS certificate and public edge are configured.
2. A WAF/reverse-proxy ingress applies a strict body limit, request rate limit, timeout and origin/network controls. The checked-in Nginx rate limiter currently applies only to the local Compose proxy; it is not deployed in Azure.
3. The edge forwards the exact `X-GitHub-Delivery`, `X-GitHub-Event` and `X-Hub-Signature-256` headers and preserves the exact request body bytes.
4. Key Vault contains the generated HMAC secret and the App Service managed identity has only Key Vault Secrets User for that vault.
5. The App Service managed identity has been separately mapped by the PostgreSQL Entra administrator to the `nexora_event_ingress` group.
6. Privacy, retention, threat model and production authorization are reviewed.

## Activation sequence

1. Create the GitHub webhook only after the HTTPS endpoint and WAF are deployed.
2. Configure the exact single-repository allowlist `BobbyLXwxtx/nexora-revenue-`.
3. Store the HMAC secret in Key Vault, then provide only its Secret URI to the approved infrastructure deployment.
4. Enable webhook ingress only after the database identity and route are verified.
5. Send a synthetic test event. Confirm the receiver returns 202 and that the database contains the minimal sanitized receipt—not the raw payload.
6. Verify an identical replay returns duplicate and altered-body replay is rejected.
7. Verify the scheduled normalizer creates one review-only task under the current active policy and leaves receipts pending when no policy is active.
8. Confirm no merge, code execution, deployment or customer communication is triggered.

## Current operating state

No GitHub webhook, secret, public HTTPS endpoint, WAF, Azure App Service, production Entra identity or PostgreSQL database has been configured. Keep the webhook disabled. The local Compose stack explicitly sets `NEXORA_GITHUB_WEBHOOK_ENABLED=false`.
