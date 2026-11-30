# NEXORA Azure infrastructure baseline

## Status

**Infrastructure-as-code only. No Azure subscription, Entra tenant, resource group, network, database, registry, or Azure resource has been provisioned.** The example parameters keep every resource-creating and automation toggle disabled:

- `deployResources=false`
- `createCycleJobIdentity=false`
- `enableCycleJob=false`
- `enableGithubWebhook=false`

The pipeline compiles the Bicep template and validates those disabled example values. Compilation is not a deployment or a live Azure what-if.

## Baseline resources

The template retains the Linux App Service, Log Analytics, Application Insights and Key Vault resources behind `deployResources`. It requires an existing App Service integration subnet delegated to `Microsoft.Web/serverFarms`, and routes outbound traffic through that VNet; the template does not provision the VNet, subnet, private DNS or database. Canada Central is a candidate region only; it does not guarantee Alberta-only data residency. Confirm service-specific data storage, backups, telemetry, support access and subprocessors before processing personal information.

The App Service and SCM/Kudu access restrictions default to deny all inbound requests. No IP, service-tag or Front Door exception is configured. An approved WAF/private ingress path and narrowly scoped allow rule must be added through reviewed infrastructure change before any staff or external traffic can reach the host.

The Key Vault baseline has public network access disabled and network ACLs default-deny. A private endpoint, private DNS and approved workload network path must be provisioned separately before a Key Vault reference can resolve from an application.

The API integration toggles remain off by default:
- CRM API disabled
- Twilio disabled
- Microsoft Graph email disabled
- GitHub engineering webhook disabled

The App Service has a system-assigned managed identity. When the GitHub webhook is separately enabled, Bicep can grant that identity Key Vault Secrets User for the HMAC secret. No secret value is stored in the repository or parameter file.

## Scheduled engineering cycle

The optional Azure Container Apps Job is a scheduled, one-shot invocation of:

```bash
python -m control_plane.continuous_cycle_cli
```

Its intended schedule is `*/15 * * * *` (every 15 minutes, evaluated in UTC). The job definition uses a single replica, 900-second timeout, zero platform retry count and an internal Container Apps environment on a pre-existing dedicated infrastructure subnet. The runner's own PostgreSQL event inbox, stable IDs and replay handling are the recovery mechanism. A failed run leaves unacknowledged work pending for the next scheduled invocation.

A user-assigned managed identity is intentionally provisioned as a separate first step:

1. Deploy the resource group baseline with `deployResources=true` and `createCycleJobIdentity=true`, while keeping `enableCycleJob=false`.
2. Read the `cycleJobIdentityName` and `cycleJobIdentityPrincipalId` outputs. An authorized PostgreSQL Entra administrator maps that identity to a PostgreSQL principal and grants only the decision runtime group (SQL below).
3. Build and push the reviewed API/worker image to the approved ACR; record its immutable digest. Configure the private network, DNS and egress to PostgreSQL, ACR, Entra token service and approved telemetry endpoints.
4. Review the resource estimate and private-network/security design. Only after separate written spending and deployment approval, deploy with `deployResources=true`, `createCycleJobIdentity=true` and `enableCycleJob=true`.
5. Confirm the scheduler logs, PostgreSQL role membership and queue age, then run the failure/replay/overlap recovery drill before feeding it real events.

The job identity receives only ACR pull access in Bicep. It does not receive Key Vault secrets, CRM credentials, Entra admin privileges, subscription Contributor, or production-deployment permissions.

### PostgreSQL Entra principal mapping

The PostgreSQL Flexible Server must have Microsoft Entra authentication enabled and an approved Entra administrator. The administrator creates each managed-identity login principal from the identity's Azure resource name, then grants the dedicated no-login service group. Use the actual Bicep output names, not a guessed name:

```sql
-- Run as the separately appointed PostgreSQL Entra administrator.
-- Map the user-assigned scheduled-job identity:
SELECT * FROM pgaadauth_create_principal('<cycleJobIdentityName>', false, false);
GRANT nexora_decision_runtime TO "<cycleJobIdentityName>";

-- Map the App Service identity only if webhook ingress is separately approved:
SELECT * FROM pgaadauth_create_principal('<appName>', false, false);
GRANT nexora_event_ingress TO "<appName>";
```

The roles `nexora_decision_runtime` and `nexora_event_ingress` are created by the checked-in schema/DBA bootstrap and are not interchangeable. The decision runtime may read sanitized receipts and append normalization/review records. The ingress identity may only append/read webhook receipts and append audit records. Neither role can read CRM lead data, change corporate policy, or grant itself the other role.

The job obtains a PostgreSQL-scoped Entra token from its managed identity and connects with certificate-verified TLS (`sslmode=verify-full`). No database password or connection-string secret is embedded in the job definition. See [Microsoft's managed identity PostgreSQL connection guide](https://learn.microsoft.com/en-us/azure/postgresql/security/security-connect-with-managed-identity).

## GitHub webhook ingress

The App Service webhook flag is separately controlled by `enableGithubWebhook` and defaults false. If it is enabled, the API uses the App Service managed identity mapped to `nexora_event_ingress` and reads the HMAC secret by Key Vault reference. It stores only sanitized event metadata and a SHA-256 hash of the signed body; it never persists the raw GitHub payload.

**The current Bicep template does not provision the required public WAF/rate-limiting edge, custom domain, TLS certificate, or private network path to Key Vault/PostgreSQL. Therefore do not set `enableGithubWebhook=true` yet.** The local Nginx configuration rate-limits the route, but it is loopback-only and is not an Azure public edge. A production webhook requires an approved HTTPS ingress edge (for example, a WAF/reverse proxy) and verified end-to-end limits before the flag can be enabled.

The webhook secret must be generated and placed in Key Vault by an authorized operator after separate approval. The parameter `githubWebhookSecretUri` references its URI only; never put the value in the parameter file. See [GitHub engineering webhook runbook](../integrations/github-engineering-webhook.md).

## Bicep validation and safe preview

Bicep CLI v0.49.2 is pinned in CI. Build the template:

```bash
bicep build infrastructure/azure/main.bicep
```

Validate the current no-resource parameter example (not a cloud what-if):

```bash
python -c "import json; p=json.load(open('infrastructure/azure/parameters.dev.example.json')); assert p['parameters']['deployResources']['value'] is False"
```

An Azure Resource Manager what-if requires a real subscription and resource group. It is not performed here. Do not execute `az deployment group create` until the separate spending and deployment approvals are recorded.

## Remaining infrastructure gaps

The Bicep is a bootstrap skeleton, not a production Azure landing zone. It does not create a PostgreSQL Flexible Server, VNet/subnets, private endpoints, private DNS zones, ACR, custom domain, certificates, WAF/Front Door, private Key Vault access, browser Entra app registrations, or a release pipeline. The App Service source/image delivery is not wired to a live deployment. The scheduled job requires an existing digest-pinned image and private network. Budget/SKU estimates, PIPA/legal review, residency review, backup/restore tests, threat modeling, monitoring and on-call ownership remain separate gates.
