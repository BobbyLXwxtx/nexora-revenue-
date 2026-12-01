[CmdletBinding()]
param(
    [switch]$SkipCyclePreflight
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\\..")).Path
$envPath = Join-Path $repoRoot ".env"
$composeFiles = @("-f", "compose.proxy.yaml", "-f", "compose.local-full.yaml")

function New-LocalSecret {
    $bytes = New-Object byte[] 48
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}

function Invoke-DockerCompose {
    param([string[]]$Arguments)
    & docker compose @composeFiles @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed with exit code $LASTEXITCODE."
    }
}

Push-Location $repoRoot
try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker CLI is not installed."
    }
    & docker info --format '{{.ServerVersion}}' *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Engine is not running."
    }

    $values = @{}
    $existingLines = @()
    if (Test-Path -LiteralPath $envPath) {
        $existingLines = @(Get-Content -LiteralPath $envPath)
        foreach ($line in $existingLines) {
            if ($line -match '^\s*([A-Z0-9_]+)=(.*)$') {
                $values[$Matches[1]] = $Matches[2]
            }
        }
    }

    foreach ($name in @("NEXORA_LOCAL_DB_ADMIN_PASSWORD", "NEXORA_LOCAL_DECISION_PASSWORD", "NEXORA_LOCAL_CRM_PASSWORD")) {
        if (-not $values.ContainsKey($name) -or [string]::IsNullOrWhiteSpace($values[$name])) {
            $values[$name] = New-LocalSecret
        }
        if ($values[$name] -notmatch '^[A-Za-z0-9_-]{40,}$') {
            throw "$name must be a generated URL-safe secret of at least 40 characters."
        }
    }

    foreach ($name in @("NEXORA_LOCAL_CRM_ENCRYPTION_KEY", "NEXORA_LOCAL_CRM_FINGERPRINT_KEY")) {
        if (-not $values.ContainsKey($name) -or [string]::IsNullOrWhiteSpace($values[$name])) {
            $bytes = New-Object byte[] 32
            $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
            try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
            $values[$name] = [Convert]::ToBase64String($bytes)
        }
        try {
            $decoded = [Convert]::FromBase64String($values[$name])
            if ($decoded.Length -ne 32) { throw "invalid_length" }
        }
        catch {
            throw "$name must be a valid base64-encoded 32-byte key."
        }
    }

    $preserved = @($existingLines | Where-Object { $_ -notmatch '^\s*(NEXORA_LOCAL_DB_ADMIN_PASSWORD|NEXORA_LOCAL_DECISION_PASSWORD|NEXORA_LOCAL_CRM_PASSWORD|NEXORA_LOCAL_CRM_ENCRYPTION_KEY|NEXORA_LOCAL_CRM_FINGERPRINT_KEY)=' })
    $preserved += "NEXORA_LOCAL_DB_ADMIN_PASSWORD=$($values['NEXORA_LOCAL_DB_ADMIN_PASSWORD'])"
    $preserved += "NEXORA_LOCAL_DECISION_PASSWORD=$($values['NEXORA_LOCAL_DECISION_PASSWORD'])"
    $preserved += "NEXORA_LOCAL_CRM_PASSWORD=$($values['NEXORA_LOCAL_CRM_PASSWORD'])"
    $preserved += "NEXORA_LOCAL_CRM_ENCRYPTION_KEY=$($values['NEXORA_LOCAL_CRM_ENCRYPTION_KEY'])"
    $preserved += "NEXORA_LOCAL_CRM_FINGERPRINT_KEY=$($values['NEXORA_LOCAL_CRM_FINGERPRINT_KEY'])"
    Set-Content -LiteralPath $envPath -Value $preserved -Encoding ASCII

    $ignored = & git check-ignore .env
    if ($LASTEXITCODE -ne 0 -or -not $ignored) {
        throw "The local .env file is not ignored by Git. Refusing to proceed."
    }

    Invoke-DockerCompose -Arguments @("config", "--quiet")
    Invoke-DockerCompose -Arguments @("up", "--detach", "database")

    $ready = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        & docker compose @composeFiles exec -T database pg_isready -U nexora_migrator -d nexora_dev *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $ready) { throw "Local PostgreSQL did not become ready." }

    Invoke-DockerCompose -Arguments @("build", "api")

    $adminDsn = "postgresql://nexora_migrator:$($values['NEXORA_LOCAL_DB_ADMIN_PASSWORD'])@database:5432/nexora_dev"
    Invoke-DockerCompose -Arguments @(
        "run", "--rm", "--no-deps",
        "-e", "DATABASE_URL=$adminDsn",
        "api", "python", "-m", "control_plane.migrations"
    )

    $migrationCount = (& docker compose @composeFiles exec -T database psql -U nexora_migrator -d nexora_dev -Atq -c "SELECT count(*) FROM schema_migrations;").Trim()
    if ($LASTEXITCODE -ne 0 -or [int]$migrationCount -ne 18) {
        throw "Expected 18 applied SQL migrations; found $migrationCount. Service grants were not applied."
    }
    $crmTable = (& docker compose @composeFiles exec -T database psql -U nexora_migrator -d nexora_dev -Atq -c "SELECT (to_regclass('public.crm_leads') IS NOT NULL)::text;").Trim()
    if ($LASTEXITCODE -ne 0 -or $crmTable -ne "true") {
        throw "Expected CRM schema tables were not found. Service grants were not applied."
    }

    $databaseId = (& docker compose @composeFiles ps -q database).Trim()
    if (-not $databaseId) { throw "Local database container ID not found." }
    & docker cp (Join-Path $repoRoot "database\roles\bootstrap_service_roles.sql") ($databaseId + ":/tmp/bootstrap_service_roles.sql")
    if ($LASTEXITCODE -ne 0) { throw "Could not copy the reviewed service-role bootstrap SQL." }
    & docker compose @composeFiles exec -T database psql -U nexora_migrator -d nexora_dev -v ON_ERROR_STOP=1 -f /tmp/bootstrap_service_roles.sql
    if ($LASTEXITCODE -ne 0) { throw "Service-role bootstrap failed." }

    $decisionPassword = $values["NEXORA_LOCAL_DECISION_PASSWORD"]
    $loginSql = @'
