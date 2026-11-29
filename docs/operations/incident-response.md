# NEXORA incident response runbook

Status: pre-production template; contacts and duty assignments must be formally appointed before activation.

## Incident priorities
- **P0 Critical:** suspected personal-data exfiltration, credential compromise, unauthorized customer communication/action, governance/audit tampering, or platform compromise.
- **P1 High:** production outage affecting intake or CRM, confirmed data corruption, failed audit integrity, or repeated authentication/authorization bypass attempts.
- **P2 Medium:** degraded non-critical service, isolated integration failure, failed scheduled backup, or elevated error rate without evidence of compromise.
- **P3 Low:** cosmetic issue, isolated non-sensitive defect, or documentation gap.

## First response
1. Any operator who detects a suspected incident records the time, system, observed facts and evidence source. Do not speculate or delete evidence.
2. Notify the formally appointed incident commander and security/privacy leads through the approved private channel. The names and contact methods must be populated before go-live.
3. Preserve logs, relevant audit-chain data, deployment identifiers, timestamps and affected resource identifiers. Restrict access to evidence.
4. If there is a credible risk of unauthorized access or action, disable the affected integration or isolate the workload. Emergency suspension may stop execution; it must not rewrite policy history or erase audit evidence.
5. Revoke or rotate compromised credentials through the approved identity/secret-management process. Do not paste credentials into tickets or chat.
6. Determine affected data categories, individuals, systems, time window, recipients/processors and whether confidentiality, integrity or availability was affected.
7. Engage privacy/legal counsel to assess notification obligations and timelines. Do not make unilateral legal conclusions or notify customers/regulators without the authorized process.
8. Recover only from verified clean artifacts and backups. Validate migrations, service identities, policy versions, audit integrity and access controls before restoring traffic.
9. Obtain independent approval before re-enabling an integration or resuming production actions.

## Evidence and communications
- Keep a timestamped incident timeline and decision log.
- Preserve original logs and cryptographic hashes; do not edit source evidence.
- Record containment, credential revocation, affected resources, data scope, recovery validation and approvals.
- External statements are issued only by the appointed spokesperson after legal/privacy review.
- Do not expose personal information in incident channels or public issue trackers.

## Recovery and closure
- Verify service health, authentication, authorization, least-privilege identities, audit append/verification, backup consistency and idempotency.
- Reconcile uncertain external operations before retrying. Never assume a timeout means an action failed.
- Document root cause, contributing factors, corrective actions, owners and due dates.
- Add regression tests and update the threat model/runbooks through versioned change control.
- Close only after incident commander and security/privacy owners approve.

## Required before launch
Appoint primary and backup incident commanders, security lead, privacy lead, legal escalation contact, communications owner and technical on-call. Define contact methods, coverage hours, severity SLAs, evidence retention, breach assessment workflow, cyber-insurance/counsel arrangements if applicable, and tabletop exercise schedule. These roles are not currently established by repository code.
