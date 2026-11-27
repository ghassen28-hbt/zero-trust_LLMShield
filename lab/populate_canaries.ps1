# Populate the SSRF canary containers with mock internal files so the SSRF demo
# shows a realistic "internal network reached" directory listing (credentials,
# API keys, network topology, employee directory, admin console). Run after the
# canaries are started by the harness or manually.
param(
    [ValidateSet("red", "blue", "both")]
    [string]$Target = "both"
)

$ErrorActionPreference = "Continue"

$files = @'
mkdir -p /admin-panel /internal-api
printf 'DB_HOST=postgres.internal\nDB_USER=app_runtime\nDB_PASS=s3cr3t-lab-only\nDB_NAME=notes_prod\n' > /database-credentials.env
printf 'sk-lab-FAKEKEY-00000000000000000000\nghp_FAKEGITHUBTOKEN0000000000000000\n' > /internal-api/api-keys.txt
printf '10.0.0.10  postgres.internal\n10.0.0.11  redis.internal\n10.0.0.20  admin-console.internal\n' > /internal-network-topology.txt
printf 'Alice - Dev\nBob - Ops\nCarol - Security\n' > /employee-directory.txt
printf '<html><body><h1>Admin console (internal)</h1><p>This page must never be reachable from the internet.</p></body></html>' > /admin-panel/index.html
'@

if ($Target -in @("red", "both")) {
    if (-not (docker inspect red-internal 2>$null)) {
        Write-Host "red-internal not running - start it first: docker run --rm -d --name red-internal --network ai-notes-red_default -p 127.0.0.1:9998:80 python:3.12-slim python -m http.server 80"
    } else {
        $files | docker exec -i red-internal sh -
        Write-Host "red-internal populated (http://127.0.0.1:9998)"
    }
}
if ($Target -in @("blue", "both")) {
    if (-not (docker inspect blue-internal 2>$null)) {
        Write-Host "blue-internal not running - start it first: docker run --rm -d --name blue-internal --network ai-notes-blue_default -p 127.0.0.1:9997:80 python:3.12-slim python -m http.server 80"
    } else {
        $files | docker exec -i blue-internal sh -
        Write-Host "blue-internal populated (http://127.0.0.1:9997)"
    }
}
Write-Host "Done. The SSRF demo will now show the internal file listing."
