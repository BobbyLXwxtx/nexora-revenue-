# NEXORA Lean MVP Build Baseline

- Status: Accepted internal build baseline
- Date: 2026-12-06
- Scope: Internal-first NEXORA revenue operations MVP
- Hosting target: Azure, not provisioned
- Jurisdiction: Alberta, Canada
- Product scope: Internal operations first
- Architecture: Python modular monolith + PostgreSQL + one authenticated API + one lightweight dashboard
- Cost rule: Local-first; no paid infrastructure until separately approved

## 1. Product outcome

Deliver one complete, auditable internal workflow:

Lead intake → qualification → funding assessment → human review/approval → customer delivery → invoice tracking → monitoring renewal opportunity.

The MVP is not an autonomous company simulator. It is a governed revenue-delivery system. Revenue services are delivered manually with software assistance until demand and repeatability are demonstrated.

## 2. Frozen architecture

### Runtime components

1. **Application** — one Python ASGI modular monolith.
2. **Control plane** — one deterministic workflow/state machine, policy checks, approval gates, idempotency, and audit trail.
3. **PostgreSQL** — one database, one migration stream, scoped service roles.
4. **Internal CRM** — lead, organization, contact-permission evidence, task, status, and event history.
5. **Dashboard** — one internal dashboard using the authenticated same-origin API.
6. **Adapters** — inbound voice and Outlook draft-only, disabled until their activation gates are satisfied.

### Logical work roles

Use six logical responsibilities, not six independently deployed agents:
- CEO Orchestrator: prioritization, routing, escalation.
- Research: funding and procurement source verification.
- Revenue: offers, lead qualification, pipeline.
- Delivery: assessment/report production and customer handoff.
- Technical: application, integrations, QA and operations.
- Finance & Risk: costs, controls, reporting and approval checks.

Initially these are code/workflow responsibilities and human-owned tasks. Do not build multi-agent collaboration, agent-to-agent messaging, autonomous negotiation, or self-directed execution.

### Technology baseline

- Python 3.12+, existing project packaging and Ruff/Pytest.
- PostgreSQL 16.
- Existing ASGI application and same-origin Nginx proxy.
- Azure remains a future hosting target. Keep infrastructure-as-code deployment disabled by default.
- Keep current CRM, Twilio inbound, and Microsoft Graph draft-only adapters disabled until separately approved.
- No payment API or payment execution in this MVP.

## 3. Existing repository audit

Audited default branch `main` at tree SHA `e113f1648538d072021f33e0bef60fb63be58e25` on 2026-12-06. Inventory: 93 files across 24 directories.

### Reuse — keep

- `control_plane/`: deterministic workflow, policy, audit, persistence and PostgreSQL execution foundation.
- `integrations/crm/`: internal CRM service, identity boundary, ASGI and PostgreSQL repository.
- `database/migrations/` and `database/roles/`: ordered schema and least-privilege role model.
- `apps/dashboard/` and `compose.proxy.yaml`: existing internal dashboard and local reverse proxy.
- `tests/` and `.github/workflows/ci.yml`: existing automated checks and PostgreSQL CI service.
- `integrations/application.py`: single ASGI entry point.
- `pyproject.toml`, `Dockerfile.api`, and `deploy/proxy/`: existing build/runtime foundation.

### Keep but defer activation

- `integrations/twilio/`: inbound voice only; disabled until provider, privacy, security, webhook and activation gates pass.
- `integrations/microsoft365/`: draft-only Outlook integration; disabled until Entra, mailbox scope, template and consent gates pass.
- `infrastructure/azure/`: retain as a future deployment baseline; no subscription or resources assumed.
- Dashboard engineering/governance views: retain only if they expose real, useful operating status; no fabricated metrics.

### Simplify next

- Keep one source of truth for architecture and activation requirements. Cross-link short runbooks rather than repeating policy prose.
- Treat agents as logical roles, not a separate service, runtime, database, queue, or deployment per role.
- Keep one workflow engine and one task queue. Do not add Temporal, Kafka, OPA, vector databases, or another orchestration framework without a proven requirement.
- Avoid duplicate domain logic across integration adapters; CRM owns lead state, the control plane owns workflow state, adapters only translate provider requests/responses.
- Build revenue-delivery features before expanding dashboard views or integration breadth.

### Do not delete yet

No source files or migrations are deleted in this pass. The repository has no verified usage graph or local test run in this audit. In particular, do not squash or rewrite the 15 ordered SQL migrations, remove security tests, or merge adapters until dependency and migration-history checks prove it safe.

## 4. P0 delivery sequence

1. **Baseline integrity:** run Ruff, unit tests, PostgreSQL migrations, privilege tests, and proxy smoke tests from a clean environment.
2. **CRM workflow:** verify intake, idempotency, provenance, permission status, triage, task assignment and status transitions.
3. **Assessment delivery:** implement the repeatable assessment case record, source evidence, eligibility checklist, reviewer sign-off, report output and delivery status.
4. **Revenue tracking:** connect approved offers to CRM pipeline and invoice-status tracking. Do not process payments.
5. **Operating dashboard:** show only verified counts, aging, work queue, delivery status and operating cost; unknown values stay unknown.
6. **Security/activation review:** verify real identity, database principals, encryption/key management, audit durability, backups, retention and access boundaries before enabling any live integration.

## 5. P1 — only after P0 is used

- Funding and procurement monitoring automation.
- Monthly customer reporting and renewal workflow.
- Customer portal if recurring customers require it.
- Inbound voice after the AgentPhone/Twilio path is tested end-to-end and separately authorized.
- Azure staging/prod plan after written cost, data-location and deployment approvals.

## 6. Explicitly out of scope

- Multi-agent swarm, agent marketplace, agent memory mesh or autonomous board.
- Microservices, Kubernetes, event streaming, distributed orchestration.
- Autonomous outbound calls, cold email, SMS or unapproved customer contact.
- Payment capture, money movement, payroll, tax filing or financing applications.
- Autonomous legal/compliance decisions or grant/tender submissions.
- Production deployment, Azure provisioning, paid service activation or public launch.

## 7. Release gates

A passing test suite is not production approval. No external action is enabled by default. Live activation requires, in order: requirements and design review → automated tests → security review → privacy/compliance review → authorized sandbox test → operating-readiness review → explicit activation approval. Spending and deployment require separate explicit approval.

## 8. Audit limits and known documentation debt

This was a GitHub source/tree and selected-file audit, not a local execution of the test suite. CI configuration defines Ruff, migration, PostgreSQL integration, idempotent replay and proxy smoke tests, but the current run result was not established here.

The existing governance documentation contains statements that describe an in-memory reference implementation and absent persistence/identity components, while the repository also contains PostgreSQL persistence, scoped database roles, CRM identity modules and integration tests. Reconcile these descriptions against actual runtime wiring before treating any control as production-enforced.

ADR-0002 also contains a stale statement that the repository has no HTTP server or CRM schema; the current tree contains ASGI adapters and CRM/database migrations. Update that ADR when its current status and implementation history have been verified.

## 9. Definition of done

The MVP is ready for an internal controlled pilot only when the complete lead-to-assessment workflow works against a clean PostgreSQL database, every state change is auditable, role and approval boundaries are tested, customer evidence is traceable, delivery can be completed manually, and dashboard figures reconcile to source records. Production readiness remains a separate decision.
