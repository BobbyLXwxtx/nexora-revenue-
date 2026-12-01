# NEXORA COMMAND — Production Launch Readiness Audit

**Assessment date:** 29 November 2026  
**Scope:** Internal-first NEXORA revenue operations platform  
**Jurisdiction:** Alberta, Canada  
**Hosting decision:** Microsoft Azure  
**Repository:** BobbyLXwxtx/nexora-revenue-

> **PRODUCTION GO/NO-GO: NO-GO.** The project is a tested development/release candidate, not a production service. A controlled loopback-only preview is possible. A live staff or customer launch is not supported by the current infrastructure, identity, data, operational or approval state.

## 1. Executive assessment

The release branch contains substantial application code: an interactive dashboard, internal CRM API, Entra token-validation and browser-authentication code, inbound Twilio adapter, Outlook draft-only integration, immutable governance/control-plane persistence, an engineering event inbox, signed GitHub webhook ingestion, policy-gated review-task normalization, and an opt-in Azure scheduler template.

The application/infrastructure baseline at commit `b6c9a880d841bbb5669a7465608eb223cf71f470` passed [full CI run #46334688687](https://github.com/BobbyLXwxtx/nexora-revenue-/actions/runs/46334688687). That run completed Ruff, strict Python dependency audit, Bicep compilation and safe-parameter validation, all 18 PostgreSQL migrations, DBA role bootstrap and ACL checks, unit/database integration tests (including delegated-scope and policy binding), migration replay and local reverse-proxy smoke. Later branch commits refresh release references and add Windows local-preview scripts/documentation; they do not change application or Azure infrastructure behavior. CI is re-running on those commits, but the PowerShell scripts have not been executed on a Windows workstation. CI evidence verifies disposable test infrastructure only—not a live Azure service, production database, real Entra tenant or security/legal approval.

### Hard evidence preventing production launch

- GitHub release [PR #1](https://github.com/BobbyLXwxtx/nexora-revenue-/pull/1) remains marked Draft and has no submitted reviews. The release branch is not merged to the default main branch. GitHub reports `main` has branch protection disabled; require reviewed changes and green CI before merging.
- The repository is public. No production credentials are committed, but the owner must decide whether internal business source code should remain public.
- No Azure subscription, Microsoft Entra tenant, resource group, operational PostgreSQL server, ACR image, private network, DNS, public HTTPS/WAF endpoint or production identity assignments are configured.
- The checked-in Azure example parameters intentionally disable resource creation, the cycle identity, the cycle job and GitHub webhook ingress.
- There is no production deployment workflow, approved GitHub environment, federated Azure deployment identity, immutable production release artifact, or verified rollback deployment.
- CRM, Twilio, Outlook and GitHub event integrations remain disabled or unconfigured. The dashboard CRM API is expected to return HTTP 503 until CRM is deliberately configured.
- Backup/restore and incident response documents are procedures only. No production backup, restore drill, alert routing, on-call roster or incident commander exists.
- No recorded privacy/legal assessment, production security sign-off, QA sign-off, operational sign-off or business release authorization exists.

CI success proves the tested code works in disposable test infrastructure. It does not prove production deployment, real identity, business acceptance or legal authorization.

### What can safely be shown tonight

The Compose stack can serve a loopback-only development dashboard at http://127.0.0.1:8080. On Windows, `scripts/preview/Start-NexoraPreview.ps1` builds and starts it, checks `/healthz`, then opens the browser; `scripts/preview/Stop-NexoraPreview.ps1` stops it. See `docs/deployment/windows-local-preview.md`. It is not internet-facing. CRM, Entra sign-in, Twilio, Outlook and GitHub webhook paths remain disabled; real CRM metrics are unavailable. Treat this as an internal engineering preview, not a live business service.

## 2. Launch-readiness checklist

Status meanings: **PASS-CI** = verified in disposable CI; **CODE-ONLY** = implementation exists but no live environment; **BLOCKED** = essential prerequisite absent; **N/A** = deliberately outside the first-release scope.

### Product and user journeys

| Check | Status | Evidence / action |
|---|---|---|
| Internal-first, single-tenant product scope | PASS-DESIGN | NEXORA internal revenue engine is first; do not launch public self-service SaaS tonight |
| Dashboard navigation and four sections | PASS-CI / CODE-ONLY | Overview, CRM metrics, Engineering and Governance; no real-user acceptance session |
| Staff sign-in | CODE-ONLY | MSAL authorization-code + PKCE exists; real tenant, SPA/API registrations, redirect URIs, scope, consent and browser sign-in test are absent |
| Staff account creation/password reset | N/A-INTERNAL | Use Entra-managed staff identities and its recovery process; no app-local account system |
| CRM lead capture | CODE-ONLY | Encrypted/idempotent intake and database schema exist; no production database, keys or live provider |
| CRM pipeline and assignment | CODE-ONLY | Staff API and aggregate metrics exist; production database and staff workflow are untested |
| Inbound AI receptionist | CODE-ONLY | Twilio signed inbound adapter and AI disclosure exist; no Twilio account, number, public endpoint or activation |
| Outlook follow-up | DRAFT-ONLY | Approved-template and consent-gated draft workflow exists; no tenant/mailbox/admin consent; no sending operation |
| Customer notifications | BLOCKED / NOT BUILT | No production notification delivery workflow |
| Analytics/conversion tracking | BLOCKED / PARTIAL | Engineering events exist; no validated product analytics or conversion funnel |
| Payments/subscriptions/invoicing | N/A-EXCLUDED | No payment provider, checkout, billing, refund or payment actions are in scope |
| Public customer onboarding | N/A-EXCLUDED | First release is internal; no customer self-registration or multi-tenant onboarding |
| Privacy/legal pages and notices | BLOCKED | No approved privacy notice, customer terms, service agreement, data-processing terms or public support contact packaged for a public launch |
| User acceptance testing | BLOCKED | No signed business-owner acceptance, trained pilot staff or completed end-to-end UAT |

### Quality and compatibility

| Check | Status | Evidence / action |
|---|---|---|
| Python lint and unit tests | PASS-CI application/infra baseline | Run #46334688687 passed baseline commit `b6c9a880d841bbb5669a7465608eb223cf71f470` |
| PostgreSQL 16 migrations and replay | PASS-CI application/infra baseline | All 18 migrations and replay passed in disposable CI; production DBA application outstanding |
| Service-role and negative ACL tests | PASS-CI application/infra baseline | CI identities only; production principals remain unconfigured |
| Dashboard reverse-proxy smoke | PASS-CI application/infra baseline | Local container and loopback port only; no Azure frontend is hosted |
| Real Entra login and API authorization | BLOCKED | No actual tenant/app/role assignment or real identity end-to-end test |
| CRM/Twilio/Outlook external sandbox tests | BLOCKED | External accounts and configuration absent |
| Browser end-to-end regression | BLOCKED | No Playwright/Cypress/Selenium journey suite or real-browser release evidence |
| Mobile/tablet/desktop acceptance | BLOCKED | Responsive layout exists; manual visual/device acceptance not recorded |
| Accessibility review | BLOCKED | No automated accessibility scan or keyboard/screen-reader acceptance evidence |
| Performance/load/soak tests | BLOCKED | No p95/p99 baseline, load profile, connection saturation test or soak run |
| Coverage/mutation testing | BLOCKED | No coverage threshold or mutation-test gate |

## 3. Missing features and launch dependencies

| Priority | Missing component | Why it matters | Exit requirement |
|---|---|---|---|
| P0 | Azure subscription and Entra tenant | No production control plane or staff identity authority | Owner-controlled subscription/tenant and separately approved cost envelope |
| P0 | Production PostgreSQL Flexible Server | CRM/control-plane data has nowhere to persist | Private server, Entra admin, backups/PITR, encryption, TLS, DNS and restore verification |
| P0 | Real DB principals and DBA grants | App roles are CI fixtures, not production identities | Map API ingress, CRM and scheduler identities to separate service roles; repeat ACL tests against real principals |
| P0 | Entra SPA/API registrations | Dashboard cannot authenticate production staff | Tenant-specific API/browser registrations, audience/scope, redirect URIs, app roles, admin consent and allowed client IDs |
| P0 | Secret/key management | CRM encryption and fingerprint keys are mandatory | Unique production keys in Key Vault, rotation/recovery plan; never use CI/sample values |
| P0 | Deployable API artifact and release pipeline | Code in Git is not a running service | Build/scan/push Dockerfile.api, use digest-pinned ACR image, deploy through approved pipeline and verify rollback artifact |
| P0 | TLS/domain/WAF/edge | Local Nginx is loopback-only; webhook has no public edge | Approved DNS/certificate, HTTPS, WAF/rate limiting, origin/network policy and firewall rules |
| P0 | Privacy/legal approval | CRM processes caller contact details and enquiry content | PIPA assessment, notice, purpose/consent, retention/deletion, access/correction, vendor/data-location review and counsel approval |
| P0 | Named operations ownership | No authorized incident/on-call/approver roster | Appoint primary/backup operations, security/privacy, incident commander, business owner and deployment approvers |
| P1 | Production observability | App Insights resource template does not itself make telemetry/alerts work | Wire telemetry, logs/traces/metrics, dashboards, alert rules and tested notification routes |
| P1 | Dependency-aware readiness checks | Current /healthz confirms the ASGI process responds, not PostgreSQL/Entra/CRM dependencies | Add separate readiness endpoint and configure deployment health checks |
| P1 | Backup/restore and DR | Runbook is planned, not executed | Approve RPO/RTO, enable backups/PITR, run isolated restore and document measured recovery |
| P1 | Security assurance | pip-audit does not cover every security layer | JS lock/audit, SAST, secret scan, container image scan, SBOM, DAST/API authorization tests, threat model and independent pen test |
| P1 | Product UAT | CI does not prove staff can complete business workflows | Business owner runs and signs end-to-end acceptance in secured staging |
| P1 | Consent/suppression operations | A draft does not prove recipient consent or suppression is correctly administered | Define consent capture, withdrawal, unsubscribe and suppression ownership before any sending feature |
| P2 | Public SaaS tenancy/onboarding | Deliberately outside the first release | Defer until internal pilot validates the workflow |
| P2 | Outbound AI calls/SMS/email | Deliberately excluded | New approved policy, consent controls, legal/telecom review and human authorization |
| P2 | Payments/billing | Deliberately excluded | Separate approved product scope; do not add hastily for this launch |

## 4. Critical bugs and code-level release gates

### Corrections made in the current audit branch

These code corrections passed full CI run #46334688687 on the application/infra baseline; they are not proof of live production configuration:

1. **API hosting/runtime mismatch.** The initial Azure template described a Python source runtime while the tested application is packaged by Dockerfile.api. The template has been changed to use an immutable ACR custom-container reference, managed-identity ACR pull and port 8000. A real image digest, ACR and deployment are still absent.
2. **Unrelated-policy binding in event normalization.** The normalizer previously selected the latest activation globally. It now scopes normalization to the dedicated engineering_policy artifact key NEXORA-ENGINEERING-EXECUTION; the database trigger enforces the same binding. The artifact must still be registered and independently activated in the live database.
3. **Superseded execution policy.** The persistent execution gateway previously checked whether an approved version had ever been activated and not expired. It now rejects an approval bound to a superseded policy version; a regression test has been added.
4. **Duplicate Azure parameter key.** The example parameter JSON contained a duplicate CA-path key. It has been removed; Bicep CI now rejects duplicate JSON object keys.
5. **Default-deny cloud ingress.** The Azure App Service and SCM/Kudu access restrictions now default to deny all inbound requests; no WAF/Front Door allow rule is configured. This prevents accidental public exposure but also means the API remains unreachable until an approved private/WAF ingress rule is added.
6. **Private Key Vault.** The Bicep baseline now disables Key Vault public network access and sets network ACLs to deny by default. A private endpoint, private DNS and approved workload network path are still absent.
7. **Delegated Entra scope.** CRM API token validation requires the exact delegated `access_as_user` scope in the `scp` claim in addition to signature, issuer, audience, tenant, expiry, authorized client and known app roles. CRM startup requires the exact `NEXORA_ENTRA_CRM_API_SCOPE` URI. These controls and tests passed CI run #46334688687.

### Remaining release-critical issues

| Severity | Issue | Required action |
|---|---|---|
| Critical | No production environment or database | Provision only after spending, privacy, security and deployment authorization; configure private networking, Entra database auth, backups and real DB principals |
| Critical | No container image or delivery pipeline | Build from reviewed commit, scan, push to ACR, pin digest, deploy with OIDC/federated identity and test rollback |
| Critical | Entra authentication cannot be exercised against a real tenant | Register SPA/API, configure exact scopes/roles/redirects, run real sign-in/logout/token-expiry/forbidden-role tests |
| Critical | CRM API production configuration is incomplete | CRM startup requires NEXORA_CRM_API_DATABASE_URL, tenant/API IDs, allowed client IDs, AES key and HMAC key. The current Bicep does not configure production CRM DB access or keys; CRM remains disabled |
| Critical | No public ingress controls | Do not publish the app or GitHub webhook before TLS, WAF, origin/network policy, rate limits and request limits are deployed and tested |
| High | Health endpoint is process-only | Add a dependency-aware readiness check; do not expose secrets or detailed internals |
| High | Telemetry and alerts are not wired | Connect application telemetry and exercise alert delivery |
| High | Browser/API end-to-end tests missing | Test real login, protected CRM aggregates, forbidden access, token expiry and error states |
| High | Third-party build assurance incomplete | Add JavaScript lockfile/audit, container scan, SBOM/provenance and SAST/secret scanning |
| High | Backup/restore and rollback not demonstrated | Execute restore drill and verify app rollback plus forward-only migration recovery |

The only persistent execution adapter is a deterministic mock. Real external action adapters do not exist. Do not describe the engineering swarm as a production autonomous coding/merge/deployment fleet.

## 5. Security and performance checks

### Controls present in code / prior CI evidence

- Entra JWT validation code checks signature, issuer, audience, tenant, expiry, allowed client application IDs, the required delegated access_as_user scope and known roles. The latest scope hardening passed CI run #46334688687.
- Browser authentication uses MSAL authorization-code + PKCE with session-scoped storage; real app registration/login remain unconfigured.
- Twilio inbound webhook validates Twilio signatures and discloses AI use; outbound telephony and call recording remain disabled.
- GitHub webhook validates HMAC-SHA256 over the exact raw body, allowlists repository/events/actions, limits payload size, stores sanitized metadata and deduplicates by delivery ID and body hash.
- PostgreSQL service roles and negative tests restrict CRM, Outlook draft, event ingress and decision-runtime scopes.
- Governance, approval, event, receipt and audit records use append-only controls; the audit chain is hash-linked.
- Python dependency audit passed on application/infra CI run #46334688687.

### Security checks still required

- [ ] Real Entra login/logout, token expiry, wrong-tenant, wrong-client and forbidden-role tests.
- [ ] Real PostgreSQL identity mapping for each service; confirm no shared admin account, superuser or cross-role membership.
- [ ] Validate Key Vault RBAC/network access and secret rotation; provision CRM AES/HMAC keys and test synthetic encryption recovery.
- [ ] TLS, certificate, DNS, WAF, firewall, private DNS and allowed egress tests from each workload.
- [ ] CORS/CSRF/session/storage review against the production browser origin.
- [ ] Verify no sensitive information in logs, traces, exceptions, audit payloads or GitHub receipts.
- [ ] JavaScript dependency lock/audit, container scan, SAST, secret scanning, SBOM/provenance and DAST/API authorization tests.
- [ ] Authenticated API negative tests, rate limits, injection/validation tests and independent penetration test.
- [ ] Retention/deletion/access/correction workflows and audit immutability reviewed with privacy counsel.
- [ ] Incident/breach tabletop with appointed contacts.

### Performance and resilience checks still required

- [ ] Define pilot concurrency, calls/minute, CRM leads/day and retention/data growth.
- [ ] Run 1x, 2x and peak load profiles; record p50/p95/p99, throughput and error rate.
- [ ] Load-test authenticated CRM list/metrics and database writes with synthetic data.
- [ ] Test PostgreSQL connection exhaustion, slow queries, locks, pool limits and reconnect behavior.
- [ ] Test overlapping scheduler invocations, job timeout, crash-before-ack, duplicate webhook, retry and database outage.
- [ ] Run a 24-hour staging soak and inspect memory, CPU, connections and queue trends.
- [ ] Validate backup/restore, rollback and recovery time before accepting an SLO.

CDN/caching and autoscaling are not automatic requirements for a low-volume staff pilot. They should follow measured traffic and an approved hosting design. Do not cache authenticated CRM data in a public CDN.

## 6. Deployment procedure — after blockers are closed

**No command in this section has been executed against Azure.** Resource creation requires an approved subscription, written cost envelope, data-location review and explicit deployment approval.

### Stage A — freeze and release approval

1. Freeze feature work. Record the exact release SHA; build from that immutable revision only.
2. Complete PR #1 review; remove Draft only after review; obtain explicit business, QA, security, privacy and operations sign-offs.
3. Protect main with required CI checks, human reviews and restricted release permissions.
4. Confirm repository visibility and ensure no credentials or personal data exist in Git history.
5. Generate release notes, SBOM, container digests, migration checksum manifest and rollback image record.

### Stage B — production foundation

1. Obtain an owner-controlled Azure subscription and Entra tenant.
2. Approve resource group, cost estimate and region; assess storage, backups, telemetry, support access and subprocessors. Canada Central is a candidate, not an Alberta-only data-residency guarantee.
3. Create VNet/subnets, private DNS, egress policy, ACR and Azure Database for PostgreSQL Flexible Server with Entra authentication, TLS and private access.
4. Create an Entra administrator and separate non-admin managed identities/principals for API ingress, CRM and scheduler/decision runtime.
5. Apply migrations 0001–0018 and the DBA role bootstrap using the appointed DBA. Bind each production principal only to its intended service role; rerun negative ACL tests.
6. Configure encrypted backups/PITR, retention, backup-access separation, monitoring and restore target.

### Stage C — build and deploy

1. Build API and scheduler images from the reviewed commit. Scan both, create SBOMs, push to ACR and record immutable digests.
2. Run Bicep build and ARM what-if with environment-specific parameters. Review every create/update/delete and cost impact.
3. Deploy the API custom container with only minimum approved identities/settings.
4. Apply database migrations using the DBA deployment identity; run schema, role, runtime identity and authenticated API smoke tests.
5. Configure SPA/API registrations, exact redirect URIs, delegated scopes, app roles, allowed client IDs and admin consent; verify real staff login.
6. Store secrets/keys in Key Vault and bind them using managed identity. Generate unique CRM AES-256 and HMAC fingerprint keys; document rotation/recovery.
7. Put the API behind approved HTTPS ingress. Keep GitHub webhook disabled until WAF/edge and the PostgreSQL event-ingress identity are verified.
8. Keep Twilio and Outlook disabled until account, sandbox, privacy, consent and operational gates are signed.

### Stage D — smoke test and controlled pilot

Use synthetic records first:

- Entra login/logout and forbidden-role denial.
- Dashboard and same-origin API health/readiness.
- CRM metrics, lead intake, dedupe, staff review/assignment/status and audit event.
- Encryption round-trip using synthetic fixtures only.
- Database permission isolation and audit-chain verification.
- Inbound Twilio sandbox, only if separately enabled; no outbound sales calls.
- Outlook draft generation with an approved test template and consent fixture; do not send.
- Webhook HMAC tampering/replay and policy-normalization tests, only if separately enabled.
- Backup/restore, alert delivery, rollback and retention checks.

Release to a small internal staff pilot first: one business unit/location, one approved enquiry channel, human review of follow-up drafts, no autonomous commitments, no outbound AI solicitation and no payments. Expand only after business acceptance.

### Stage E — rollback

- Stop or drain ingress first; disable affected integration if identity, privacy, audit or data integrity is in doubt.
- Roll back the application to the last known-good immutable image and verify identity/configuration compatibility.
- Do not blindly roll back append-only/immutable database migrations. Prefer a reviewed forward fix. Restore backup only for confirmed corruption or unrecoverable loss under DBA and incident-commander approval.
- Reconcile uncertain external operations before retries; a timeout does not prove that the operation did not happen.
- Re-run authentication, authorization, audit, database, health and core-journey smoke tests before reopening access.

## 7. Post-launch monitoring and incident response

### Monitoring cadence

| Window | Cadence | Required review |
|---|---|---|
| First hour | Every 5 minutes | API health, 4xx/5xx, latency, login failures, DB connections, CRM write errors, scheduler/webhook failures, audit chain and alerts |
| Next 4 hours | Every 15 minutes | Same metrics plus queue age, duplicate/replay counts, CPU/memory, storage and staff-reported issues |
| Next 24 hours | Hourly | Trends, data integrity, backups, security events, slow queries, retry backlog and capacity |
| First week | Daily | Adoption, admin-effort metrics, retention, alerts, backup jobs, identity review and defect triage |

### Minimum dashboards and alerts

- API availability/readiness by endpoint, request rate, 4xx/5xx and p50/p95/p99 latency.
- PostgreSQL CPU/storage/connections, locks, slow queries, failed connections and backup status.
- Entra login success/failure, invalid token, forbidden role and unexpected client application.
- CRM lead capture/dedupe/error counts, queue age, unassigned review tasks and staff workflow latency.
- Inbound voice request failures/signature failures, if Twilio is enabled.
- Email draft errors, consent/suppression rejections and Graph throttling, if Outlook is enabled.
- GitHub webhook signature failures/replays and pending receipt age, if webhook ingress is enabled.
- Scheduler success/duration/failures, missed intervals, lock contention and pending event age.
- Audit-chain verification failures, unexpected service-role changes, secrets/identity events and suspicious access.

Agree alert thresholds during staging using measured baselines. Alert immediately on data exposure, unauthorized action, audit-integrity failure, credential compromise, database corruption or persistent loss of authentication. Alert on sustained 5xx/latency/connection saturation and missed scheduled jobs.

### Incident severity

| Severity | Examples | Response |
|---|---|---|
| P0 Critical | Personal-data breach, credential compromise, unauthorized customer action, audit tampering, confirmed data corruption | Immediate containment; disable affected integration; preserve evidence; notify appointed incident/security/privacy/legal leads |
| P1 High | Core intake/CRM unavailable, authentication/authorization failure, repeated database failure, backup failure | Begin within 1 hour; stop pilot expansion |
| P2 Medium | Degraded non-critical feature, elevated latency, isolated draft/sandbox failure | Begin within 4 hours; assign workaround/owner |
| P3 Low | Cosmetic issue or non-critical documentation/usability defect | Next sprint |

Before activation, name primary/backup contacts for incident commander, security, privacy/legal, operations/on-call, business owner and communications. The repository has a runbook template, not appointed contacts.

## 8. Prioritized action plan

| Order | Priority | Action | Owner/approval | Exit criterion |
|---:|---|---|---|---|
| 1 | P0 | Keep production blocked; maintain staff-only local preview boundary | CEO/business owner | No-go recorded until remaining gates close |
| 2 | P0 | Review PR #1, complete independent code review, remove Draft, merge reviewed commit to protected main | Engineering reviewer + repository owner | Reviewed merge on main; required checks green |
| 3 | P0 | Provision Azure subscription, Entra tenant, resource group, network, ACR, private PostgreSQL and approved cost envelope | Owner + Azure admin + finance | Approved architecture, cost and resource inventory |
| 4 | P0 | Deploy API image, apply migrations/DBA grants, bind distinct production identities | DevOps + appointed DBA | Real identities pass positive/negative ACL tests; TLS DB connection works |
| 5 | P0 | Configure Entra SPA/API, Key Vault, CRM DB settings and encryption/fingerprint keys | Identity/security owner | Real login, authorization, key rotation/recovery and CRM smoke tests pass |
| 6 | P0 | Complete Alberta privacy/legal review and launch notices/agreements | Privacy/legal counsel + business owner | Signed privacy/data-flow/retention/consent assessment |
| 7 | P0 | Deploy HTTPS/WAF edge, DNS, firewall, rate limits and TLS validation | Security + DevOps | External ingress tests pass; no public API bypass |
| 8 | P1 | Wire telemetry/alerts, readiness checks, on-call and incident response | SRE/operations | Alert drills pass and real contacts are reachable |
| 9 | P1 | Run browser/API E2E, regression, load, soak, security and restore/rollback drills | QA + security + DBA + operations | Signed test evidence, risk acceptance and recovery results |
| 10 | P1 | Run small internal staff pilot with human-reviewed follow-up | Product/business owner | Pilot acceptance criteria met; zero unauthorized actions |
| 11 | P2 | Revisit customer-facing SaaS, multi-tenancy, public onboarding and payments | Product/board | Separate approved roadmap |
| 12 | P2 | Revisit outbound messaging/AI solicitation | Legal/compliance + business owner | New policy, consent/suppression, regulatory and human-approval gates |

## 9. Go/no-go sign-off

Production go-live requires all P0 items closed and explicit independent sign-off:

- [ ] Product/business owner
- [ ] Engineering/architecture
- [ ] QA
- [ ] Security
- [ ] Privacy/legal/compliance
- [ ] DBA/data owner
- [ ] Operations/on-call
- [ ] Deployment authority

Do not mark a box complete because a design or code path exists. Attach the actual environment, test run, approval record, owner and timestamp as evidence.

## 10. Regulatory and platform references

Planning references, not legal advice:

- [OIPC Alberta — PIPA privacy breach reporting](https://oipc.ab.ca/breach-notification/). A private-sector organization must notify the Commissioner without unreasonable delay where a reasonable person would consider there to be a real risk of significant harm.
- [CRTC — CASL FAQs](https://crtc.gc.ca/eng/com500/faq500.htm). Commercial electronic messages require consent, sender identification and an unsubscribe mechanism; outbound email/SMS must remain disabled until a reviewed compliance workflow exists.
- [Microsoft — Azure Container Apps Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs). Scheduled jobs use five-field cron expressions evaluated in UTC.
- [Microsoft — PostgreSQL Entra authentication](https://learn.microsoft.com/en-us/azure/postgresql/security/security-entra-configure). An active Azure subscription and appointed Entra administrator are prerequisites; that administrator has elevated database permissions.
- [Microsoft — App Service Linux/Python deployments](https://learn.microsoft.com/en-us/azure/app-service/configure-language-python). The App Service deployment method must match the selected source/package or custom-container model.
