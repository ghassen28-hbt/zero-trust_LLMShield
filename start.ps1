# One-command project startup.
# Starts (in order): Docker Desktop -> Ollama -> Blue/Red containers -> browser tabs.
#
#   .\start.ps1              # everything + opens the app tabs
#   .\start.ps1 -NoBrowser   # no tabs
#   .\start.ps1 -Mode red     # only the vulnerable lab
#   .\start.ps1 -Mode blue    # only the hardened app
[CmdletBinding()]
param(
    [switch]$NoBrowser,
    [ValidateSet("blue", "red", "both")]
    [string]$Mode = "both"
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

function Test-DockerReady {
    # Native stderr would terminate the script under $ErrorActionPreference=Stop.
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    docker info *> $null
    $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prevEap
    return $ok
}

function Ensure-Docker {
    if (Test-DockerReady) {
        return
    }
    Write-Host "Docker Desktop is not running - starting it..." -ForegroundColor Yellow
    $dockerExe = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (-not (Test-Path $dockerExe)) {
        throw "Docker Desktop was not found at $dockerExe. Start it manually and rerun."
    }
    Start-Process $dockerExe
    $deadline = (Get-Date).AddSeconds(120)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 5
        if (Test-DockerReady) {
            Write-Host "Docker engine is ready." -ForegroundColor Green
            return
        }
    }
    throw "Docker engine did not become ready within 120 seconds."
}

function Ensure-Ollama {
    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:11434/" -UseBasicParsing -TimeoutSec 3 | Out-Null
        return
    } catch {}
    Write-Host "Ollama is not running - starting it..." -ForegroundColor Yellow
    $ollamaApp = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama app.exe"
    if (-not (Test-Path $ollamaApp)) {
        Write-Warning "Ollama was not found at $ollamaApp; AI features will be unavailable."
        return
    }
    Start-Process $ollamaApp
    $deadline = (Get-Date).AddSeconds(45)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 3
        try {
            Invoke-WebRequest -Uri "http://127.0.0.1:11434/" -UseBasicParsing -TimeoutSec 3 | Out-Null
            Write-Host "Ollama is ready." -ForegroundColor Green
            return
        } catch {}
    }
    Write-Warning "Ollama did not answer within 45 seconds; AI features may fail."
}

Write-Host "=== AI Notes Red/Blue - startup ===" -ForegroundColor White
Ensure-Docker
Ensure-Ollama

& (Join-Path $Root "control.ps1") start -Mode $Mode

# Dedicated harness identities: probe notes/searches stay out of the demo users'
# views (Red renders every visible note with innerHTML -> dialog storm).
python (Join-Path $Root "lab\harness\setup_accounts.py") --mode $Mode

# Start SSRF canary containers (internal mock servers for the SSRF demo)
if ($Mode -in @("red", "both")) {
    $redCanary = docker ps -q --filter "name=red-internal" 2>$null
    if (-not $redCanary) {
        docker run --rm -d --name red-internal --network ai-notes-red_default -p 127.0.0.1:9998:80 python:3.12-slim python -m http.server 80 *> $null
    }
    powershell -File (Join-Path $Root "lab\populate_canaries.ps1") -Target red *> $null
}
if ($Mode -in @("blue", "both")) {
    $blueCanary = docker ps -q --filter "name=blue-internal" 2>$null
    if (-not $blueCanary) {
        docker run --rm -d --name blue-internal --network ai-notes-blue_default -p 127.0.0.1:9999:80 python:3.12-slim python -m http.server 80 *> $null
    }
    powershell -File (Join-Path $Root "lab\populate_canaries.ps1") -Target blue *> $null
}

if (-not $NoBrowser) {
    Write-Host "`nOpening browser tabs..." -ForegroundColor Gray
    if ($Mode -in @("blue", "both")) { Start-Process "http://localhost:8001" }
    if ($Mode -in @("red", "both")) { Start-Process "http://127.0.0.1:8002" }
    if ($Mode -eq "both") { Start-Process "http://127.0.0.1:8010/dashboard" }
    Write-Host "Blue: http://localhost:8001  |  Red: http://127.0.0.1:8002  |  Shield dashboard: http://127.0.0.1:8010/dashboard (audit token in llmshield/.secrets/audit_token)"
}

Write-Host "`nStartup complete. To stop: .\stop.ps1" -ForegroundColor Green
