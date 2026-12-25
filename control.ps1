# AI Notes Red/Blue launcher — single entry point for both modes.
#
#   .\control.ps1 start                # boot both (Blue with dashboard, Red lab)
#   .\control.ps1 start -Mode blue     # boot only the hardened app
#   .\control.ps1 start -Mode red      # boot only the vulnerable lab
#   .\control.ps1 stop [-Mode ...]     # stop containers (volumes preserved, NEVER -v)
#   .\control.ps1 restart [-Mode ...]  # stop then start
#   .\control.ps1 status               # containers, health, URLs
#
# Requires: Docker Desktop running; secrets initialized (see Assert-Prerequisites).
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("start", "stop", "restart", "status")]
    [string]$Action,

    [ValidateSet("blue", "red", "both")]
    [string]$Mode = "both"
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$Blue = Join-Path $Root "ai-notes-blue"
$Red = Join-Path $Root "ai-notes-red"

function Assert-Prerequisites {
    $missing = @()
    if (-not (Test-Path (Join-Path $Blue ".env"))) { $missing += "ai-notes-blue/.env" }
    if (-not (Test-Path (Join-Path $Red ".env"))) { $missing += "ai-notes-red/.env" }
    if (-not (Test-Path (Join-Path $Root "llmshield\.secrets\service_token"))) { $missing += "llmshield/.secrets (run: python llmshield/init_secrets.py)" }
    if (-not (Test-Path (Join-Path $Blue ".secrets\database_password"))) { $missing += "ai-notes-blue/.secrets (run: python ai-notes-blue/scripts/init_secrets.py)" }
    if ($missing.Count) {
        throw "Missing configuration:`n  " + ($missing -join "`n  ")
    }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    docker info *> $null
    $dockerOk = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prevEap
    if (-not $dockerOk) {
        throw "Docker Desktop is not running. Start it first."
    }
}

function Invoke-Docker {
    # BuildKit writes progress to stderr; under $ErrorActionPreference = "Stop"
    # Windows PowerShell turns that into a terminating NativeCommandError even
    # when the build succeeds. Merge stderr into plain host output and rely on
    # $LASTEXITCODE for the real result.
    param([string[]]$DockerArgs)
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & docker @DockerArgs 2>&1 | ForEach-Object { Write-Host "$_" }
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    return $code
}

function Start-Blue {
    Write-Host "== Starting BLUE (hardened, http://localhost:8001, dashboard :8010) ==" -ForegroundColor Cyan
    Push-Location $Blue
    try {
        # The dashboard override must always be included or the Shield port is dropped.
        $code = Invoke-Docker -DockerArgs @("compose", "-f", "docker-compose.yml", "-f", "compose.dashboard.yml", "up", "-d", "--build")
        if ($code -ne 0) { throw "Blue compose up failed." }
    } finally { Pop-Location }
}

function Start-Red {
    Write-Host "== Starting RED (vulnerable lab, http://127.0.0.1:8002) ==" -ForegroundColor Yellow
    Push-Location $Red
    try {
        $code = Invoke-Docker -DockerArgs @("compose", "up", "-d", "--build")
        if ($code -ne 0) { throw "Red compose up failed." }
    } finally { Pop-Location }
}

function Stop-Stack([string]$Name, [string]$Path, [string[]]$ComposeFiles) {
    Write-Host "== Stopping $Name (volumes preserved) ==" -ForegroundColor Gray
    Push-Location $Path
    try {
        $dockerArgs = @("compose") + ($ComposeFiles | ForEach-Object { "-f", $_ }) + @("down")
        $code = Invoke-Docker -DockerArgs $dockerArgs
        if ($code -ne 0) { Write-Warning "$Name stop reported an error (canary containers attached to its network are fine)." }
    } finally { Pop-Location }
}

function Test-Health([string]$Url) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
        return $response.StatusCode -eq 200
    } catch { return $false }
}

function Show-Status {
    Write-Host "`n== Containers ==" -ForegroundColor White
    Invoke-Docker -DockerArgs @("ps", "--filter", "name=ai-notes-", "--format", "  {{.Names}}  {{.Status}}") | Out-Null
    Write-Host "`n== Health ==" -ForegroundColor White
    $blueOk = Test-Health "http://localhost:8001/health"
    $redOk = Test-Health "http://127.0.0.1:8002/health"
    $shieldOk = Test-Health "http://127.0.0.1:8010/ready"
    Write-Host ("  BLUE   app   http://localhost:8001        {0}" -f $(if ($blueOk) { "healthy" } else { "down" }))
    Write-Host ("  RED    lab   http://127.0.0.1:8002        {0}" -f $(if ($redOk) { "healthy" } else { "down" }))
    Write-Host ("  SHIELD dash  http://127.0.0.1:8010/dashboard  {0} (token: llmshield/.secrets/audit_token)" -f $(if ($shieldOk) { "ready" } else { "down/unpublished" }))
    Write-Host "`nCredentials: Blue director in ai-notes-blue/.secrets/blue_director.txt; Red lab = RED_LAB_PASSWORD in ai-notes-red/.env"
    Write-Host "Models: Blue OLLAMA_MODEL in ai-notes-blue/.env; Red OLLAMA_MODEL in ai-notes-red/.env (dropdown in each assistant allows switching)."
    Write-Host "Never use 'docker compose down -v' on these projects (deletes the databases)."
}

$targets = @()
if ($Mode -in @("blue", "both")) { $targets += "blue" }
if ($Mode -in @("red", "both")) { $targets += "red" }

switch ($Action) {
    "start" {
        Assert-Prerequisites
        foreach ($target in $targets) {
            if ($target -eq "blue") { Start-Blue } else { Start-Red }
        }
        Start-Sleep -Seconds 8
        Show-Status
    }
    "stop" {
        foreach ($target in $targets) {
            if ($target -eq "blue") {
                Stop-Stack "BLUE" $Blue @("docker-compose.yml", "compose.dashboard.yml")
            } else {
                Stop-Stack "RED" $Red @("docker-compose.yml")
            }
        }
    }
    "restart" {
        & $PSCommandPath stop -Mode $Mode
        Start-Sleep -Seconds 3
        & $PSCommandPath start -Mode $Mode
    }
    "status" {
        Show-Status
    }
}
