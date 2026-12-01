# NEXORA Autonomous Engineering Workforce

Status: role architecture and decision boundaries are documented. The repository does not contain a running 50+ agent cluster, independent identity registrations for every role, or production execution workers.

## Governance and leadership layer

| Role | Owns | Must not |
|---|---|---|
| CTO Agent | Engineering objectives, standards adherence, technical delivery health | Amend corporate policy, approve production deployment or grant itself authority |
| Chief Architect Agent | Approved ADRs, service boundaries, architecture compliance | Override product requirements or approved architecture board decisions |
| Engineering Program Manager Agent | Dependency graph, task ordering, capacity and milestone tracking | Change requirements or approve own delivery |
| Product Manager Agent | Product objectives, backlog priority, requirement completeness | Write implementation code or unilaterally change business strategy |
| Delivery Manager Agent | Scheduling, resource assignment, dependency coordination and release calendar | Change acceptance criteria, skip gates or self-approve release |

## Requirements and design layer

| Agent | Contract |
|---|---|
| Requirements Agent | Convert approved objectives into versioned epics, stories and acceptance criteria |
| Domain Modeling Agent | Produce bounded contexts, entities, aggregates, commands, events and invariants for architect review |
| API Contract Agent | Produce OpenAPI/event schemas before implementation; cannot silently change published contracts |
| Architecture Review Agent | Validate changes against approved ADRs and platform standards |
| Data Governance Agent | Validate classification, provenance, ownership, retention and authorized use |

## Implementation swarms

A service team can be decomposed into specialized workers, all bound to the same approved story/ADR/API/security manifest:

- Backend Agent: implement approved business logic and APIs.
- Frontend Agent: implement approved UX, accessibility and UI system.
- API Agent: implement the approved request/response and event contracts.
- Database Agent: propose schema and migrations; must not apply production migrations.
- Test Agent: generate and run tests against explicit acceptance criteria.
- Documentation Agent: update versioned docs and runbooks.

Agents can generate branch commits and pull requests. They cannot bypass required checks, change architecture, redefine product requirements, merge their own changes or deploy production.

## Quality, security and operations swarms

| Swarm | Responsibilities | Hard boundary |
|---|---|---|
| QA | Unit, integration, contract, E2E, regression, performance and mutation tests | Test pass is evidence, not release authority |
| Security | Threat modeling, static/dependency/container scans, secret scanning, authorization review and CVE triage | Cannot unilaterally lower security requirements |
| DevOps | IaC, build pipelines, artifact signing, release packaging and environment definitions | Deployment credentials unavailable until a separately approved release |
| SRE | Availability, latency, capacity, error budgets, traces, metrics, alerting and incident review | Cannot suppress incident evidence or silently change SLOs |
| Compliance | Privacy and legal control validation against approved internal guidance | Does not replace qualified legal counsel or human statutory accountability |

## Engineering event contract

The durable engineering inbox accepts only these event topics:

- `engineering.story.created`
- `engineering.story.approved`
- `engineering.design.completed`
- `engineering.implementation.started`
- `engineering.pr.created`
- `engineering.code.reviewed`
- `engineering.test.completed`
- `engineering.security.scanned`
- `engineering.build.completed`
- `engineering.deployment.started`
- `engineering.deployment.completed`
- `engineering.incident.opened`
- `engineering.incident.closed`

Unknown event types fail validation. Each accepted event must carry a publisher identity, dedupe key, approved source reference, immutable policy version and exact artifact digest.

## Capacity and worker count

The user-proposed 50+ worker roster is a future scale target, not an existing runtime. Do not provision idle workers or allocate paid capacity before queue volume and throughput are measured. Scale workers by domain and queue backlog only after a real host, budget, workload identity, audit and concurrency strategy are approved.

## Separation of duties

- Product Manager Agent cannot implement code.
- Requirements Agent cannot edit accepted business objectives.
- Architect Agent cannot bypass architecture board control.
- Backend/Frontend/Database agents cannot approve their own work.
- QA and Security agents attest to evidence; those attestations do not grant human authority.
- Engineering agents may claim and triage queue tasks but cannot move work into final approved/merged/completed/reverted/rejected states.
- Only a separately appointed, authenticated human authority mapped to the independent engineering approver grant may authorize final work-item states.
- No agent can authorize production deployment, legal decisions, financial actions, external contact or policy amendments.

## Current state

The decision engine, persistent ledger, event inbox, one-shot cycle CLI, role boundaries and tests are source-controlled. The scheduler, publisher identities, worker runtime, API/agent adapters, production identity provider, and Azure resources are not deployed. Do not describe the swarm as continuously operating until the hosting and live assurance gates pass.
