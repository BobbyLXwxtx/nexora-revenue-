# NEXORA Immutable Rules and Policies

**Foundational rule: approved rules and policies are immutable.** No agent, employee, administrator, workflow, service, or automated process may independently modify, overwrite, delete, weaken, bypass, or silently reinterpret an approved governing artifact.

## Immutable means

- An approved policy version is a permanent historical snapshot identified by version and SHA-256 checksum.
- Corrections and changes are amendments: create a new version; never edit the prior version.
- An amendment requires a documented proposal, impact assessment, independent approval by an authorized governance authority, and an explicit effective date.
- The proposer cannot approve their own amendment.
- Approval does not authorize retroactive rewriting of history.
- Emergency suspension may stop affected execution; it does not alter policy content.
- Missing, conflicting, expired, revoked, or unverifiable governance evidence fails closed.

## Authority hierarchy

Board authority → Corporate policies → Business rules → SOPs → Playbooks → Workflows → Agents → Tools → Data.

A lower layer cannot amend or override a higher layer. AI agents are execution components, not policy-making authorities.

## Implementation boundary

The repository now includes:
- A frozen Python policy-version value object with deterministic canonical JSON SHA-256 integrity checks.
- A PostgreSQL migration that blocks updates/deletes to policy artifact identities and creates append-only amendment proposal and activation records.
- A database trigger that requires an approved, independently decided governance-change approval before activation.

The migration is authored but has **not** been applied or tested against PostgreSQL. Database owners/superusers can bypass ordinary table triggers; production requires separate ownership, least-privilege application roles, protected migration credentials, backups, and independent tamper-evident audit retention. Application roles must not own these tables or have trigger-disabling privileges.

## Non-negotiable rule

No AI agent may approve a policy amendment, grant itself authority, or change the governance hierarchy. Policy amendment authority must be assigned to formally appointed human governance roles outside the agent runtime.
