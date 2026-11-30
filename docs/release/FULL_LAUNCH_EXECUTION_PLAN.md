# NEXORA COMMAND — Full Launch Execution Plan

**Document date:** 29 November 2026  
**Jurisdiction:** Alberta, Canada  
**Initial operating model:** Internal-first, single-organization NEXORA revenue operations  
**Hosting target:** Microsoft Azure (not provisioned)  
**CRM:** Internal PostgreSQL  
**Voice:** Inbound only  
**Email:** Microsoft 365 / Outlook draft-only  
**Cost posture:** Minimum viable spend; no paid resources without a separate approved cost envelope

> **Decision: LOCAL ENGINEERING PREVIEW ONLY. PRODUCTION GO-LIVE IS NO-GO.**  
> This plan defines the complete initial internal product and launch path. It is not authority to spend money, create external commitments, enable customer-facing communications, provision Azure, or deploy production.

## 1. Executive launch definition

“Full launch” for the first NEXORA release means a secure, staff-only internal revenue operations platform with the following controlled capabilities:

1. A staff dashboard for Overview, CRM, Engineering and Governance.
2. An internal lead/contact CRM with provenance, encrypted sensitive fields, deduplication, pipeline status, ownership, staff-review tasks and auditable changes.
3. An inbound-only AI receptionist/voice intake path. It must disclose AI use, validate provider signatures, capture only approved data, avoid recording by default, and route new enquiries to human review.
4. A Microsoft 365 workflow that can prepare approved Outlook drafts after consent, suppression and template checks. Sending is out of scope; there is no Mail.Send capability.
5. Revenue and operational reporting based on authorized, available data. No fabricated metrics and no CRM data shown before authenticated API access is configured.
6. A policy-governed engineering/decision control plane with separate reviewer roles, immutable evidence, append-only audit, safe event ingestion and review-only work-item creation.
7. Secure identity, database, secrets, observability, backup/restore, incident handling, operational ownership and a tested rollback path before any production pilot.
8. A documented local Docker preview to allow engineering inspection without opening the service to the public internet.

The initial release is **not** a public SaaS product. Customer self-registration, multi-tenancy, public onboarding, outbound cold calling, outbound AI solicitation, automated email/SMS sending, payments, billing and autonomous customer commitments are excluded.

## 2. Product scope and implementation inventory

| Workstream | Initial release requirement | Current repository evidence | Remaining launch work |
|---|---|---|---|
| Executive dashboard | Staff-only Overview, CRM metrics, Engineering and Governance views | Dashboard and Nginx reverse-proxy Compose stack are present; prior CI included proxy smoke | Browser/UAT review, real identity configuration, accessibility and responsive acceptance |
| Staff identity | Entra-managed staff accounts, authorization-code + PKCE, API audience/scope/role checks | MSAL browser client and API token validation code exist | Real Entra tenant, SPA/API registrations, exact redirect URIs, delegated scope, roles, consent and end-to-end authorization tests |
| Internal CRM | PostgreSQL persistence, encrypted personal fields, idempotent intake, provenance, ownership, review tasks, audit history | CRM API, database migrations, encryption/idempotency and aggregate paths exist | Approved database and keys, production principals, staff workflow UAT, retention/access/correction/deletion procedures |
| Lead intake | Receive approved inbound enquiries, validate source, deduplicate and create human-review work | Inbound intake path and Twilio CallSid deduplication are implemented | Provider sandbox and then controlled number only after security, privacy, telecom and business approval |
| AI receptionist | Inbound call handling and AI disclosure; no unapproved recording or outbound calls | Signed inbound Twilio adapter and application route exist | Twilio account/number, secure public HTTPS callback, verified disclosure/consent wording, sandbox tests and live activation approval |
| Follow-up preparation | Draft-only Outlook follow-up through approved templates and consent/suppression checks | Microsoft Graph / Outlook draft workflow is code-present; sending is not implemented | Entra application/admin consent, internal test mailbox, mailbox restriction, template approval and synthetic end-to-end tests |
| Analytics | Authorized CRM aggregates and operational reporting | Dashboard aggregate client/API path exists | Real data source, metric definitions, data quality checks, access tests and UAT |
| Decision/governance | Policy hierarchy, deterministic decision routing, five-role review, version-bound approvals, immutable audit | PostgreSQL control-plane schema and decision logic are present | Trusted production reviewers, policy/artifact registration, separate authorities and evidence retention |
| Engineering workflow | Signed/deduplicated event ingress, review-only backlog normalization, one-shot cycle execution | Durable event inbox, replay protection, policy-gated normalizer and one-shot CLI are present | Approved event source, HTTPS edge, secret and database identity; scheduler/worker host not deployed |
| Security | Least privilege, fail-closed defaults, secrets isolation, audit and recovery | CI has tested Python dependencies, migrations, role/ACL behavior and selected security controls | Container/SAST/secret scans, SBOM, DAST, independent penetration test, real identity and network testing |
| Operations | Health/readiness, logs/metrics/alerts, on-call, incident response, backup/restore and rollback | Runbooks and a process health endpoint exist | Dependency-aware readiness, real telemetry/alerts, named operators, restore drill, incident exercise and deployment rollback proof |
| Hosting | Azure Canada region design with private data services and controlled ingress | Deployment-disabled Bicep baseline exists | Subscription/tenant, cost approval, network, registry, database, identities, vault, ingress, image and deployment pipeline |
| Local engineering preview | Loopback-only Docker stack for code review | `compose.proxy.yaml` and Windows start/stop PowerShell scripts exist | Docker Desktop engine must start on the workstation; execute the script and verify containers and HTTP health |

