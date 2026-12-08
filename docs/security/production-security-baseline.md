# Production security baseline

Status: mandatory target controls; not yet attested in a live environment.

## Identity and access
- Use Microsoft Entra ID with authorization-code + PKCE for browser users and workload identity/managed identity for services where supported.
- Validate API access tokens server-side: signature, allowed algorithm, issuer, audience, tenant, expiry, authorized party, roles and principal state.
- Require MFA and Conditional Access for privileged roles; use least privilege and separate emergency access.
- Formalize appointments and authority grants. No self-approval. Re-certify access periodically and revoke promptly.
- Do not trust client-supplied forwarding headers, identity headers, roles or user IDs.

## Network and edge
- Terminate TLS at an approved Azure ingress with managed certificates; enforce HTTPS and HSTS after HTTPS is validated.
- Keep database private; deny public database access. Restrict API ingress to the approved proxy/ingress.
- Apply WAF/rate limits, request size limits, timeouts, egress allowlists and DDoS controls as appropriate.
- Trust forwarded headers only from explicitly configured proxy hops. Do not derive Twilio canonical signature URLs from request headers.
- Separate development, test, staging and production environments and subscriptions/resource groups where practical.

## Application and data
- Keep feature flags fail-closed. Validate configuration at startup and fail startup if an enabled integration lacks any required setting.
- Encrypt personal data in transit and at rest; store keys in Key Vault and plan versioned key rotation/re-encryption.
- Classify data, minimize collection, restrict decrypted detail access, and record provenance and retention.
- Use dedicated non-owner service identities. No runtime DB login can create roles, own schema, disable triggers or access another service's role.
- Apply migrations only through a reviewed, isolated migration identity.
- Preserve append-only governance, approval and audit records; export audit evidence to separately administered immutable storage.
- Use idempotency and reconciliation for every external side effect. A timeout is an unknown result, not proof of failure.
- No arbitrary SQL, dynamic policy generation, unapproved prompts, free-form controlled communications or model authority.

## Software supply chain
- Require pull requests, independent code review, CI checks, dependency review, vulnerability scanning and signed release artifacts.
- Pin production container images by digest after build and scan them before promotion.
- Track Python, OS and container dependencies; review automated update PRs before merging.
- Generate an SBOM for each release and retain it with image digest and source commit.
- Protect default branch and release tags; restrict who can change workflows and deployment permissions.
- Use short-lived OIDC credentials for CI deployment only after deployment authorization. Never store cloud owner credentials in GitHub secrets.

## Observability and response
- Centralize structured logs, metrics and traces without logging tokens, secrets, transcripts or unnecessary PII.
- Alert on authentication anomalies, privilege changes, audit-chain failures, integration errors, rate limits, unusual data access and backup failures.
- Restrict log access and set approved retention.
- Test incident response, breach assessment, backup restoration, credential revocation and rollback before production.

## Required independent assurance
Complete a threat model and abuse-case review; SAST, dependency, container and secret scans; infrastructure policy checks; independent penetration testing; privacy impact assessment; and documented remediation of all critical/high findings. A green CI run alone is not a production security attestation.