DO $bootstrap$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_decision_local') THEN
        CREATE ROLE nexora_decision_local LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
    END IF;
END
$bootstrap$;
ALTER ROLE nexora_decision_local LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD '__DECISION_PASSWORD__';
GRANT nexora_decision_runtime TO nexora_decision_local;
'@.Replace("__DECISION_PASSWORD__", $decisionPassword)
    & docker compose @composeFiles exec -T database psql -U nexora_migrator -d nexora_dev -v ON_ERROR_STOP=1 -c $loginSql
    if ($LASTEXITCODE -ne 0) { throw "Dedicated decision-runtime login setup failed." }

    $crmPassword = $values["NEXORA_LOCAL_CRM_PASSWORD"]
    $crmLoginSql = @'
DO $bootstrap$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_crm_local') THEN
        CREATE ROLE nexora_crm_local LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
    END IF;
END
$bootstrap$;
ALTER ROLE nexora_crm_local LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD '__CRM_PASSWORD__';
GRANT nexora_crm_api TO nexora_crm_local;
'@.Replace("__CRM_PASSWORD__", $crmPassword)
    & docker compose @composeFiles exec -T database psql -U nexora_migrator -d nexora_dev -v ON_ERROR_STOP=1 -c $crmLoginSql
    if ($LASTEXITCODE -ne 0) { throw "Dedicated CRM database login setup failed." }

    Invoke-DockerCompose -Arguments @("up", "--detach", "api", "proxy")

    if (-not $SkipCyclePreflight) {
        Invoke-DockerCompose -Arguments @("run", "--rm", "--no-deps", "api", "python", "-m", "control_plane.continuous_cycle_cli")
    }

    Write-Host ""
    Write-Host "NEXORA local data runtime initialized." -ForegroundColor Green
    Write-Host "PostgreSQL is private to the Docker network; no database host port is published."
    Write-Host "Migrations and least-privilege service-role grants are applied."
    Write-Host "The decision cycle was preflighted once. No recurring scheduler or agent workers are created."
    Write-Host "CRM, Entra, Twilio, Outlook and GitHub webhook integrations remain disabled."
    Write-Host "Local secrets are stored only in the Git-ignored .env file."
}
finally {
    Pop-Location
}
