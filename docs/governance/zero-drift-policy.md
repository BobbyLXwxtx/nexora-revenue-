# NEXORA Zero-Drift Governance

## Authority hierarchy

Board → Corporate Policy → Business Rules → SOPs → Playbooks → Workflows → Agents → Tools → Data.

Lower layers cannot override higher layers. Controlled artifacts must be versioned, approved, effective-dated, status-tracked, and integrity-checked before use.

## Execution boundary

Request → Policy Engine → Workflow Engine → Handler → Validation → Approval → Action → Audit.

Agents retrieve, validate, execute, escalate, and audit approved business logic. They do not invent policy, facts, offers, prices, legal clauses, or business commitments. They cannot execute directly, skip workflow states, or approve their own requests.

## Mandatory controls

- Identity and authorization validation.
- Approved policy/version verification.
- Compliance, budget, and data validation.
- Risk classification and approval-matrix enforcement.
- Separation of duties and no self-approval.
- Idempotent execution and durable audit evidence.
- Fail closed for missing, stale, unknown, or invalid evidence.

## Trusted information

Operational facts require provenance, owner, classification, trust level, and verification timestamp. Production retrieval is restricted to approved internal sources. A model's self-reported confidence is not evidence. Required response provenance fields are source_found, source_id, confidence, and approved. If approved evidence is absent, respond: "I do not have approved information to answer."

## Engineering governance

Requirements govern architecture; architecture governs code; code governs deployment; deployment governs runtime. Engineering agents implement only approved, version-pinned requirements, architecture, API contracts, security controls, and coding standards. Pull requests require code review, architecture, security, dependency, test, and compliance gates.

## Department restrictions

- Sales and marketing use approved campaigns, templates, claims, segments, and CRM data only.
- HR may analyze and recommend; it cannot execute employment or compensation decisions.
- Finance cannot transfer funds, release payroll, file taxes, or allocate capital without explicit authorized approval.
- Legal uses approved contract clauses and escalates gaps; it does not invent clauses.
- Support uses approved knowledge and runbooks; it cannot invent exceptions or compensation.

## Current implementation limitations

The current code is a local, in-memory reference implementation. It is not production enforcement. It has no persistent database, OPA server integration, authenticated identity provider, durable audit store, approval registry, or external execution adapter. These are release blockers for operational use.
