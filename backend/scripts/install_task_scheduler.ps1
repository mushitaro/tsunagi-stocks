# Register two scheduled tasks at logon:
#   1. moomoo OpenD GUI (hidden window)
#   2. TSUNAGI-STOCK Engine (FastAPI + tray)
#
# Usage (in PowerShell as the *target user* — admin not required):
#   powershell -ExecutionPolicy Bypass -File install_task_scheduler.ps1

$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path "$PSScriptRoot\..\..").Path
$pythonw = Join-Path $repoRoot ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) {
    Write-Host "pythonw.exe not found at $pythonw — falling back to system pythonw"
    $pythonw = "pythonw.exe"
}

$opendExe = "$env:APPDATA\moomoo_OpenD\moomoo_OpenD.exe"
if (-not (Test-Path $opendExe)) {
    Write-Host "WARNING: OpenD GUI not found at $opendExe"
    Write-Host "Install it first via /install-moomoo-opend before scheduling."
}

# Task 1: OpenD (Hidden setting + Qt 'remember window state' keeps it tucked away)
if (Test-Path $opendExe) {
    if (Get-ScheduledTask -TaskName "TSUNAGI OpenD" -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName "TSUNAGI OpenD" -Confirm:$false
    }
    $action1 = New-ScheduledTaskAction -Execute $opendExe `
        -WorkingDirectory (Split-Path $opendExe)
    $trigger1 = New-ScheduledTaskTrigger -AtLogOn
    $settings1 = New-ScheduledTaskSettingsSet `
        -StartWhenAvailable -DontStopOnIdleEnd `
        -ExecutionTimeLimit (New-TimeSpan -Days 0) `
        -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 5) `
        -Hidden
    $principal1 = New-ScheduledTaskPrincipal `
        -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
    Register-ScheduledTask -TaskName "TSUNAGI OpenD" `
        -Action $action1 -Trigger $trigger1 `
        -Settings $settings1 -Principal $principal1 `
        -Description "moomoo OpenD GUI (auto-start hidden)" | Out-Null
    Write-Host "Registered: TSUNAGI OpenD"
}

# Task 2: Engine (delayed 15s so OpenD has time to come up)
if (Get-ScheduledTask -TaskName "TSUNAGI Engine" -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName "TSUNAGI Engine" -Confirm:$false
}
$action2 = New-ScheduledTaskAction -Execute $pythonw `
    -Argument "-m tsunagi.main" -WorkingDirectory $repoRoot
$trigger2 = New-ScheduledTaskTrigger -AtLogOn
$trigger2.Delay = "PT15S"
$settings2 = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable -DontStopOnIdleEnd `
    -ExecutionTimeLimit (New-TimeSpan -Days 0) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 5) `
    -Hidden
$principal2 = New-ScheduledTaskPrincipal `
    -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
Register-ScheduledTask -TaskName "TSUNAGI Engine" `
    -Action $action2 -Trigger $trigger2 `
    -Settings $settings2 -Principal $principal2 `
    -Description "TSUNAGI-STOCK FastAPI engine + tray" | Out-Null
Write-Host "Registered: TSUNAGI Engine"

Write-Host ""
Write-Host "Done. To start without rebooting:"
Write-Host "  Start-ScheduledTask -TaskName 'TSUNAGI OpenD'"
Write-Host "  Start-ScheduledTask -TaskName 'TSUNAGI Engine'"
Write-Host ""
Write-Host "Status:  Get-ScheduledTask -TaskName 'TSUNAGI*' | Get-ScheduledTaskInfo"
