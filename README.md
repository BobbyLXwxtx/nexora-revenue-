# NEXORA Revenue Platform

Internal-first revenue operations platform for NEXORA AI.

## Engineering baseline

- Hosting target: Microsoft Azure, later; no cloud resources are provisioned.
- CRM: lightweight internal CRM; inbound enquiry intake is a governed integration boundary.
- Voice: Twilio inbound-only adapter; live activation remains gated by CRM, privacy, security, and operational approvals.
- Email: Microsoft 365 / Outlook integration is a planned real-system connection; mailbox connection and send permissions remain separate activation gates.
- Development: local-first Python modular monolith; PostgreSQL is the target data store.
- Governance: zero-drift policy hierarchy, fail-closed controls, finite-state workflows, separation of duties, and auditable approvals.
- Payments: explicitly excluded; no payment providers, credentials, or payment actions.

## Safety and authorization boundaries

Agents execute approved business logic; they do not create policy, strategy, facts, offers, pricing, or legal language. The control sequence is:

Request → Policy → Workflow → Handler → Validation → Approval → Action → Audit.

Missing, invalid, untrusted, or unapproved evidence must fail closed. No agent may bypass a workflow state or approve its own request. Twilio inbound webhooks must validate `X-Twilio-Signature`; enquiry intake must be idempotent and routed through the internal CRM boundary. No outbound AI calls, SMS, or recording are implemented.

This repository is not a deployed product. No Azure resources, paid services, production credentials, prospect outreach, outbound AI calls, customer commitments, payment collection, or production actions are authorized by this code commit.

## Local development

Requires Python 3.12+.

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -e ".[dev]"
pytest
```

See [Zero-Drift Governance](docs/governance/zero-drift-policy.md), [ADR-0001](docs/architecture/ADR-0001-modular-monolith.md), [ADR-0002](docs/architecture/ADR-0002-twilio-inbound-voice.md), and the [Twilio inbound voice runbook](docs/integrations/twilio-inbound-voice.md).
