# NEXORA Revenue Platform

Internal-first revenue operations platform for NEXORA AI.

## Engineering baseline

- Hosting target: Microsoft Azure, later; no cloud resources are provisioned.
- CRM: lightweight internal CRM.
- Voice: inbound only, subject to privacy and compliance review.
- Development: local-first Python modular monolith; PostgreSQL is the target data store.
- Governance: zero-drift policy hierarchy, fail-closed controls, finite-state workflows, separation of duties, and auditable approvals.
- Integrations: mock-only in this foundation.

## Safety and authorization boundaries

Agents execute approved business logic; they do not create policy, strategy, facts, offers, pricing, or legal language. The control sequence is:

Request → Policy → Workflow → Handler → Validation → Approval → Action → Audit.

Missing, invalid, untrusted, or unapproved evidence must fail closed. No agent may bypass a workflow state or approve its own request.

This repository is not a deployed product. No Azure resources, paid services, production credentials, prospect outreach, outbound AI calls, customer commitments, payment collection, or production actions are authorized by this code commit.

## Local development

Requires Python 3.12+.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
pytest
```

See [Zero-Drift Governance](docs/governance/zero-drift-policy.md) and [ADR-0001](docs/architecture/ADR-0001-modular-monolith.md).
