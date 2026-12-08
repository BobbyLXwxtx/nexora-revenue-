[CmdletBinding()]
param()

$ErrorActionPreference = "Continue"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\\..")).Path
$composeFiles = @("-f", "compose.proxy.yaml", "-f", "compose.local-full.yaml")
$logDirectory = Join-Path $env:LOCALAPPDATA "NEXORA\\logs"
$logPath = Join-Path $logDirectory "engineering-cycle.log"
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null

function Write-CycleLog {
    param([string]$Message)
    Add-Content -LiteralPath $logPath -Value ("{0:o} {1}" -f [DateTime]::UtcNow, $Message) -Encoding UTF8
}

Push-Location $repoRoot
try {
    & docker info --format '{{.ServerVersion}}' *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-CycleLog "blocked: Docker Engine is unavailable."
        exit 2
    }

    $composeOutput = & docker compose @composeFiles up --detach database api 2>&1
    $composeExitCode = $LASTEXITCODE
    foreach ($line in $composeOutput) {
        Write-CycleLog ("compose: " + [string]$line)
    }
    if ($composeExitCode -ne 0) {
        Write-CycleLog "failed: could not ensure database and API services are running."
        exit 2
    }

    & docker compose @composeFiles exec -T database pg_isready -U nexora_migrator -d nexora_dev *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-CycleLog "blocked: local PostgreSQL is not ready."
        exit 2
    }

    $output = & docker compose @composeFiles run --rm --no-deps api python -m control_plane.continuous_cycle_cli 2>&1
    $exitCode = $LASTEXITCODE
    foreach ($line in $output) {
        Write-CycleLog ("cycle: " + [string]$line)
    }
    Write-CycleLog ("exit_code=" + $exitCode)
    exit $exitCode
}
catch {
    Write-CycleLog ("failed: " + $_.Exception.GetType().Name)
    exit 2
}
finally {
    Pop-Location
}