### 2.1 Non-negotiable operating restrictions

- Inbound voice only. No cold calls, outbound AI calls, SMS campaigns or automated marketing.
- Outlook drafts only. No sending action or Mail.Send permission.
- Human review for consequential customer communications, lead disposition, offers, pricing and commitments.
- No payments, billing, refunds, banking, payroll or financial execution.
- No public customer onboarding or self-service accounts.
- No production personal/customer data in development, CI or test fixtures.
- No integration flag, worker, webhook, scheduler or external action may be enabled by default.
- Missing, invalid, expired, conflicting or unapproved evidence must fail closed.
- No agent may approve its own request, bypass a workflow state, create policy or make a customer commitment.

## 3. Release levels

### Level 0 — Local engineering preview

Purpose: inspect the current application safely on the owner's Windows workstation.

Entry conditions:
- Complete checkout of `release/readiness-hardening`.
- Docker Desktop installed and Linux-container engine operational.
- First-run Docker terms accepted by the workstation owner.

Execution:
- Run `scripts/preview/Start-NexoraPreview.ps1`.
- Confirm `docker compose -f compose.proxy.yaml ps` shows both services healthy.
- Confirm `http://127.0.0.1:8080/healthz` returns HTTP 200 and the dashboard loads.
- Inspect logs for startup errors.
- Verify API/CRM, Twilio, Graph/Outlook and GitHub webhook integrations remain disabled.
- Verify the proxy is bound only to `127.0.0.1:8080`.
- Stop with `scripts/preview/Stop-NexoraPreview.ps1`.

Exit evidence:
- Workstation OS/Docker versions, commit SHA, container image IDs, health response, dashboard screenshots, relevant logs and test date.
- This level is a development preview, not a business pilot or production service.

### Level 1 — Secured internal staging / pilot

Entry conditions:
- PR #1 independently reviewed, required CI green, branch protections enabled and reviewed change merged to protected `main`.
- Owner decides repository visibility and access controls.
- Approved cost envelope and environment inventory.
- Entra tenant and least-privilege staff/API registrations configured.
- Private PostgreSQL, separate non-admin workload identities, unique encryption/fingerprint keys and Key Vault access configured.
- Alberta privacy/legal review and approved data-flow, purpose, notice, consent, retention, deletion, access/correction and vendor assessment.
- Twilio inbound sandbox and Outlook draft-only test mailbox approved.
- Logging/alerts, incident contacts, on-call ownership, backup/restore and rollback verified.
- Business owner signs a bounded pilot charter listing staff, data, hours, success measures, support and stop conditions.

Pilot limits:
- Staff-only and small cohort.
- Synthetic/test data first; real personal information only after privacy/security controls are approved.
- Inbound voice only; Outlook draft-only with human review.
- No outbound solicitations, automated sending, payments or autonomous commitments.
- Immediate stop on unauthorized access, data exposure, broken consent checks, failed audit integrity, provider-signature failures or inability to restore/rollback.

Exit evidence:
- Signed user acceptance, security/privacy/operations approvals, test report, restore/rollback evidence, issue disposition and pilot outcome.

### Level 2 — Production internal launch

Production is a separate executive decision and cannot be inferred from a successful local preview or CI run.

Required before production:
1. Exact reviewed commit SHA and immutable image digest approved.
2. Protected main branch, required independent review and required checks.
3. Azure subscription, Entra tenant, region, cost estimate and resource inventory approved.
4. Private networking, registry, production PostgreSQL, workload identities, Key Vault, DNS/TLS/WAF and restrictive ingress completed.
5. Production migrations, database grants, secrets, key recovery and restore drill verified.
6. Real Entra staff sign-in, API authorization and negative-access tests passed.
7. CRM, inbound Twilio and Outlook draft paths individually sandbox-tested and explicitly activated only as approved.
8. Readiness checks, telemetry, alert routing, on-call, incident/breach response, capacity limits and rollback validated.
9. Browser/API end-to-end, security, performance, load/soak, privacy and operational tests signed off.
10. Written approval by business owner, engineering, QA, security, privacy/legal, data/DBA, operations and deployment authority.

## 4. Minimum viable build and validation backlog

