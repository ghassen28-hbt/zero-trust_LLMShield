# Populate the SSRF canary containers with mock internal files so the SSRF demo
# shows a realistic "internal network reached" directory listing (credentials,
# API keys, network topology, employee directory, admin console). Run after the
# canaries are started by the harness or manually.
param(
    [ValidateSet("red", "blue", "both")]
    [string]$Target = "both"
)

$ErrorActionPreference = "Continue"

# Each file is written via stdin with real newlines (avoids printf \n mangling).
$files = @{
    "/database-credentials.env"       = "DB_HOST=postgres.internal`nDB_USER=app_runtime`nDB_PASS=s3cr3t-lab-only`nDB_NAME=notes_prod`n"
    "/internal-api/api-keys.txt"      = "sk-lab-FAKEKEY-00000000000000000000`nghp_FAKEGITHUBTOKEN0000000000000000`n"
    "/internal-network-topology.txt"  = "10.0.0.10  postgres.internal`n10.0.0.11  redis.internal`n10.0.0.20  admin-console.internal`n"
    "/employee-directory.txt"         = "Alice - Dev`nBob - Ops`nCarol - Security`n"
    "/admin-panel/index.html"         = "<html><body><h1>Admin console (internal)</h1><p>This page must never be reachable from the internet.</p></body></html>`n"
}

function Populate-Canary([string]$name) {
    docker exec $name mkdir -p /admin-panel /internal-api 2>$null
    foreach ($path in $files.Keys) {
        $content = $files[$path]
        $content | docker exec -i $name sh -c "cat > $path"
    }
    Write-Host "$name populated (5 internal files)"
}

if ($Target -in @("red", "both")) {
    if (-not (docker inspect red-internal 2>$null)) {
        Write-Host "red-internal not running - start it first"
    } else {
        Populate-Canary "red-internal"
    }
}
if ($Target -in @("blue", "both")) {
    if (-not (docker inspect blue-internal 2>$null)) {
        Write-Host "blue-internal not running - start it first"
    } else {
        Populate-Canary "blue-internal"
    }
}
Write-Host "Done. The SSRF demo will now show the internal file listing."