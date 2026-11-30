[CmdletBinding()]
param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$composeFile = Join-Path $repoRoot "compose.proxy.yaml"
$previewUrl = "http://127.0.0.1:8080"

if (-not (Test-Path -LiteralPath $composeFile)) {
    throw "Cannot find compose.proxy.yaml. Run this script from a complete NEXORA repository checkout."
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI not found. Install/start Docker Desktop with Linux containers, then rerun this script."
}

& docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Engine is not reachable. Start Docker Desktop and wait until its engine is running."
}

Push-Location $repoRoot
try {
    Write-Host "Building and starting the NEXORA loopback-only development preview..."
    & docker compose -f $composeFile up --build --detach
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed to start. Inspect with: docker compose -f compose.proxy.yaml logs"
    }

    $ready = $false
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri "$previewUrl/healthz" -UseBasicParsing -TimeoutSec 4
            if ($response.StatusCode -eq 200) {
                $ready = $true
                break
            }
        }
        catch {
            # Containers may need time for their health checks and first startup.
        }
        Start-Sleep -Seconds 2
    }

    if (-not $ready) {
        & docker compose -f $composeFile logs --tail 100
        throw "Preview did not become healthy within 90 seconds. Review the logs above before retrying."
    }

    Write-Host ""
    Write-Host "NEXORA development preview is healthy at $previewUrl" -ForegroundColor Green
    Write-Host "This is a local engineering preview only. CRM, Entra, Twilio, Outlook and GitHub webhook integrations remain disabled."
    Write-Host "Stop it with: .\scripts\preview\Stop-NexoraPreview.ps1"

    if (-not $NoBrowser) {
        Start-Process $previewUrl
    }
}
finally {
    Pop-Location
}
