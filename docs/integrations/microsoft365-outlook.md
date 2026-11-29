# Microsoft 365 / Outlook email integration

## Status

Draft-only integration code is committed. No Microsoft Entra tenant, app registration, mailbox, OAuth consent, Graph token, or Outlook connection is configured. `NEXORA_GRAPH_MAIL_ENABLED=false` is the default. No email has been sent.

## Implemented

- `integrations/microsoft365/graph_mail.py`: Microsoft Graph draft creation only.
- `integrations/microsoft365/asgi.py` and `application.py`: authenticated `POST /crm/email-drafts` route, disabled by default and mounted by the unified NEXORA ASGI app.
- `integrations/microsoft365/entra.py`: Entra client-credential token provider using MSAL; credentials are injected and never committed.
- `integrations/microsoft365/drafts.py`: role-gated service that renders immutable approved templates, checks recorded consent and suppression, reserves an idempotent outbox request, and creates a draft.
- `integrations/microsoft365/postgres.py`: active template lookup, consent validation, suppression lookup, encrypted recipient storage, HMAC recipient lookup, and persistent draft outbox.
- `database/migrations/0010_email_draft_governance.sql` through `0012_email_policy_activation_check.sql`: approved template registry, consent and revocation records, suppression list, draft outbox, append-only events, and immutable policy/approval binding.

## Strict execution boundary

The adapter uses the Microsoft Graph create-message operation, which creates a draft in the mailbox Drafts folder. The documented operation uses `Mail.ReadWrite` permission and returns a created message resource. It does not send the message. See [Microsoft Graph create message](https://learn.microsoft.com/en-us/graph/api/user-post-messages?view=graph-rest-1.0).

The authenticated API accepts only approved draft request fields and has no send route. There is deliberately no `sendMail` or draft-send method in this integration. Sending an existing draft is a separate Graph operation requiring `Mail.Send`; that permission and operation are not implemented or requested. See [Microsoft Graph send draft](https://learn.microsoft.com/en-us/graph/api/message-send?view=graph-rest-1.0).

Only approved, checksum-verified templates can be rendered. Variables must match the exact approved placeholder set. No model-generated free-form copy is accepted. The template must be linked to an activated immutable policy version and a separate approval decision.

Draft creation also requires a current consent record for the specific recipient and purpose and a negative suppression check. A caller's inbound enquiry is not automatically converted into marketing consent. Consent revocations and suppression entries are append-only.

The Outlook runtime uses its dedicated `NEXORA_OUTLOOK_DATABASE_URL` identity; it must not share the Twilio intake or CRM API credentials. The database role is restricted to approved template/consent/suppression reads and governed draft-outbox operations. The outbox reserves each idempotency key before calling Graph. It revalidates the exact consent ID, purpose, active approved template, and suppression state inside the reservation transaction. PostgreSQL advisory locks serialize draft reservation against consent revocation and suppression inserts for the same recipient. A replay returns the existing draft ID when known. A pending or ambiguous request is not automatically retried. Timeouts, server errors, or a failure to persist the returned Graph ID move the request to `reconciliation_required`; staff must reconcile the mailbox Drafts folder before any retry. This avoids duplicate drafts and avoids claiming an uncertain operation succeeded.

## Entra and mailbox prerequisites

Before enabling:

1. Create the Entra tenant and app registration through separately approved Microsoft account administration.
2. Grant only the required Graph permission for draft creation (`Mail.ReadWrite`); do not grant `Mail.Send`.
3. Restrict the application to the dedicated NEXORA mailbox using the tenant's approved Exchange mailbox access controls.
4. Store tenant ID, client ID, and client secret/certificate in a secret manager. No credentials belong in source control or `.env.example`.
5. Configure the dedicated `NEXORA_OUTLOOK_DATABASE_URL` role and verify its negative privileges. Establish the immutable template registry, consent capture process, revocation process, suppression management, and draft outbox migrations in the target database.
6. Complete CASL and Alberta privacy review, test with synthetic/internal addresses, and separately approve operational activation.

The client-credential token provider requests the Graph `.default` scope. Actual granted permissions are controlled by Entra admin consent and tenant policy. No mailbox or tenant is assumed to exist.

## Not implemented / not authorized

No outbound sending, automatic replies, marketing campaigns, attachments, SMS, or payment functions. No prospect/customer email is sent. Human-reviewed drafts only. A future send capability requires a separate product decision, approved send policy, verified consent/suppression evidence, distinct `Mail.Send` authorization, explicit human approval, and reconciliation design.

