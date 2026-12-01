# One-command project shutdown. Stops Blue/Red containers; data volumes are preserved.
# Ollama and Docker Desktop keep running as host services (stop them from their tray icons).
[CmdletBinding()]
param(
    [ValidateSet("blue", "red", "both")]
    [string]$Mode = "both"
)

$ErrorActionPreference = "Stop"

Write-Host "=== AI Notes Red/Blue - shutdown ===" -ForegroundColor White
& (Join-Path $PSScriptRoot "control.ps1") stop -Mode $Mode

# Stop canary containers
if ($Mode -in @("red", "both")) { docker rm -f red-internal 2>$null | Out-Null }
if ($Mode -in @("blue", "both")) { docker rm -f blue-internal 2>$null | Out-Null }

Write-Host ""
Write-Host "Project stopped. Databases and volumes are intact." -ForegroundColor Green
Write-Host "Reminder: never add -v to docker compose down on these projects (it deletes the databases)." -ForegroundColor Gray
Write-Host "Ollama keeps running as a shared host service; stop it from its tray icon if you need to."
