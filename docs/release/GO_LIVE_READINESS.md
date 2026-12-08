# NEXORA COMMAND — executive go-live readiness register

**Status: NOT APPROVED FOR PRODUCTION.** This is a release-preparation register, not a declaration that the business or platform is live.

Last reviewed: 2026-11-29  
Target jurisdiction: Alberta, Canada  
Initial use: NEXORA internal revenue operations  
Hosting decision: Azure, not provisioned  
CRM: internal PostgreSQL CRM  
Voice: Twilio inbound only  
Email: Microsoft 365 draft-only  
Payments: excluded

## Executive summary

The repository has a tested software foundation, CRM and integration adapters, immutable-governance controls, an interactive dashboard, and a local Nginx reverse-proxy container stack. The release branch now includes deterministic decision scoring, safe assumptions, replay-safe PostgreSQL ledgers, signed GitHub receipt ingestion, policy-gated review-task normalization, Entra delegated-scope validation, deny-by-default cloud network templates and a one-shot scheduler CLI. CI run #46334378644 passed on the release head at the time of verification: Ruff, dependency audit, Bicep compilation, all 18 PostgreSQL migrations, role bootstrap, unit/database integration tests, migration replay and proxy smoke. This is disposable CI—not a live Azure host or 24/7 runtime.

The platform is **not production-ready** because no Azure subscription, Entra tenant, operational database, approved identity assignments, production secret store, public TLS/WAF endpoint, live GitHub webhook, 15-minute host schedule or runtime worker pool exists. The browser sign-in client and Azure job template are code-only and configuration-disabled. Privacy/legal review, backup/restore evidence, penetration testing, production monitoring, and a signed release approval are outstanding.

## Readiness register

| Gate | Current state | Evidence / required close-out |
|---|---|---|
| Source control and CI | PASS — development baseline | CI run #46334378644 passed on the then-current release-readiness branch: Ruff, strict Python dependency audit, Bicep compilation and disabled parameters, PostgreSQL migrations and role checks, persistent decision/receipt normalizer tests, migration replay and reverse-proxy container smoke. Branch protection and required human reviewers still need owner configuration |
| Python and database tests | PASS — ephemeral CI only | PostgreSQL 16 migrations, replay, privilege and integration tests |
| Local reverse proxy | PASS — container smoke test | Loopback-only Nginx + API stack; not internet-facing |
| Governance and audit | PARTIAL | Immutable policies, approval/authority structures and hash-chained audit code exist; production authority issuance, owner separation and external immutable audit retention are not provisioned |
| Decision authority | PARTIAL — code verified in CI | Deterministic confidence/risk engine, action thresholds, distinct five-role consensus, safe assumptions and append-only ledger passed CI; reviewer identities are synthetic in CI and live trusted authority registration remains pending |
| Engineering backlog controls | PARTIAL — code verified in CI | Finite work-item states, deduplicated priority queue, replay-safe persistence and role-separated terminal state control passed CI; human approver group remains unassigned and cannot be used yet |
| Continuous operation | PARTIAL — opt-in Azure job template, no host | Durable PostgreSQL event inbox, de-duplication, single-runner advisory lease, append-only acknowledgements, policy-gated receipt normalization and one-shot CLI passed CI. Bicep defines a 15-minute UTC Container Apps Job and a staged user-assigned identity; no Azure resources, scheduler, ACR image, private network or runtime are provisioned |
| External engineering events | PARTIAL — signed ingress code, disabled | HMAC-SHA256 GitHub receiver, repository/event allowlists, sanitized append-only receipts, body-hash replay protection, separate ingress role and active-policy-gated review-only backlog normalization passed CI. No HTTPS/WAF edge, webhook secret, live GitHub hook or Azure identity mapping exists |\n| Autonomous agent workforce | BLOCKED | Agent role architecture is documented; no persistent 50+ agent runtime or department worker pool is running |
| Browser authentication | PARTIAL — code implemented, disabled | MSAL Browser authorization-code + PKCE client, sessionStorage cache, same-origin bearer API call and runtime config template added; still require tenant, SPA/API app registrations, exact redirect URIs, delegated scope, app roles, admin consent and real sign-in tests |
| Production CRM database | BLOCKED | Provision only after approval; apply migrations; DBA-owned schema; distinct service principals; validate actual grants and restore |
| Key management | BLOCKED | Generate unique production encryption/fingerprint keys, store in Key Vault, document versioned rotation and recovery |
| Azure hosting/network | BLOCKED | Subscription and tenant absent; approved architecture, region/data-flow assessment, private ingress/egress and cost approval required |
| TLS/domain | BLOCKED | Domain ownership, DNS, certificates, TLS policy, HSTS and external security verification |
| Twilio inbound | BLOCKED / disabled | Account and number, signed webhook sandbox, exact canonical HTTPS URLs, caller notice, privacy/telecom review, operational approval |
| Outlook drafts | BLOCKED / disabled | Entra app, admin consent limited to Mail.ReadWrite, mailbox restriction, approved templates, consent/suppression administration, synthetic mailbox tests |
| Privacy and legal | BLOCKED | Alberta PIPA assessment, CASL workflow review, privacy notice, retention/deletion schedule, access/correction process, processor/data residency review and counsel approval |
| Security assurance | BLOCKED | Threat model, SAST/dependency/container scans, independent penetration test, remediation of critical/high findings, secret scanning |
| Operations | BLOCKED | Named on-call owner, monitoring/alerts, incident and breach procedures, support process, backup/restore drill, business continuity and rollback test |
| Data governance | BLOCKED | Approved data inventory/classification, owners, provenance, access recertification, retention schedule and deletion workflow |
| Pilot authorization | BLOCKED | Written pilot scope, participant, success criteria, staff training, consent handling, support and stop conditions |
| Release approval | BLOCKED | Independent approvals from business owner, security, privacy/compliance, operations and deployment authority |

