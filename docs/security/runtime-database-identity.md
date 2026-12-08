# Runtime database identity verification

## Enforcement

Every database-backed integration now verifies its PostgreSQL session before
constructing a repository:

| Runtime | Required inherited group role |
|---|---|
| CRM API | `nexora_crm_api` |
| Twilio inbound intake | `nexora_twilio_intake` |
| Outlook draft runtime | `nexora_email_draft_runtime` |
| Decision ledger | `nexora_decision_runtime` |

The verifier checks the authenticated `session_user`, requires
`current_user = session_user` (rejecting `SET ROLE` impersonation), requires a
LOGIN role with no superuser, CREATEDB, CREATEROLE, replication, or BYPASSRLS
privilege, and requires exactly one NEXORA service-role membership. It checks
both membership and effective inherited `USAGE`; a non-inheriting membership
does not pass.

The check fails closed before any service repository operation. The expected
role is fixed by the service composition root, not by an HTTP request, token
claim, environment-provided role name, or caller-supplied payload.

## Principal onboarding runbook

A DBA must perform this separately for each real environment:

1. Review the approved service-role bootstrap and confirm the target group role.
2. Create one dedicated PostgreSQL LOGIN principal per service. Use the
   environment's approved authentication mechanism (for example, managed
   identity / Microsoft Entra authentication where supported, or a secret
   manager-backed credential). Never place passwords in Git, application
   configuration files, tickets, or chat.
3. Grant exactly one service group role to that principal. Do not grant
   membership in migration, ownership, DBA, or any other NEXORA service role.
4. Do not make the principal a table owner, database owner, schema owner,
   superuser, replication role, or RLS-bypass role.
5. Configure each service's dedicated database connection string through its
   approved secret/identity provider. Do not reuse a DBA or migration DSN.
6. Run the identity verifier using each actual service connection. Verify the
   principal and its single role membership. Capture evidence for independent
   review and access recertification.
7. Rotate or revoke a principal by disabling its LOGIN and removing its role
   membership through the approved DBA change process. Record the change in the
   external administrative audit system.

The CRM, Twilio, Outlook and decision-ledger runtimes reject a shared or cross-service login.
They do not fall back to a privileged DSN if identity verification fails.

## CI verification

CI applies the service group-role bootstrap to an ephemeral PostgreSQL 16
instance, creates a dedicated synthetic CRM login, grants only
`nexora_crm_api`, and connects using that actual login. The tests prove the
login passes for CRM and fails if it attempts to identify as Twilio. The
synthetic credential is test-only and must never be reused.

A passing CI test proves the verifier against the disposable CI database. It
does not provision or attest to a live NEXORA database or Microsoft Entra tenant.
