<#
.SYNOPSIS
    One-click local launcher for Study Buddy (Ollama + Podman + Alembic + FastAPI + Vite).
#>
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$VenvPython = Join-Path $env:LOCALAPPDATA "StudyBuddy\venv\Scripts\python.exe"
$StateDir = Join-Path $env:LOCALAPPDATA "StudyBuddy"
$PidFile = Join-Path $StateDir "runtime_pids.json"
$OllamaUrl = if ($env:STUDY_BUDDY_OLLAMA_BASE_URL) { $env:STUDY_BUDDY_OLLAMA_BASE_URL.TrimEnd("/") } else { "http://127.0.0.1:11434" }
$TargetModel = if ($env:STUDY_BUDDY_OLLAMA_MODEL) { $env:STUDY_BUDDY_OLLAMA_MODEL } else { "qwen2.5-coder:3b" }

Write-Host "=== Study Buddy Local Launcher ===" -ForegroundColor Cyan

# 1. Verify venv Python
if (-not (Test-Path $VenvPython)) {
    Write-Error "Backend virtual environment not found at '$VenvPython'. See README.md for setup."
}

# 2. Check / start Ollama
Write-Host "[1/5] Checking local Ollama ($OllamaUrl)..."
$ollamaUp = $false
$tagsResp = $null
try {
    $tagsResp = Invoke-RestMethod -Uri "$OllamaUrl/api/tags" -TimeoutSec 3
    $ollamaUp = $true
} catch {
    $ollamaUp = $false
}

if (-not $ollamaUp) {
    $ollamaExe = "D:\Ollama\ollama.exe"
    if (-not (Test-Path $ollamaExe)) {
        $cmd = Get-Command "ollama" -ErrorAction SilentlyContinue
        if ($cmd) { $ollamaExe = $cmd.Source } else { $ollamaExe = $null }
    }
    if ($ollamaExe) {
        Write-Host "      Starting Ollama server ($ollamaExe serve)..."
        Start-Process -FilePath $ollamaExe -ArgumentList "serve" -WindowStyle Hidden | Out-Null
        for ($i = 0; $i -lt 15; $i++) {
            Start-Sleep -Seconds 1
            try {
                $tagsResp = Invoke-RestMethod -Uri "$OllamaUrl/api/tags" -TimeoutSec 2
                $ollamaUp = $true
                break
            } catch { }
        }
    }
}

if ($ollamaUp) {
    Write-Host "      Ollama is listening." -ForegroundColor Green
    $installedModels = @()
    if ($tagsResp -and $tagsResp.models) {
        $installedModels = @($tagsResp.models | ForEach-Object { $_.name })
    }
    $normTarget = if ($TargetModel -match ":") { $TargetModel } else { "${TargetModel}:latest" }
    $hasModel = ($installedModels -contains $TargetModel) -or ($installedModels -contains $normTarget)
    if ($hasModel) {
        Write-Host "      Configured model '$TargetModel' is installed." -ForegroundColor Green
    } else {
        Write-Warning "Configured model '$TargetModel' is NOT installed. Run: ollama pull $TargetModel"
    }
} else {
    Write-Warning "Ollama is not reachable at $OllamaUrl. AI Tutor will fall back to deterministic responses where supported."
}

# 3. Check / start Podman VM
Write-Host "[2/5] Checking Podman sandbox VM..."
$podmanExe = $null
$podmanCmd = Get-Command "podman" -ErrorAction SilentlyContinue
if ($podmanCmd) {
    $podmanExe = $podmanCmd.Source
} elseif (Test-Path "C:\Program Files\RedHat\Podman\podman.exe") {
    $podmanExe = "C:\Program Files\RedHat\Podman\podman.exe"
}

if ($podmanExe) {
    $machineLines = & $podmanExe machine list --format "{{.Name}} {{.Running}}" 2>$null
    $defaultLine = $machineLines | Where-Object { $_ -match "^podman-machine-default\s+" } | Select-Object -First 1
    if ($defaultLine -and $defaultLine -match "\btrue\b") {
        Write-Host "      podman-machine-default is running." -ForegroundColor Green
    } else {
        Write-Host "      Starting podman-machine-default..."
        & $podmanExe machine start
        if ($LASTEXITCODE -eq 0) {
            Write-Host "      podman-machine-default started." -ForegroundColor Green
        } else {
            Write-Warning "Failed to start podman-machine-default. Coding Lab execution will remain fail-closed."
        }
    }
} else {
    Write-Warning "Podman CLI not found. Coding Lab execution will remain fail-closed."
}

# 4. Run Alembic migrations
Write-Host "[3/5] Applying database migrations (alembic upgrade head)..."
Push-Location $BackendDir
try {
    & $VenvPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw "Alembic upgrade head failed with exit code $LASTEXITCODE."
    }
} finally {
    Pop-Location
}

# 5. Start FastAPI backend & Vite frontend
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null

Write-Host "[4/5] Starting FastAPI backend on http://127.0.0.1:8000 ..."
$backendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $BackendDir `
    -PassThru

Write-Host "[5/5] Starting Vite frontend on http://127.0.0.1:5173 ..."
$npmCmd = (Get-Command "npm.cmd" -ErrorAction SilentlyContinue)
if (-not $npmCmd) { $npmCmd = Get-Command "npm" -ErrorAction Stop }
$frontendProc = Start-Process -FilePath $npmCmd.Source `
    -ArgumentList "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173" `
    -WorkingDirectory $FrontendDir `
    -PassThru

$pidRecord = @{
    started_at_utc = (Get-Date).ToUniversalTime().ToString("o")
    backend_pid    = $backendProc.Id
    frontend_pid   = $frontendProc.Id
}
$pidRecord | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

Write-Host ""
Write-Host "Study Buddy is starting!" -ForegroundColor Green
Write-Host "  Frontend: http://127.0.0.1:5173"
Write-Host "  Backend:  http://127.0.0.1:8000/api/health"
Write-Host "  Stop:     .\stop_study_buddy.ps1"
