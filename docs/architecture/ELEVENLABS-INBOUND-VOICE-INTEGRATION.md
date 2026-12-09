# NEXORA ElevenLabs Inbound Voice Integration

- Status: Internal design and draft agent created; not connected to a live phone channel
- Date: 2026-12-08
- Scope: Inbound voice only; internal development and testing
- Provider: ElevenLabs Conversational AI
- Hosting: Existing NEXORA modular monolith remains the system of record; Azure is not provisioned

## 1. Decision

Use ElevenLabs as the conversational voice-agent and speech layer for the NEXORA inbound front desk. Keep telephony transport separate and replaceable. The existing Twilio inbound adapter remains disabled; the AgentPhone webhook work remains a separate transport/integration path. No phone number, carrier, webhook, or production route is connected by this decision.

This avoids coupling NEXORA business logic to a voice vendor. ElevenLabs handles speech interaction; NEXORA owns identity, CRM records, policy, approvals, audit, and follow-up work.

## 2. Draft agent

An internal-only agent has been created in the connected ElevenLabs workspace:

- Name: NEXORA Inbound Front Desk — Internal Draft
- Agent ID: `agent_7501m9cp87dcebzrt6dhh5rbckf7`
- Main branch: `agtbrch_2401m9cp88f4eky9aqq5a9vvyn7z`
- Configured version: `agtvrsn_1201m9cp8p4vf2hbsqbn58h8tngb`
- Language: English
- Voice: Jack John — Natural Customer Support Agent
- Voice ID: `7EzWGsX10sAS4c9m9cPf`
- Tools: None
- Knowledge base: None
- Public deployment / phone connection: Not performed

The prompt limits the agent to inbound reception, minimal message capture, transparent AI disclosure, and human escalation. It prohibits outbound contact, commitments, payments, application submission, CRM claims without tool evidence, unsupported pricing/eligibility advice, and sensitive-data collection.

## 3. Target architecture

```text
Inbound phone channel (not yet selected or connected)
                  |
          Telephony adapter
       (Twilio or AgentPhone)
                  |
       Signature/auth validation
                  |
         ElevenLabs voice agent
                  |
       NEXORA webhook/API adapter
                  |
       Control plane policy checks
                  |
      CRM lead + staff-review task
                  |
          Append-only audit
```

The diagram is a target design, not an implemented or live call path. The adapter must verify provider signatures/tokens, validate event schemas, deduplicate provider event/call IDs, enforce request size/time limits, and fail closed when the CRM or policy service is unavailable.

## 4. Data and execution boundaries

- Treat caller audio/transcripts as untrusted input.
- Minimize data sent to the model; do not send CRM-wide context.
- Do not collect payment details, passwords, government identifiers, or confidential financial records.
- Do not record or retain audio/transcripts until privacy, retention, and consent requirements are reviewed and approved.
- The agent has no tools, no CRM access, no outbound calling, no messaging, and no authority to make commitments.
- A completed call may only create a minimal lead/message and staff-review task after the NEXORA API validates the event and policy.
- Contact permission must remain unknown unless independently evidenced.
- Human review is required for eligibility, legal, tax, financial, complaints, binding quotes, and any commitment.
- Secrets belong in an approved secret store, never in prompts or source control.

## 5. Build sequence

1. Keep the current agent as a draft and refine its voice/prompt through controlled tests.
2. Define a provider-neutral voice event contract in NEXORA.
3. Implement a signed, authenticated ElevenLabs webhook adapter behind a disabled-by-default feature flag.
4. Map verified call completion events to existing CRM intake and staff-review workflows using idempotent event IDs.
5. Add tests for signature failure, replay, malformed payloads, duplicate calls, prompt injection, unsupported claims, CRM outage, and sensitive-data minimization.
6. Conduct privacy/security review and an authorized sandbox call.
7. Only after separate written approval: connect a phone number, enable live inbound routing, and consider paid usage.

## 6. Explicit non-goals

- Outbound calls, cold calling, SMS, WhatsApp messaging, or automated follow-up.
- Public website widget or shareable public agent link.
- Call recording, transcript retention, or broad CRM knowledge-base ingestion.
- Payments, booking commitments, grant/tender submission, eligibility decisions, or legal/financial advice.
- Azure provisioning, production deployment, paid plan upgrades, or public launch.

## 7. Validation status

- Agent creation: successful.
- Prompt and first message: verified in agent configuration.
- Voice configuration: saved successfully.
- Simulation test: created and submitted; latest observed status was pending. No pass/fail result is claimed.
- End-to-end phone call: not tested.
- Webhook/CRM integration: not implemented by this change.
- Production readiness: not established.