## Mandatory release sequence

1. **Identity foundation:** create the Entra tenant and app registrations through the approved Microsoft administration process. Register separate API and browser clients. Implement MSAL browser sign-in with authorization code + PKCE. Do not place a client secret in browser code. Verify token audience, issuer, tenant, authorized party, app roles, logout, token expiry and denied access.
2. **Environment foundation:** obtain written spending authorization, establish subscription/resource group, approve Azure region and service data-flow assessment, and review the exact cost estimate before provisioning.
3. **Data foundation:** provision PostgreSQL with private network access, apply migrations and DBA role bootstrap, create separate runtime login identities, validate negative privileges, configure backups and perform a restore drill.
4. **Key foundation:** place unique encryption and fingerprint keys in Key Vault using managed identity and least-privilege RBAC. Define key versions, rotation, backup/recovery and re-encryption migration before real personal data is stored.
5. **Application foundation:** wire browser sign-in, authenticated same-origin API calls, logout, error handling, monitoring and production configuration. Confirm no API is enabled by default in unapproved environments.
6. **Integration sandbox:** test inbound Twilio using a controlled test number and synthetic callers only after a separate sandbox approval. Test Outlook draft creation in an internal test mailbox only after consent, app permission and mailbox restrictions are independently verified. No send permission.
7. **Assurance:** complete privacy/legal review, threat model, vulnerability scans, independent penetration testing, backup restore, rate-limit/load tests, alert tests, incident simulation and operational runbook review.
8. **Pilot:** issue a written, bounded internal pilot authorization specifying data, users, integrations, hours, owner, success criteria, support, stop conditions and rollback.
9. **Production:** a separate explicit executive release decision must approve the exact commit SHA, image digests, environment, cost estimate, data flows, enabled integrations, rollback plan and responsible operators.

## Immutable launch constraints

- No outbound AI solicitation, SMS, automated marketing, or autonomous commitments.
- Outlook is draft-only; Mail.Send is not authorized or implemented.
- Inbound voice only; no call recording by default.
- No payments, billing, bank actions, payroll, or financial execution.
- No unapproved policy, template, pricing, legal wording or process changes.
- Human review is required for consequential customer communications and commitments.
- Missing, expired, conflicting, unverifiable or unapproved gates fail closed.
- No production customer or personal data in test fixtures or CI.

## Release evidence to archive

For each release, retain the commit SHA, CI run, migration checksums, image digests, dependency/SBOM reports, security findings and dispositions, approval IDs, environment configuration fingerprint (never secrets), backup/restore evidence, test results, change record, deployment record, smoke test, rollback test and post-release review.

## Decision

**Current decision: HOLD — development/release-candidate preparation only.** The decision engine and 15-minute cycle code are not evidence of a running 24/7 agent swarm. No resource provisioning, live integrations, customer data migration, external outreach, or production deployment is approved by this document.
