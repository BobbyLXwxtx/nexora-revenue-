# NEXORA Autonomous Decision Authority Framework

Status: implemented as a deterministic decision library and append-only persistence schema; no 24/7 agent host or scheduler is deployed.

## 1. Purpose

The engineering swarm does not interrupt humans for ordinary implementation choices. It resolves missing non-governing details from approved internal evidence, records assumptions, generates follow-up work, and continues the safe portions of a cycle. It does not convert uncertainty into authority.

**Decision scores are routing signals, not permissions.** The governing policy, trusted identity, scope, consent, approval, budget and release gates remain authoritative.

## 2. Authority precedence

The immutable corporate authority hierarchy remains:

Board authority → Corporate policy → Business rules → SOPs → Department playbooks → Workflows → Agents → Tools → Data.

Within a policy-compliant technical choice, evidence is selected in this order:

1. Active approved technical and coding standards.
2. Approved architecture decision records and API contracts.
3. Past approved decisions for a matching domain and version.
4. Department implementation playbooks.
5. Other approved internal precedents.
6. Executive objectives for prioritization only.
7. Default safe behavior: create evidence work and do not execute the uncertain action.

A playbook, ADR, precedent, objective, score, or agent vote cannot override corporate policy or a higher-level rule. Contradictory or revoked authority is a hard stop.

## 3. Decision record

Every evaluation records:

- decision ID, requester and action;
- target environment, artifact SHA-256 and immutable policy version;
- input confidence/risk factors and deterministic adjustments;
- impact and cost scores;
- exact gate evidence and independent reviewer votes;
- confidence/risk bands, priority score, recommendation and reasons;
- whether execution, validation, audit or human approval is required.

A record is append-only. Corrected evaluations are new records linked to a new decision; historical results are not overwritten.

The model itself does not supply authoritative scores. A trusted evidence pipeline supplies validated factor scores and gate attestations. A model's self-reported confidence, agreement, or assertion that a gate passed is not evidence. Reviewer votes must be from five distinct registered principals, one per reviewer role, must not include the requester, and must attest to the same artifact digest and policy version.

## 4. Confidence model

```
confidence =
    source_reliability       * 0.30
  + evidence_completeness    * 0.25
  + historical_similarity   * 0.20
  + validation_success      * 0.15
  + independent_agreement   * 0.10
```

Each component is an integer from 0–100. Independent agreement is computed from approvals out of the fixed five-role reviewer set; missing reviewers do not increase the score.

Deductions are applied after the weighted score:

| Condition | Deduction |
|---|---:|
| Missing requirements | -10 |
| Missing tests | -15 |
| Missing documentation | -5 |
| New domain logic | -10 |
| No historical similarity | -20 |
| High complexity | -15 |
| Failed validation | -30 |

The final score is clamped to 0–100.

| Score | Label |
|---:|---|
| 95–100 | Very high |
| 90–94 | High |
| 80–89 | Acceptable |
| 70–79 | Moderate |
| 60–69 | Low |
| 0–59 | Insufficient |

## 5. Risk model

```
risk =
    security_risk       * 0.25
  + financial_risk      * 0.20
  + operational_risk    * 0.20
  + customer_impact     * 0.15
  + compliance_risk     * 0.10
  + reputational_risk   * 0.10
  + registered exposure adjustments
```

All factors are 0–100. The following adjustments are additive and the final score is clamped to 0–100:

| Exposure | Addition |
|---|---:|
| Production system | +20 |
| Customer data | +15 |
| PII access | +20 |
| Financial transaction | +25 |
| Security control | +30 |
| External integration | +10 |
| Payment system | +30 |
| Authentication system | +35 |

| Score | Band |
|---:|---|
| 0–15 | Very low |
| 16–30 | Low |
| 31–50 | Medium |
| 51–75 | High |
| 76–100 | Critical |

Impact and cost are retained in every decision. The current deterministic backlog ranking heuristic is:

```
priority = clamp(impact * confidence / 100 - risk * 0.50 - cost * 0.25, 0, 100)
```

This is a prioritization heuristic only; it is not an authorization formula or financial forecast.

## 6. Decision routing

Before score routing, the engine verifies mandatory gate evidence against the exact artifact and immutable policy version. A failed policy, security, or compliance gate stops and escalates. Other failed gates reject the action. Missing gates create evidence tasks and do not become implicit approvals.

| Conditions | Route |
|---|---|
| Confidence ≥95, risk ≤20, policy gate passed, all required gates passed | Execute approved non-production work |
| Confidence ≥90, risk ≤35, policy gate passed, all required gates passed | Execute with validation |
| Confidence 80–89 and risk ≤50 | Five-role consensus |
| Confidence 70–79 and risk ≤70 | Executive-agent advisory review; no authority granted |
| Confidence <70 or risk >70 | Human approval required |
| Failed policy/security/compliance evidence | Stop and escalate |
| Missing mandatory evidence | Create evidence tasks; remain non-executable |

