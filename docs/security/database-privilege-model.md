# PostgreSQL privilege separation

Status: design baseline; not yet applied to a live database.

## Security objective

Application identities must not own governance tables or have broad database privileges.
Append-only triggers are defense in depth, not a security boundary against table owners,
superusers, replication roles, or anyone able to disable triggers.

## Required database identities

| Role | Login | Permitted responsibility |
|---|---:|---|
| `nexora_migration_owner` | No | Own schema and perform reviewed migrations |
| `nexora_runtime` | No | Read approved operational data; write only explicitly assigned workflow rows |
| `nexora_approval_writer` | No | Insert approval decisions through the approved service path |
| `nexora_authority_admin` | No | Insert authority grants and revocations through governed appointment workflows |
| `nexora_audit_writer` | No | Insert audit events; read chain head and verify history |
| `nexora_audit_reader` | No | Read audit history; no mutation privileges |
| `nexora_readonly_analyst` | No | Read approved reporting views only |

Production login principals should be separate Entra/workload identities or tightly managed
service identities. Grant membership only to the specific service principal that requires it.
Do not grant application logins membership in the migration-owner role.

## Mandatory privilege rules

- Revoke schema creation and broad table privileges from `PUBLIC`.
- Runtime roles must not own tables, schemas, triggers, or security-definer functions.
- No application role receives `UPDATE`, `DELETE`, or `TRUNCATE` on policy versions,
  policy artifacts, approvals, authority grants, revocations, workflow definitions,
  workflow transition events, execution results, or audit events.
- Approval and authority services receive narrowly scoped `INSERT` privileges only on
  their append-only records, plus the minimum `SELECT` needed for validation.
- The audit writer receives `INSERT` and `SELECT` on `audit_events`; never update/delete/
  truncate. The audit reader receives `SELECT` only.
- Runtime workflow state updates are restricted to the workflow repository identity;
  transition events are inserted in the same transaction.
- Migration credentials are unavailable to application workloads and agents.
- No agent or model receives direct database credentials or arbitrary SQL capability.

## Deployment gates

1. Create the roles in a reviewed, environment-specific bootstrap operation.
2. Apply grants as the database owner; capture the resulting grants for review.
3. Verify ownership of every table, sequence, function, and schema.
4. Run negative privilege tests using each actual runtime role.
5. Verify append-only tables reject UPDATE, DELETE, and TRUNCATE from every application role.
6. Verify runtime identities cannot disable triggers, alter policies, create roles, or assume
   migration/owner roles.
7. Store audit exports in separately administered immutable retention.
8. Repeat the privilege tests after every migration and before any production release.

## Explicit limitations

PostgreSQL object triggers do not stop a superuser or table owner from disabling triggers,
altering schema, changing data, or truncating tables. The production control plane therefore
requires non-owner application roles, restricted administrative access, external immutable
audit retention, and independent monitoring. This document does not claim those controls
have been provisioned or tested against a live NEXORA environment.