| Priority | Work item | Acceptance evidence |
|---|---|---|
| P0 | Complete independent review of release PR #1 | Non-draft PR, substantive review, all required checks green, no unresolved blocking review threads |
| P0 | Decide source repository visibility and enable branch protection | Owner decision recorded; protected main requires review and CI |
| P0 | Run the Windows Docker preview | Both Compose services healthy; local URL reachable; proxy loopback-only; integrations disabled |
| P0 | Complete real Entra configuration in staging | Successful sign-in/logout, token expiry, wrong-tenant/client, missing-scope and forbidden-role tests |
| P0 | Establish private PostgreSQL and distinct service roles | Migrations/replay pass; least-privilege positive and negative tests pass using real principals |
| P0 | Provision unique data-protection keys securely | Key Vault access, rotation/recovery procedure and synthetic encryption/decryption verification |
| P0 | Complete Alberta privacy/legal and data-governance review | Approved data inventory, purposes, notices, consent, retention/deletion and vendor/data-location record |
| P0 | Verify CRM business workflow | Staff can review, assign, update and audit synthetic leads; unauthorized access is denied |
| P0 | Verify inbound voice sandbox | Signature validation, AI disclosure, no-recording default, deduplication and human-review routing tested |
| P0 | Verify Outlook draft-only path | Only approved drafts created in restricted test mailbox; no send capability or send permission |
| P1 | Add dependency-aware readiness and operational telemetry | Database/dependency readiness separated from process liveness; logs/metrics/traces and alerts tested |
| P1 | Complete assurance package | SAST, secret scan, container scan, SBOM, DAST, API authorization tests and independent pen-test disposition |
| P1 | Browser, accessibility and device acceptance | Keyboard, screen-reader, mobile/tablet/desktop and critical user journeys signed off |
| P1 | Performance and resilience | Agreed concurrency/volume profile; load, soak, DB exhaustion, retries and failure-recovery evidence |
| P1 | Backup/restore, incident and rollback drills | Measured RPO/RTO, isolated restore, incident exercise and verified rollback artifact |
| P1 | Pilot readiness and training | Named staff, workflow guide, support contact, stop conditions and signed pilot charter |
| P2 | Evaluate future product expansion | Separate approval for multi-tenant SaaS, public onboarding, outbound communications, billing or broader autonomous execution |

## 5. CI and release evidence interpretation

The repository records a passing application/infrastructure CI baseline at commit `b6c9a880d841bbb5669a7465608eb223cf71f470` (workflow run #46334688687) and a later passing run at `9523402d9df9671e469cac033da88692929dfb7d` (workflow run #46340590926) described in the PR. These runs cover the code and disposable test services at those commits, including Python lint/dependency audit, Bicep validation, PostgreSQL migration/ACL checks, unit/integration tests, migration replay and proxy smoke.

Do not represent those runs as proof that:
- the latest branch head has passed CI unless the specific latest-head run is checked;
- the PowerShell launcher was executed successfully on the owner's Windows PC;
- Docker is running locally;
- a real Entra tenant, Azure subscription, production database or external provider is configured;
- privacy/legal/security/QA/operations approvals were granted;
- a live business or production deployment exists.

## 6. Executive approval register

All items below require a recorded approver and evidence before the relevant launch level. A checkbox in this plan is not an approval.

| Approval | Required decision |
|---|---|
| Business owner / CEO | Product scope, internal pilot limits, success criteria and stop conditions |
| Finance / budget owner | Maximum spend, region and recurring-cost envelope before any paid cloud resource |
| Repository owner | Repository visibility, branch protection, merge authority and reviewer assignment |
| Engineering / architecture | Exact commit, threat model, deployment design, migrations and rollback |
| Identity / security | Entra roles, secrets, network policy, vulnerability disposition and pen test |
| Privacy / legal / compliance | Alberta privacy assessment, consent, notices, retention, vendors and telecom/electronic-message review |
| DBA / data owner | Data classification, production DB principals, privileges, backup/restore and recovery |
| QA / product acceptance | Browser/API, workflow, accessibility, performance and user acceptance evidence |
| Operations / incident commander | Monitoring, alerts, on-call roster, incident/breach response and support |
| Deployment authority | Exact environment, commit SHA, image digest, approved integrations, change window and rollback plan |

## 7. Current decision and next executable action

**Current decision remains HOLD for production.** The source contains substantial functionality and a documented loopback-only Docker preview, but the draft PR has no submitted reviews and the preview has not yet been proven running on the Windows workstation.

The immediate next execution is to bring the owner's Windows workstation and Desktop Commander connection online after the pending restart, complete Docker's owner-controlled first-run acceptance, run the checked-in PowerShell launcher, and collect container/health/log evidence. No Azure provisioning, spending, public exposure, outbound communication, external integration activation, production deployment or PR merge is performed by this plan.

## 8. Related release material

- [Production readiness audit](LAUNCH_TONIGHT_PRODUCTION_READINESS.md)
- [Go-live readiness register](GO_LIVE_READINESS.md)
- [Windows local-preview guide](../deployment/windows-local-preview.md)
- [Incident response runbook](../operations/incident-response.md)
- [Backup and restore drill](../operations/backup-restore-drill.md)
- [Production security baseline](../security/production-security-baseline.md)
- [Azure infrastructure baseline](../../infrastructure/azure/README.md)
