# NEXORA COMMAND — Microsoft Entra browser authentication

Status: MSAL Browser client source is implemented and bundled into the Nginx dashboard image. It is disabled by default. No Entra tenant, browser app registration, API scope, user assignments or live sign-in session exists.

## Flow

The dashboard is a public single-page application. It uses Microsoft Authentication Library for JavaScript (MSAL Browser) with the OAuth 2.0 authorization-code flow and PKCE. The browser receives a delegated access token for the NEXORA CRM API and sends it only to the same-origin `/api/crm/metrics` endpoint. Nginx forwards the API request to the private ASGI service.

The API independently validates the access-token signature, issuer, tenant, audience, expiry, authorized client ID (`azp`), the required delegated `scp=access_as_user` permission and known app-role claims. It then applies CRM role and record-scope rules. Browser sign-in is not a substitute for API authorization.

Microsoft references:
- [MSAL Browser overview](https://learn.microsoft.com/en-us/entra/msal/javascript/browser/about-msal-browser) — SPA authentication with authorization code + PKCE.
- [MSAL initialization](https://learn.microsoft.com/en-us/entra/msal/javascript/browser/initialization) — PublicClientApplication initialization and redirect handling.
- [MSAL configuration](https://learn.microsoft.com/en-us/entra/msal/javascript/browser/configuration) — client ID, authority, redirect URI and sessionStorage cache.
- [OAuth 2.0 authorization code flow](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow) — SPA redirect URI must be registered as type `spa` and use PKCE.

## Required Entra registrations

Use a single-tenant workforce tenant after it is provisioned and approved.

### 1. CRM API application

Create a dedicated API app registration and expose one delegated scope, for example:

```
api://<NEXORA_ENTRA_CRM_API_CLIENT_ID>/access_as_user
```

Configure the API's Application ID URI and the exact scope consistently. The API audience must match `NEXORA_ENTRA_CRM_API_CLIENT_ID` as expected by the server token validator. Define the CRM application roles documented in [the CRM API contract](crm-api.md). Assign roles to formally appointed users only, under a documented authority and access-review process.

### 2. Dashboard SPA application

Create a separate Single-page application app registration:
- Platform type: **Single-page application (SPA)**.
- Redirect URI: the exact HTTPS dashboard origin/route used in the deployed environment.
- Post-logout redirect URI: an exact registered same-origin location.
- No client secret or certificate. A browser SPA is a public client.
- Add the CRM API delegated `access_as_user` permission.
- Obtain admin consent only through the tenant's separately authorized administrator.

The SPA application (client) ID must also be included in the backend `NEXORA_ENTRA_ALLOWED_CLIENT_IDS` allowlist. Do not add unrelated application IDs.

## Runtime configuration

The Nginx container renders `/auth-config.json` at startup from environment variables. The generated file contains public application metadata only, not secrets. It is served with `Cache-Control: no-store`.

Set these values only after the Entra app registrations, redirect URIs and API scope are independently verified:

| Variable | Purpose |
|---|---|
| `NEXORA_DASHBOARD_AUTH_ENABLED` | Must remain `false` until the full identity gate is approved |
| `NEXORA_ENTRA_BROWSER_CLIENT_ID` | Public SPA application/client ID |
| `NEXORA_ENTRA_TENANT_ID` | Workforce tenant ID |
| `NEXORA_ENTRA_CRM_API_SCOPE` | Exact delegated API scope, e.g. `api://<API-APP-ID>/access_as_user` |
| `NEXORA_DASHBOARD_REDIRECT_URI` | Exact registered HTTPS redirect URI |
| `NEXORA_DASHBOARD_LOGOUT_REDIRECT_URI` | Exact registered HTTPS logout redirect URI |

The CRM API itself still requires all existing server-side configuration:
- `NEXORA_CRM_API_ENABLED=true`;
- dedicated CRM PostgreSQL login with only `nexora_crm_api`;
- `NEXORA_ENTRA_CRM_API_CLIENT_ID` set to the API audience;
- `NEXORA_ENTRA_ALLOWED_CLIENT_IDS` containing only the dashboard SPA client ID(s) approved to call the API;
- unique AES-256-GCM encryption and HMAC fingerprint keys supplied via the approved secret manager;
- live token signing keys retrieved through the tenant JWKS endpoint.

The browser configuration does not enable the backend API. The default local Compose environment keeps CRM disabled.

## Browser security

- MSAL handles authorization-code + PKCE; do not implement the raw token protocol yourself.
- Token cache is explicitly set to `sessionStorage`, not `localStorage`.
- No client secret is accepted by the browser configuration.
- Access tokens are not written to the DOM, URL, logs or application-owned storage.
- The dashboard attaches the token only to the same-origin CRM API call.
- Nginx CSP allows scripts only from the same origin and permits Entra only as a connection/frame destination needed by MSAL.
- The API remains the authority for tenant, `azp`, role and data-scope decisions.
- The dashboard must be served over HTTPS outside loopback development.
- Disable auth again immediately if the tenant, app registration, redirect URI, API scope or role assignment is suspected compromised.

## Validation checklist

Before enabling:
1. Verify the tenant, API app and SPA app IDs independently from the Entra admin portal.
2. Verify the exact CRM API audience, exposed scope and SPA redirect URI type.
3. Verify the SPA client ID is the only intended client ID in `NEXORA_ENTRA_ALLOWED_CLIENT_IDS`.
4. Verify user app-role assignments and API token claims using a dedicated test account.
5. Verify valid sign-in works; sign-out clears the MSAL session.
6. Verify an expired token is silently refreshed or requires an interactive redirect; no API call is made without a token.
7. Verify unknown tenant, audience, `azp`, role, and expired tokens are rejected by the API.
8. Verify a read-only analyst can see permitted summary metrics but cannot retrieve personal lead detail; a sales representative sees only their permitted scope.
9. Verify all error responses disclose no lead or credential information.
10. Confirm CSP, TLS, and same-origin behavior against the final production domain.

## Current limitations

The SPA implementation is code only. No Microsoft tenant, application registration, role assignment, consent, domain, TLS endpoint or user sign-in is configured. CI can build the bundle and test the fail-closed dashboard state; it cannot verify a real tenant or live sign-in. Keep the configuration disabled until the authorized tenant administrator completes the above checklist and the release board approves the identity activation.
