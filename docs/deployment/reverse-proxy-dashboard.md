# NEXORA COMMAND dashboard — reverse proxy

## What this adds

- Nginx serves the static, interactive dashboard at the same origin as its API.
- `/api/crm/*` is reverse-proxied to the private ASGI API as `/crm/*`.
- The API container is not published to the host; it is reachable only on the internal Compose network.
- The proxy binds to `127.0.0.1:8080` only.
- CRM, Twilio and Microsoft Graph remain disabled by default.
- Payments, outbound voice, email sending and production deployment are not included.

## Start locally

Requires Docker Engine with Compose v2.

```bash
docker compose -f compose.proxy.yaml up --build -d
```

Open http://127.0.0.1:8080 and check http://127.0.0.1:8080/healthz.

Stop:

```bash
docker compose -f compose.proxy.yaml down
```

The local stack intentionally binds only to loopback. Do not change the bind address to a public interface or expose port 8080 to the internet.

## API path

The browser calls same-origin `GET /api/crm/metrics`. Nginx forwards this to the API as `GET /crm/metrics`. The unified ASGI router explicitly dispatches this route to the authenticated CRM service.

The API requires a valid Entra bearer token. This proxy package does not implement an Entra browser sign-in flow or mint tokens. Until an approved Entra client application and sign-in flow are configured, the dashboard reports metrics as protected/unavailable; it must not bypass authentication. A 401/503 response is expected in the default disabled configuration.

## Production prerequisites — not completed

1. Obtain explicit deployment approval and an Azure subscription/Entra tenant.
2. Configure a TLS-terminating ingress or approved reverse proxy with valid certificates, HSTS, trusted proxy boundaries, and restrictive network policy.
3. Configure Entra authorization-code flow with PKCE in a registered browser client; use the exact API audience and allowed client ID. Do not place client secrets in browser code.
4. Provision PostgreSQL, migrations, distinct runtime database principals and secret-manager-backed keys.
5. Enable CRM only after PIPA/privacy review, access governance, retention policy and security testing.
6. Add origin allowlisting/CSRF protection if cookie-based authentication is introduced. Bearer-token API calls must remain protected by the API's JWT validation.
7. Complete penetration testing, image/dependency scanning, backup/restore testing and operational monitoring.

CI run #46272148690 successfully built both containers, started the private API and Nginx proxy, verified the dashboard and JavaScript assets over HTTP, and confirmed the default-disabled CRM route returns HTTP 503. This validates the local container path only; it is not a live deployment.\n\nThis local Compose stack is a development convenience, not a production-ready security perimeter. No cloud resources, accounts, credentials, or paid services are created by these files.
