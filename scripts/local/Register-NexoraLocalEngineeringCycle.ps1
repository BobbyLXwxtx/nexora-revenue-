[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\\..")).Path
$runnerPath = Join-Path $PSScriptRoot "Invoke-NexoraLocalEngineeringCycle.ps1"
$taskName = "NEXORA Local Engineering Cycle"

Push-Location $repoRoot
try {
    if (-not (Test-Path -LiteralPath ".env")) {
        throw "Local data runtime is not initialized. Run Initialize-NexoraLocalFull.ps1 first."
    }
    $ignored = & git check-ignore .env
    if ($LASTEXITCODE -ne 0 -or -not $ignored) {
        throw "The local .env is not Git-ignored; refusing to register the scheduler."
    }
    & docker info --format '{{.ServerVersion}}' *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Desktop must be running before registering the local scheduler."
    }
    & docker compose -f compose.proxy.yaml -f compose.local-full.yaml config --quiet
    if ($LASTEXITCODE -ne 0) {
        throw "The local Compose configuration is invalid."
    }

    $argument = '-NoProfile -ExecutionPolicy Bypass -File "' + $runnerPath + '"'
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $argument -WorkingDirectory $repoRoot
    $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15) -RepetitionDuration (New-TimeSpan -Days 365)
    $principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

    Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description "Runs the bounded, fail-closed NEXORA engineering decision cycle every 15 minutes while this Windows user is logged in." -Force | Out-Null

    Start-ScheduledTask -TaskName $taskName
    Write-Host "Registered and started: $taskName" -ForegroundColor Green
    Write-Host "Runs every 15 minutes while this Windows user is logged in and Docker Desktop is available."
    Write-Host "Logs: $env:LOCALAPPDATA\\NEXORA\\logs\\engineering-cycle.log"
    Write-Host "This schedules only the bounded decision-cycle CLI; it does not create AI workers or external action adapters."
}
finally {
    Pop-Location
}
