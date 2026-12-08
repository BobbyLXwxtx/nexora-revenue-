$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$composeFile = Join-Path $repoRoot "compose.proxy.yaml"

if (-not (Test-Path -LiteralPath $composeFile)) {
    throw "Cannot find compose.proxy.yaml. Run this script from a complete NEXORA repository checkout."
}
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI not found. Install/start Docker Desktop before stopping the preview."
}

Push-Location $repoRoot
try {
    & docker compose -f $composeFile down
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose could not stop the NEXORA preview."
    }
    Write-Host "NEXORA local preview stopped. Containers and its local network were removed; images were retained."
}
finally {
    Pop-Location
}
