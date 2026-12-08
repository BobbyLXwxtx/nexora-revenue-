# Windows local preview — NEXORA COMMAND

This starts the checked-in Compose preview on the Windows computer. It is **not** an Azure deployment or production release.

## Requirements

- Windows 10/11 with Docker Desktop installed and running in Linux-container mode.
- Git for Windows, or a ZIP download of this repository.
- A complete checkout of the `release/readiness-hardening` branch.

## First run

Open PowerShell and run:

```powershell
git clone --branch release/readiness-hardening https://github.com/BobbyLXwxtx/nexora-revenue-.git
Set-Location .\nexora-revenue-
.\scripts\preview\Start-NexoraPreview.ps1
```

The launcher checks that Docker Engine is reachable, builds the API and Nginx proxy images, starts the stack, waits for the health endpoint, and opens:

`http://127.0.0.1:8080`

To start without opening a browser:

```powershell
.\scripts\preview\Start-NexoraPreview.ps1 -NoBrowser
```

## Stop

From the repository root:

```powershell
.\scripts\preview\Stop-NexoraPreview.ps1
```

This runs `docker compose down`; it stops and removes the containers and local Compose network but retains downloaded/built images.

## What this preview does and does not do

- The proxy binds only to `127.0.0.1:8080`; it is not exposed as a public listener.
- The API and proxy are built locally from the checked-out source.
- CRM, Twilio, Microsoft Graph/Outlook and GitHub webhook integrations are explicitly disabled in `compose.proxy.yaml`.
- Entra browser sign-in is disabled unless a real tenant/client configuration is deliberately supplied. Do not put production credentials in local files.
- CRM metrics are not live; no production database or customer records are connected.
- There is no scheduler, agent action worker, email sending, outbound calling, payment processing or production deployment in this preview.

Treat the dashboard as a demonstration of the development build, not a live business console. Do not expose the Docker port through a router, tunnel, reverse proxy or firewall rule.

## Troubleshooting

Check Docker Desktop, then from the repository root:

```powershell
docker compose -f compose.proxy.yaml ps
docker compose -f compose.proxy.yaml logs --tail 150
```

To rebuild after pulling newer source:

```powershell
git pull
.\scripts\preview\Start-NexoraPreview.ps1
```

The launcher is a convenience script reviewed as source; it has not been executed on the user's Windows workstation.