Consensus uses the five explicit roles: architect, security, QA, risk and compliance. Each principal is distinct and votes against the same artifact and policy version.

- 5/5 approvals: may execute the approved low-risk non-production action.
- 4/5 approvals: may execute with monitoring only where the action class permits it.
- 3/5 approvals: review required.
- Fewer than 3 approvals: reject.

A vote cannot veto a hard policy gate, grant legal/financial/security authority, or approve the voter's own work. A conflicting security, compliance, or policy result remains a stop condition.

## 7. Action-specific rules

| Action | Minimum rule and independent gates |
|---|---|
| Code generation | Confidence ≥90, risk ≤25; always creates a validation requirement. Generation is not merge permission. |
| Code merge | Confidence ≥90, risk ≤25; five distinct reviewer identities with at least 4 approvals; tests, code review, dependency scan and actual branch-protection evidence must pass. |
| Database migration | Confidence ≥97, risk ≤15, rollback verified; automatic application limited to CI/development. Staging/production requires DBA and release authority. |
| Production deployment | Confidence ≥95, risk ≤20; tests, rollback, branch protection, explicit release authorization and separate human approval all pass. Canary and rollback monitoring required. A score alone never deploys. |
| Security configuration | Human and independent security-board authority required. |
| Identity configuration | Human and independent security-board authority required. |
| Internal reporting | Confidence ≥98 and risk ≤10, plus all evidence gates; financial execution is never implied. |
| Email sending, outbound calls or SMS | Blocked by current NEXORA scope. No route, provider permission, score or consensus enables sending. |
| Contracts, legal decisions, payments and financial operations | Human authority and the relevant governed workflow are always required. |
| Policy amendment | Human governance authority, independent approval and a new immutable policy version required. Agents cannot amend or approve policy. |

The current implementation does not include email-send, outbound-voice, SMS, payment, contract-signing, or autonomous policy-amendment actions. Their enum values route to a block or human-approval response; they do not invoke external systems.

## 8. Missing requirement and assumption protocol

For incomplete non-governing work, the swarm is expected to:

1. Search approved requirements, versioned stories, standards, ADRs and similar approved implementations.
2. Reuse the strongest compatible precedent without changing the higher authority hierarchy.
3. Choose a safe default only for a non-governing implementation detail.
4. Append an assumption record with ID, topic, scope, reason, selected option, source reference, confidence, policy version, artifact digest, actor and timestamp.
5. Create evidence or implementation subtasks and continue unrelated work.

Assumption scopes are restricted to: implementation detail, UI layout, test fixture, documentation format, and non-production tooling. Confidence must be at least 80 and source provenance must be present.

Assumptions must never fill or replace missing policy, legal, privacy, consent, security, identity, budget, data-access, approval, rollback, pricing, business-claim, contractual or production-release evidence. A missing hard gate remains missing, regardless of an assumption record.

Assumptions are immutable. A corrected choice is a new record. The assumption registry is not a policy registry.

## 9. Self-healing backlog and cycle

The scheduler-neutral coordinator accepts event or interval observations, evaluates them, appends decisions and assumptions, creates deduplicated follow-up work, and acknowledges an observation only after its durable records are written.

It creates evidence tasks for missing gates, approval packages for human-controlled actions, consensus tasks for incomplete votes, executive advisory tasks for moderate confidence, and validation/reconciliation tasks for allowed actions. It does not fabricate that an executor completed work.

The intended interval is 15 minutes, with event-driven triggers for relevant engineering events. The runner is an invocation interface; a scheduler, durable observation source, approved agent worker pool and action executor must be deployed separately. None is currently running in a persistent environment. There is no claim of 24/7 execution or of a deployed 50+ agent cluster.

## 10. Persistence and service security

Migration `0016_decision_authority_and_swarm_ledger.sql` creates append-only tables for decision evaluations, assumptions, cycle records, work items and work-item events. Work-item progression is recorded as finite-state events; invalid transitions are rejected by PostgreSQL.

The dedicated `nexora_decision_runtime` role can append/read the decision ledger and append to the audit chain. It has no CRM lead, consent, template, governance-policy mutation, update, delete or truncate privileges. The connection verifier rejects shared, privileged or impersonated service identities.

PostgreSQL triggers are defense in depth, not protection against a database owner or superuser. Production still requires separate ownership, protected migration credentials, DBA controls, and independently administered immutable audit retention.

## 11. Current operating state

Implemented in source:
- deterministic decision scoring and routing;
- evidence-bound gate and five-role vote evaluation;
- safe, immutable assumption value objects;
- scheduler-neutral continuous-cycle coordinator;
- PostgreSQL append-only decision, assumption, cycle, backlog and event records;
- dedicated decision-runtime database role and CI integration tests.

Not running or provisioned:
- a persistent agent runtime/worker pool;
- a 15-minute scheduler or event bus in a hosted environment;
- Azure, Entra, Key Vault, production database, or production identities;
- external execution adapters for production;
- production branch protection and automated merge configuration.

Passing CI verifies the code against disposable CI services; it does not start the autonomous swarm in production.
