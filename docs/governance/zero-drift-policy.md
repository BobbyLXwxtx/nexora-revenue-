# NEXORA Zero-Drift Governance

**Status:** governing design and partially implemented control plane. CI verifies the code against disposable PostgreSQL; no live NEXORA runtime or production database exists.

## Authority hierarchy

Board → Corporate Policy → Business Rules → SOPs → Playbooks → Workflows → Agents → Tools → Data.

Lower layers cannot override higher layers. Every controlled artifact must be versioned, approved, effective-dated, status-tracked and integrity-checked before use. Approved versions are immutable. Changes require a new version, documented amendment, independent authorized approval and a defined effective date.

## Execution boundary

Request → Policy Engine → Workflow Engine → Handler → Validation → Approval → Action → Audit.

Agents retrieve, validate, execute, escalate and audit approved business logic. They do not create policy, strategy, facts, prices, offers, legal clauses, business commitments or approval authority. They cannot execute directly, skip workflow states, approve their own requests or grant themselves access.

Missing, conflicting, expired, revoked, untrusted or unverifiable evidence fails closed. An agent may create evidence work and continue unrelated safe work; it may not fill a mandatory gate with an assumption.

## Trusted information

Operational facts require source, owner, classification, trust level and verification timestamp. Production retrieval is restricted to approved internal sources. A model's self-reported confidence, agreement, or assertion that a gate passed is not evidence.

Controlled outputs carry source_found, source_id, confidence and approved provenance. When approved evidence is absent, the system creates an evidence task or escalates rather than inventing information.

## Autonomous decision authority

The engineering decision engine computes deterministic confidence, risk, priority and routing from structured evidence. Confidence and consensus are routing signals, never authority.

Confidence:
- source reliability 30%;
- evidence completeness 25%;
- historical similarity 20%;
- validation success 15%;
- independent reviewer agreement 10%.

Risk:
- security 25%;
- financial 20%;
- operational 20%;
- customer impact 15%;
- compliance 10%;
- reputational 10%.

The implementation applies the recorded confidence deductions and exposure additions described in [the Autonomous Decision Authority Framework](../engineering/autonomous-decision-framework.md). It clamps scores to 0–100 and records exact policy version and artifact SHA-256.

Mandatory policy, architecture, security, compliance, budget and data gates are matched to the exact artifact digest and policy version. The persistent execution gateway rejects approvals bound to superseded policy versions even when those older versions have not expired. Failed policy/security/compliance gates stop and escalate; other failed gates reject; missing gates create work and block execution.

Five independent reviewer roles are defined: architect, security, QA, risk and compliance. Votes must come from distinct principals, must not include the requester, and must refer to the same policy version and artifact digest. The current code validates vote shape and distinctness. It does not yet connect reviewer IDs to a formally appointed live identity registry; those strings in CI are synthetic test principals, not real authority.

Action-specific rules are stricter than generic confidence bands:
- code generation requires confidence ≥90 and risk ≤25, followed by validation;
- code merge requires confidence ≥90, risk ≤25, branch-protection evidence and at least four of five independent votes;
- database migrations require confidence ≥97, risk ≤15 and rollback evidence; automatic application is limited to CI/development;
- production deployment requires confidence ≥95, risk ≤20, tests, rollback, branch protection, explicit release authorization and human approval;
- security/identity configuration, legal decisions, contract commitments, finance and payments require separate human authority;
- outbound email, calls and SMS remain blocked by NEXORA's current product scope.

The decision engine's `execute_allowed` field means only that its supplied evidence met the routing rule. A trusted execution adapter must independently revalidate identity, active policy, workflow state, current approval, budget, data and idempotency. No production adapter is connected.

## Assumption and missing-requirement protocol

The swarm may resolve low-impact implementation gaps from approved internal standards and precedent. An immutable assumption record requires a source reference in the approved evidence namespace, topic, allowed scope, reason, selected option, confidence ≥80, policy version, artifact digest, actor and timestamp.

Allowed scopes are limited to implementation detail, UI layout, test fixture, documentation format and non-production tooling. Assumptions can never replace policy, legal, privacy, consent, security, identity, budget, data-access, approval, rollback, pricing, contractual or production-release evidence.

The assumption record is an implementation note, not a new source of corporate truth. The trusted source adapter must actually resolve and validate the referenced approved artifact; the source-reference string alone is not proof.

## Persistent control-plane implementation

The repository now includes:
- immutable policy-version objects with canonical JSON and SHA-256 integrity checks;
- PostgreSQL migrations for governance artifacts, approvals, authority grants/revocations, finite-state workflows, execution requests/results, CRM, email governance, and the engineering decision ledger;
- append-only hash-chained audit records;
- a dedicated `nexora_decision_runtime` database role with narrow read/append permissions for decision evaluations, safe assumptions, cycle summaries and engineering backlog events;
- a separate `nexora_engineering_approver` non-login role, not granted to the decision runtime, required by the database trigger for final backlog states such as approved, merged, completed, reverted and rejected;
- replay-safe decision, assumption, work-item, work-transition and cycle persistence;
- a scheduler-neutral cycle coordinator that evaluates bounded work, persists evidence, creates deduplicated follow-up tasks, and acknowledges source events only after durable cycle persistence.

The decision runtime cannot read CRM personal data, mutate policy/approval/authority records, update/delete/truncate the decision ledger, or grant itself approver membership. The approver group is not assigned to a login and has no running application.

## Engineering swarm

Requirements govern architecture; architecture governs code; code governs deployment; deployment governs runtime. Engineering agents implement only approved, version-pinned requirements, architecture, API contracts, security controls and coding standards.

A missing gate creates a task. A blocked story can generate dependencies and evidence work. Work-item state transitions are finite and recorded as append-only events. The decision runtime cannot mark work approved, merged or completed; those transitions require the separate approver role.

The 15-minute runner is an invocation interface only. No scheduler, event bus, persistent agent cluster, task-worker pool or production action executor is deployed. There is no claim of 24/7 operation.

## Department restrictions

- **Sales and marketing:** select only approved campaigns, claims, templates, offers and segments. No outbound email/SMS/AI calls in the current product scope.
- **HR:** analyze and recommend; cannot execute employment or compensation decisions.
- **Finance:** no transfers, payroll release, tax filing, treasury or capital allocation without explicit authorized approval.
- **Legal:** approved contract clauses only; retrieve, populate, validate and escalate; never invent clauses.
- **Support:** approved knowledge and runbooks only; cannot invent exceptions, compensation or SLA changes.
- **Payments:** excluded from NEXORA scope.

## Implementation and assurance limitations

Passing CI verifies software against disposable GitHub Actions PostgreSQL and container services. It does not attest to production deployment, live identity registration, approved human appointments, private networking, Key Vault, external immutable audit retention, backups, legal compliance or the operation of a persistent autonomous swarm.

PostgreSQL triggers are defense in depth. A database owner or superuser can change schema or disable triggers. Production requires independent database ownership, restricted migration credentials, immutable external audit retention, backup/restore tests, security assurance and formal governance appointments.

See [Autonomous Decision Authority Framework](../engineering/autonomous-decision-framework.md), [Autonomous Cycle Operations](../engineering/autonomous-cycle-operations.md), and the [Go-live Readiness Register](../release/GO_LIVE_READINESS.md).
