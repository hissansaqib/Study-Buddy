<#
.SYNOPSIS
    Cleanly stops Study Buddy FastAPI and Vite dev processes started by start_study_buddy.ps1.
#>
$ErrorActionPreference = "Stop"

$PidFile = Join-Path $env:LOCALAPPDATA "StudyBuddy\runtime_pids.json"

if (-not (Test-Path $PidFile)) {
    Write-Host "No Study Buddy runtime PID file found at '$PidFile'. Nothing to stop."
    exit 0
}

$data = Get-Content -Path $PidFile -Raw | ConvertFrom-Json

function Stop-StudyBuddyProcessTree {
    param(
        [int]$TargetPid,
        [string]$Label,
        [string[]]$AllowedNames
    )
    if ($TargetPid -le 0) { return }
    $proc = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
    if (-not $proc) {
        Write-Host "$Label (PID $TargetPid) is already stopped."
        return
    }
    if ($AllowedNames -notcontains $proc.ProcessName.ToLowerInvariant()) {
        Write-Warning "Skipping PID $TargetPid ($($proc.ProcessName)) — does not match expected Study Buddy process."
        return
    }
    Write-Host "Stopping $Label (PID $TargetPid, $($proc.ProcessName))..."
    & taskkill /PID $TargetPid /T /F | Out-Null
}

if ($data.backend_pid) {
    Stop-StudyBuddyProcessTree -TargetPid ([int]$data.backend_pid) -Label "FastAPI backend" -AllowedNames @("python", "python3", "uvicorn")
}
if ($data.frontend_pid) {
    Stop-StudyBuddyProcessTree -TargetPid ([int]$data.frontend_pid) -Label "Vite frontend" -AllowedNames @("node", "cmd", "npm")
}

Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "Study Buddy dev servers stopped." -ForegroundColor Green
