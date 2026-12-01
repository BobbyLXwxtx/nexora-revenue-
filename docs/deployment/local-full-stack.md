# NEXORA local full-stack data runtime

This optional local-only overlay adds PostgreSQL 16 to the already running loopback dashboard. It does not expose PostgreSQL on the Windows host and does not enable the CRM, Microsoft Entra, Twilio, Outlook or GitHub webhook integrations.

## Initialize

From the repository root, run the initializer in PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\local\\Initialize-NexoraLocalFull.ps1
```

The script:
- creates/reuses high-entropy URL-safe local database administrator and decision-runtime passwords in the Git-ignored `.env`;
- starts PostgreSQL 16 on the internal Compose network only;
- applies the 18 checksum-verified SQL migrations;
- applies the reviewed least-privilege service-role bootstrap;
- creates distinct non-privileged decision-runtime and CRM API logins, each with exactly one matching service-role membership;
- configures the API container with the decision-runtime DSN; and
- invokes the one-shot decision CLI once as a connectivity/permission preflight.

It does not print credentials. Never upload or commit `.env`. The migration administrator credential is used only for the one-shot migration command, not stored in the API container.

## What becomes available

- Persistent local PostgreSQL database and the schema for CRM, consent/draft governance, audit, decisions, engineering observations, and the work-item ledger.
- A dedicated restricted database identity for the decision cycle.
- A separate restricted CRM database identity and local AES-256-GCM/HMAC key material, ready for Entra-backed CRM activation.
- The ability to enqueue authorized engineering observations and run bounded decision cycles when valid, policy-bound observations exist.

The preflight cycle normally finds an empty queue. It does not instantiate AI agents or prove that a worker swarm is operating.

To schedule the bounded decision cycle every 15 minutes while your Windows user is logged in, run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\local\\Register-NexoraLocalEngineeringCycle.ps1
```

The task uses the current Windows user's interactive session, starts only the database/API services it needs, verifies PostgreSQL readiness, and writes non-secret logs under `%LOCALAPPDATA%\\NEXORA\\logs`. It processes only already-authorized, version-bound observations; it is not an AI agent worker pool.

## What remains intentionally disabled

The CRM API still requires a real Microsoft Entra tenant, browser/API registrations, delegated scope, role assignments, an approved user directory and human identity validation. Local CRM database credentials and 32-byte encryption/fingerprint keys are prepared, but the API remains disabled until Entra configuration and staff authorization are complete. CRM activation must not be simulated with a caller-supplied identity or a shared administrator DSN.

Twilio inbound voice requires a real account/number and approved public HTTPS webhook endpoint. Outlook draft mode requires tenant app consent, a restricted mailbox, recipient consent/suppression controls and the separately configured draft runtime. GitHub webhook ingress requires an approved secret, public HTTPS/WAF edge and event-source activation.

There is no hosted 15-minute scheduler, persistent agent worker pool, event bus, code-generation action adapter, autonomous merge/deploy handler, outbound voice/email/SMS, payment action, or customer-commitment handler in the current product. Do not describe the platform as a running 50+ agent enterprise.

## Verify

```powershell
docker compose -f compose.proxy.yaml -f compose.local-full.yaml ps
docker compose -f compose.proxy.yaml -f compose.local-full.yaml exec -T database pg_isready -U nexora_migrator -d nexora_dev
docker compose -f compose.proxy.yaml -f compose.local-full.yaml run --rm --no-deps api python -m control_plane.continuous_cycle_cli
```

Open the dashboard at `http://127.0.0.1:8080`.

## Stop / reset

Stop containers but retain database data:

```powershell
docker compose -f compose.proxy.yaml -f compose.local-full.yaml down
```

A destructive reset (deletes the local database volume and all local data) is:

```powershell
docker compose -f compose.proxy.yaml -f compose.local-full.yaml down --volumes
```

Do not run the reset command unless you intentionally want to delete local data.
