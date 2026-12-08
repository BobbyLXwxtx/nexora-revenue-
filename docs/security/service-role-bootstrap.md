# PostgreSQL service-role bootstrap

## Purpose and status

This is a reviewed bootstrap script for the internal CRM, inbound Twilio intake,
and Outlook draft runtime. It creates non-login group roles and grants only the
columns and operations required by the current repositories.

It is not an automated production migration. CI applies it only to an ephemeral
PostgreSQL 16 database and tests the resulting ACLs. No live NEXORA database
has been provisioned or changed.

## Controlled application

1. Apply the versioned schema migrations with the approved migration owner.
2. Review `database/roles/bootstrap_service_roles.sql` and the current service SQL.
3. A database administrator runs the bootstrap file against the intended database.
4. Create one distinct login principal per service through the approved secret/
   identity process. Do not give service principals passwords in source control.
5. Grant exactly one matching group role to each login principal:
   - inbound webhook process → `nexora_twilio_intake`
   - authenticated CRM API → `nexora_crm_api`
   - Outlook draft runtime → `nexora_email_draft_runtime`
   - reporting principal → `nexora_readonly_analyst`
   - decision-ledger runtime → `nexora_decision_runtime`
   - independent engineering approver → `nexora_engineering_approver` (reserved only; no login, no membership and no object grants)
6. Verify no principal is a table owner, schema owner, superuser, replication
   principal, or member of a migration/administration role.
7. Run the privilege tests using the actual login principals, not only a DBA
   connection. Capture the grants and test output for independent review.

The group roles are `NOLOGIN`, `NOSUPERUSER`, `NOCREATEDB`, and
`NOCREATEROLE`. They inherit their granted permissions. A login principal must
not be shared across services.

## Enforced boundaries

- Twilio may insert only the approved inbound source columns, staff-review tasks,
  call events, lead events, and audit events. It cannot set lead status, contact
  permission, owner, or verification state at insert time; database defaults
  establish the initial state.
- CRM API may read CRM records and update only `status`, `owner_id`, and
  `version`. It cannot write contact permission, source provenance, encrypted
  intake fields, consent records, suppression records, or governance records.
- Outlook runtime may read approved templates, policy/approval/activation facts,
  consent and suppression evidence, and the limited CRM lead scope fields. It
  may reserve a pending draft and advance only its status/message ID/timestamp.
  It cannot insert a pre-created draft, change recipient or request identity,
  create consent, remove suppression, or modify approved templates.
- Analysts receive summary-column and follow-up-task reads only.
- Service roles cannot mutate or truncate immutable governance, consent,
  suppression, audit, or event history.
- No service role owns tables or can create objects in the public schema.

## Database owner and privileged-administrator caveat

Object grants and triggers do not constrain a PostgreSQL superuser, table owner,
or an administrator who can assume those roles or alter the schema. Production
requires tightly restricted DBA identities, separate migration ownership,
monitored break-glass access, independent immutable audit retention, and
periodic privilege recertification. The bootstrap is not a substitute for those
controls or a formal security review.

## CI

The workflow applies migrations, executes the bootstrap as the disposable
database administrator, then runs `tests/test_database_privileges.py` and
the full integration suite. The tests verify role attributes, allowed and
forbidden table/column privileges, append-only protections, and no schema-create
permission. A CI pass validates the script against the ephemeral test database;
it does not attest to a live environment.
