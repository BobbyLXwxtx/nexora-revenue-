# ADR-0001: Local-First Modular Monolith

- Status: Accepted as MVP implementation direction
- Date: 2026-11-29
- Scope: NEXORA internal revenue engine foundation

## Context

The first product scope is internal operations, with minimum initial cost and no Azure subscription or Entra tenant currently available. A distributed architecture would add operational cost and complexity before workflows are validated.

## Decision

Start with a Python modular monolith, explicit control-plane boundaries, PostgreSQL as the intended persistent store, OpenAPI contracts, and mock-only adapters. Keep modules separable by bounded context. Use a finite-state workflow engine and fail-closed policy interface.

Azure is the future hosting target, not part of this local foundation. OPA, Temporal, Kafka, vector databases, and paid AI services are deferred until justified by validated requirements.

## Consequences

- Low-cost local development is possible.
- Modules can be extracted later without prematurely operating microservices.
- Initial in-memory audit and execution adapters are test scaffolding only.
- Persistent storage, real identity, policy registry, approval enforcement, and production observability remain release blockers.
- No cloud deployment, spending, external outreach, or production operation is authorized by this ADR.
