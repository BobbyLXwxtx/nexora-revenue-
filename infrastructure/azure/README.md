# Azure infrastructure baseline

## Status

Design and Infrastructure-as-Code only. No Azure subscription or Entra tenant is connected, and no Azure resource has been created. The Bicep entry point defaults to `deployResources=false`; a normal deployment with the checked-in example parameters creates no resources.

## Baseline

- Candidate region: Canada Central. This is not a guarantee of Alberta-only data residency. Confirm each service's data location, backups, telemetry, support access, and subprocessors before storing personal information.
- Hosting: Linux App Service with HTTPS-only, TLS 1.2 minimum, FTPS disabled, system-assigned managed identity.
- Secrets: Key Vault with RBAC, soft delete, and purge protection. No secrets or Key Vault values are provisioned by this template.
- Observability: Log Analytics workspace and Application Insights.
- Twilio: disabled by default in App Service settings.
- Payments: no payment resources, credentials, endpoints, or billing actions.

## Safe workflow

1. Obtain an Azure subscription and Microsoft Entra tenant through separately authorized account setup.
2. Review current regional availability, service terms, PIPA requirements, data residency, and a written cost estimate.
3. Create a dedicated resource group only after spending approval.
4. Keep `deployResources=false` for validation and inspect the template.
5. Run Azure Resource Manager **what-if** with the example parameter file. It should report no resource changes while the flag is false.
6. Only after a separate written spending/deployment authorization, set `deployResources=true`, review the exact SKU and estimate, and deploy the reviewed template.
7. Before production, add private networking/private endpoints, database private access, managed identity RBAC assignments, restricted Key Vault network access, backup/restore validation, alerting, and an approved release pipeline.

Example commands (not executed):

```powershell
az bicep build --file infrastructure/azure/main.bicep
az deployment group what-if --resource-group <approved-resource-group> --template-file infrastructure/azure/main.bicep --parameters @infrastructure/azure/parameters.dev.example.json
```

Do not run a deployment command until the required spending and deployment approvals are separately granted.

## Important implementation gaps

This is a starter hosting baseline, not a complete production network architecture. It does not create PostgreSQL, private endpoints, Entra app registrations, custom domains, certificates, DNS, or production role assignments. The app package/image and application settings are not wired to a live deployment. The App Service plan SKU is a cost-bearing choice and must be re-estimated before use. Region selection is a candidate only.
