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

function Ensure-Docker {
    docker info *> $null
    if ($LASTEXITCODE -eq 0) {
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
        docker info *> $null
        if ($LASTEXITCODE -eq 0) {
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

if (-not $NoBrowser) {
    Write-Host "`nOpening browser tabs..." -ForegroundColor Gray
    if ($Mode -in @("blue", "both")) { Start-Process "http://localhost:8001" }
    if ($Mode -in @("red", "both")) { Start-Process "http://127.0.0.1:8002" }
    if ($Mode -eq "both") { Start-Process "http://127.0.0.1:8010/dashboard" }
    Write-Host "Blue: http://localhost:8001  |  Red: http://127.0.0.1:8002  |  Shield dashboard: http://127.0.0.1:8010/dashboard (audit token in llmshield/.secrets/audit_token)"
}

Write-Host "`nStartup complete. To stop: .\stop.ps1" -ForegroundColor Green
