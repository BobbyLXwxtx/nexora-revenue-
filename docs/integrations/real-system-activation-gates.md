# Real-system integration activation gates

This document defines the boundary between implemented adapters and live external actions.

| Integration | Implementation baseline | Activation prerequisites |
|---|---|---|
| Internal CRM | Governed CRM port and idempotent lead-intake contract | CRM schema/API, authenticated service identity, permissions, retention, integration tests |
| Outlook email | Microsoft 365 connector/provider integration design | Mailbox selected, OAuth consent, approved sender identity, CASL consent/suppression checks, human approval and audit |
| Twilio Voice | Inbound webhook core and signature validation | Twilio account and number, public HTTPS endpoint, secret store, privacy/legal review, webhook configuration, end-to-end test, explicit activation approval |
| Azure | Target hosting and secrets architecture | Azure subscription, Entra tenant, region/data-residency review, cost estimate and separate spending/deployment approval |
| Payments | Excluded | No payment modules, providers, credentials, or payment actions may be introduced under current direction |

## Approval sequence

Design → implementation → synthetic tests → security review → privacy/compliance review → integration sandbox (if separately authorized) → operational readiness review → explicit activation authorization. Passing CI is not production authorization.

No adapter may infer consent from possession of a phone number or email address. CRM presence is not consent. A real action must be checked against current policy, workflow state, approval authority, consent/suppression evidence, data provenance, and idempotency requirements immediately before execution.
