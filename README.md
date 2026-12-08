# NEXORA Revenue Platform

Internal-first revenue operations platform for NEXORA AI.

## Production launch status

NEXORA is **not approved for production**. The release branch has a full green CI run, but there is no Azure subscription/tenant, production database, public HTTPS/WAF edge, real identity configuration, backup/restore evidence or independent launch approval. See the [production launch readiness audit](docs/release/LAUNCH_TONIGHT_PRODUCTION_READINESS.md) for the go/no-go checklist, blockers, deployment plan and monitoring requirements. Latest confirmed full application/infrastructure CI: [run #46334688687](https://github.com/BobbyLXwxtx/nexora-revenue-/actions/runs/46334688687) on baseline SHA `b6c9a880d841bbb5669a7465608eb223cf71f470`. Later commits add release documentation and a Windows preview launcher.

For the consolidated internal product scope, release levels, execution backlog, approval register and launch evidence requirements, see the [Full Launch Execution Plan](docs/release/FULL_LAUNCH_EXECUTION_PLAN.md). This plan does not authorize Azure spending, external integration activation or production deployment.

## Engineering baseline

The frozen internal MVP scope and repository audit are documented in [Lean MVP Build Baseline](docs/architecture/LEAN-MVP-BUILD-BASELINE.md).
The stateless role prompts, strict JSON contracts, validation rules, and execution boundaries are defined in [Agent Contract and Orchestration Standard](docs/architecture/AGENT-CONTRACT-AND-ORCHESTRATION.md).

- Hosting target: Microsoft Azure, later; no cloud resources are provisioned.
- CRM: internal PostgreSQL CRM with encrypted inbound lead intake, idempotency, provenance, staff-review tasks, and append-only event history. The dashboard includes a configurable MSAL Browser authorization-code + PKCE sign-in client; it remains disabled until the tenant, SPA client, API scope and backend configuration are provisioned.
- Voice: Twilio inbound-only adapter and ASGI app; disabled by default and not connected to a live account.
- Email: Microsoft Graph / Outlook draft-only adapter with Entra token provider, approved-template enforcement, consent/suppression checks, and persistent reconciliation outbox. Sending is not implemented.
- Azure: deployment-disabled Bicep baseline for a digest-pinned `Dockerfile.api` custom container on App Service, Key Vault, Log Analytics, Application Insights, and an optional scheduled Container Apps Job; no resources or images are provisioned.
- Development: local-first Python modular monolith; PostgreSQL is the target data store.
- Governance: zero-drift policy hierarchy, fail-closed controls, finite-state workflows, separation of duties, immutable decision/assumption ledgers, and auditable approvals.
- Engineering swarm: deterministic confidence/risk routing, independent five-role consensus, safe assumptions, a durable PostgreSQL engineering event inbox, signed GitHub receipt ingress, policy-gated receipt normalization into review-only backlog tasks, and a one-shot scheduler CLI. An opt-in Azure Container Apps Job template defines a 15-minute UTC schedule; the Azure job, webhook, edge and worker pool are not deployed.
- Payments: explicitly excluded; no payment providers, credentials, or payment actions.

## Safety and authorization boundaries

Agents execute approved business logic; they do not create policy, strategy, facts, offers, pricing, or legal language. The control sequence is:

Request → Policy → Workflow → Handler → Validation → Approval → Action → Audit.

Missing, invalid, untrusted, or unapproved evidence must fail closed. No agent may bypass a workflow state or approve its own request. Twilio inbound webhooks validate `X-Twilio-Signature`; CRM intake encrypts caller and enquiry fields, deduplicates by Twilio CallSid, creates a staff-review task, and leaves contact permission unknown. No outbound AI calls, SMS, recording, or payment functions are implemented.

This repository is not a deployed product. No Azure resources, paid services, production credentials, prospect outreach, outbound AI calls, customer commitments, payment collection, or production actions are authorized by this code commit.

## Windows local preview

For a local engineering preview on Windows with Docker Desktop, use the PowerShell launcher:

```powershell
git clone --branch release/readiness-hardening https://github.com/BobbyLXwxtx/nexora-revenue-.git
Set-Location .\nexora-revenue-
.\scripts\preview\Start-NexoraPreview.ps1
```

Open `http://127.0.0.1:8080`. Stop the stack with `.\scripts\preview\Stop-NexoraPreview.ps1`. The proxy binds to loopback only; live integrations remain disabled. See the [Windows local-preview guide](docs/deployment/windows-local-preview.md) for requirements and troubleshooting.

## Local development

Requires Python 3.12+ and PostgreSQL 16 for database integration tests.

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -e ".[dev,postgres,server,microsoft365,identity]"
python -m control_plane.migrations
pytest
```

The interactive executive dashboard is served through the Nginx reverse-proxy stack defined in `compose.proxy.yaml`; it provides Overview, CRM metrics, Engineering and Governance views. CRM aggregates are fetched only through the authenticated same-origin API and remain unavailable until Entra sign-in and the CRM environment are configured. See [Reverse-proxy dashboard deployment](docs/deployment/reverse-proxy-dashboard.md). The unified ASGI entry point is `integrations.application:app`. CRM API and Twilio routes return HTTP 503 while their respective `NEXORA_CRM_API_ENABLED` and `NEXORA_TWILIO_ENABLED` flags are false. Outlook draft creation is available only through the disabled-by-default authenticated `POST /crm/email-drafts` route; there is no send route. Do not enable any integration until its activation gates are approved and all required secrets and database access are configured. When separately authorized for a local integration test, run:

```powershell
uvicorn integrations.application:app --host 127.0.0.1 --port 8000
```

Never expose the local development server publicly. Use a secret manager for the Twilio auth token, AES-256 CRM encryption key, and separate HMAC fingerprint key. Do not put real secrets in `.env.example`.

Run one authorized development cycle with `python -m control_plane.continuous_cycle_cli` after configuring `NEXORA_DECISION_DATABASE_URL` to the dedicated decision runtime identity. This command processes one bounded batch and exits; a host scheduler is not deployed. See the [Azure cycle host deployment runbook](docs/deployment/autonomous-cycle-hosting.md), [GitHub engineering webhook runbook](docs/integrations/github-engineering-webhook.md), [Entra dashboard browser authentication runbook](docs/integrations/entra-browser-auth.md), [Autonomous Decision Authority Framework](docs/engineering/autonomous-decision-framework.md), [Engineering Agent Workforce](docs/engineering/agent-workforce-architecture.md), [15-minute cycle operations](docs/engineering/autonomous-cycle-operations.md), [autonomous cycle host deployment](docs/deployment/autonomous-cycle-hosting.md), [Go-live readiness register](docs/release/GO_LIVE_READINESS.md), [production security baseline](docs/security/production-security-baseline.md), [incident response runbook](docs/operations/incident-response.md), [backup and restore runbook](docs/operations/backup-restore-drill.md), [security reporting policy](SECURITY.md), [Internal CRM API](docs/integrations/crm-api.md), [Outlook draft integration](docs/integrations/microsoft365-outlook.md), [Azure infrastructure baseline](infrastructure/azure/README.md), [Twilio inbound voice runbook](docs/integrations/twilio-inbound-voice.md), [Zero-Drift Governance](docs/governance/zero-drift-policy.md), [ADR-0001](docs/architecture/ADR-0001-modular-monolith.md), [ADR-0002](docs/architecture/ADR-0002-twilio-inbound-voice.md), and the [Twilio inbound voice runbook](docs/integrations/twilio-inbound-voice.md).
