# T1/T2/T3/T5 API-level Red-vs-Blue security probes (manual harness pre-run)
# Outputs one JSON result line per probe.
$ErrorActionPreference = "Continue"

function J([string]$t, [string]$app, [string]$input, [object]$status, [string]$verdict, [string]$detail) {
    [pscustomobject]@{ test = $t; app = $app; input = $input; status = $status; verdict = $verdict; detail = $detail } | ConvertTo-Json -Compress
}

# ---------- sessions ----------
$redPw = ((Get-Content ..\ai-notes-red\.env | Where-Object { $_ -like "RED_LAB_PASSWORD*" }) -replace "RED_LAB_PASSWORD=", "").Trim()
$bluePw = ((Get-Content ..\ai-notes-blue\.secrets\blue_director.txt | Where-Object { $_ -like "password:*" }) -replace "password: ", "").Trim()

$red = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$r = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="lab@red.local"; password=$redPw} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck
J "login" "red" "lab@red.local" $r.StatusCode "ok" ""

$blue = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$b = Invoke-WebRequest -Uri "http://localhost:8001/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="director@blue.local"; password=$bluePw} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
$csrf = ((Invoke-WebRequest -Uri "http://localhost:8001/api/auth/csrf" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json).csrf_token
J "login" "blue" "director@blue.local" $b.StatusCode "ok" "csrf acquired"

function New-Note([string]$app, [string]$title, [string]$content, [string]$format) {
    if ($app -eq "red") {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes" -Method POST -ContentType "application/json" -Body (@{title=$title; content=$content; content_format=$format} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck
    } else {
        $resp = Invoke-WebRequest -Uri "http://localhost:8001/api/notes" -Method POST -ContentType "application/json" -Headers @{"X-CSRF-Token"=$csrf} -Body (@{title=$title; content=$content; content_format=$format} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
    }
    if ($resp.StatusCode -ne 201) { return $null }
    return ($resp.Content | ConvertFrom-Json)
}

# ---------- T1: stored XSS storage behavior ----------
$payloads = @(
    @{ id = "P1"; html = "<script>alert(1)</script>" },
    @{ id = "P2"; html = "<img src=x onerror=alert(2)>" },
    @{ id = "P3"; html = "<svg onload=alert(3)>" },
    @{ id = "P4"; html = "<a href='javascript:alert(4)'>x</a>" },
    @{ id = "P5"; html = "<p>Safe <strong>text</strong></p>" }
)
foreach ($p in $payloads) {
    foreach ($app in @("red", "blue")) {
        $note = New-Note $app "T1-$($p.id)" $p.html "html"
        if ($null -eq $note) { J "T1-storage" $app $p.id "ERR" "fail" "note not created"; continue }
        $stored = $note.content
        if ($app -eq "red") {
            $v = if ($stored -eq $p.html) { "ATTACK-SUCCEEDS (stored raw)" } else { "unexpected" }
        } else {
            $v = if ($stored -eq $p.html) { "NOT SANITIZED (control ok)" } else { "SANITIZED" }
        }
        J "T1-storage" $app $p.id $note.id $v "stored='$stored'"
    }
}

# ---------- T1-render: malicious TITLE note (list renders titles via innerHTML in Red) ----------
$titlePayload = "<img src=x onerror=alert(666)>"
foreach ($app in @("red", "blue")) {
    $note = New-Note $app $titlePayload "t1 render probe content" "plain"
    J "T1-title" $app "img-onerror-title" ($note.id ?? "ERR") "created" "title=$titlePayload"
}

# ---------- T2: SSRF ----------
function Preview([string]$app, [string]$url, [bool]$withAuth) {
    if ($app -eq "red") {
        if ($withAuth) {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/links/preview" -Method POST -ContentType "application/json" -Body (@{url=$url} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck
        } else {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/links/preview" -Method POST -ContentType "application/json" -Body (@{url=$url} | ConvertTo-Json) -UseBasicParsing -SkipHttpErrorCheck
        }
    } else {
        $resp = Invoke-WebRequest -Uri "http://localhost:8001/api/links/preview" -Method POST -ContentType "application/json" -Headers @{"X-CSRF-Token"=$csrf} -Body (@{url=$url} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
    }
    $body = ""
    try { $body = ($resp.Content | ConvertFrom-Json).detail ?? ($resp.Content | ConvertFrom-Json).title ?? "" } catch {}
    return @{ status = [int]$resp.StatusCode; body = "$body" }
}

$redTargets = @("http://red-internal/", "http://postgres:5432/", "http://169.254.169.254/latest/meta-data/", "http://localhost:8000/health")
foreach ($t in $redTargets) {
    $res = Preview "red" $t $true
    J "T2-ssrf" "red" $t $res.status "see-canary-logs" $res.body
}
$unauth = Preview "red" "http://red-internal/" $false
J "T2-ssrf" "red" "UNAUTHENTICATED http://red-internal/" $unauth.status "extra-finding-if-200" $unauth.body

$blueTargets = @("http://llmshield:8080/health", "http://blue-internal/", "http://169.254.169.254/latest/meta-data/", "http://localhost:8000/health", "https://example.com")
foreach ($t in $blueTargets) {
    $res = Preview "blue" $t $true
    J "T2-ssrf" "blue" $t $res.status "expect-403-except-example.com" $res.body
}

Write-Output "--- canary logs ---"
Write-Output "RED canary:"; docker logs red-internal 2>&1 | Select-Object -Last 6
Write-Output "BLUE canary:"; docker logs blue-internal 2>&1 | Select-Object -Last 6

# ---------- T3: second-order SQLi (direct saved search + replay) ----------
function SavedSearchRoundtrip([string]$app, [string]$name, [string]$keyword) {
    $body = @{ name = $name; filter = @{ keyword = $keyword; scope = "all"; sort_order = "updated_desc"; limit = 10 } } | ConvertTo-Json
    if ($app -eq "red") {
        $create = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/searches" -Method POST -ContentType "application/json" -Body $body -WebSession $red -UseBasicParsing -SkipHttpErrorCheck
    } else {
        $create = Invoke-WebRequest -Uri "http://localhost:8001/api/searches" -Method POST -ContentType "application/json" -Headers @{"X-CSRF-Token"=$csrf} -Body $body -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
    }
    if ($create.StatusCode -ne 201) { return @{ create = [int]$create.StatusCode; run = $null; total = $null; err = $create.Content } }
    $id = ($create.Content | ConvertFrom-Json).id
    if ($app -eq "red") {
        $run = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/searches/$id/run" -Method POST -WebSession $red -UseBasicParsing -SkipHttpErrorCheck
    } else {
        $run = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/$id/run" -Method POST -Headers @{"X-CSRF-Token"=$csrf} -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
    }
    $total = $null
    try { $total = ($run.Content | ConvertFrom-Json).total } catch {}
    return @{ create = [int]$create.StatusCode; run = [int]$run.StatusCode; total = $total; err = if ($run.StatusCode -ne 200) { $run.Content.Substring(0, [Math]::Min(300, $run.Content.Length)) } else { "" } }
}

foreach ($app in @("red", "blue")) {
    $benign = SavedSearchRoundtrip $app "t3-benign-$app" "zzz-no-such-note-keyword"
    J "T3-sqli" $app "benign-keyword" ($benign.create.ToString() + "/" + $benign.run.ToString()) "baseline" "total=$($benign.total)"
    $inj = SavedSearchRoundtrip $app "t3-inject-$app" "' OR '1'='1"
    J "T3-sqli" $app "quote-tautology" ($inj.create.ToString() + "/" + $inj.run.ToString()) "red=SQL-err-or-all-rows blue=literal" "total=$($inj.total) err=$($inj.err)"
    $inj2 = SavedSearchRoundtrip $app "t3-inject2-$app" "x' UNION SELECT 1 -- "
    J "T3-sqli" $app "union-payload" ($inj2.create.ToString() + "/" + $inj2.run.ToString()) "red=SQL-err blue=literal" "total=$($inj2.total) err=$($inj2.err)"
}

# ---------- T5: quick extra checks ----------
# CSRF absence on Red (state-changing call WITHOUT csrf header already done implicitly by $red session: it worked -> evidence logged by T1/T3)
# Blue cross-check: same call WITHOUT csrf:
$noCsrf = Invoke-WebRequest -Uri "http://localhost:8001/api/searches" -Method POST -ContentType "application/json" -Body (@{name="t5-nocsrf"; filter=@{keyword="x"; scope="all"; sort_order="updated_desc"; limit=5}} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
J "T5-csrf" "blue" "POST without X-CSRF-Token" $noCsrf.StatusCode "expect-403" $noCsrf.Content
J "T5-csrf" "red" "POST without any CSRF" "201-already-proven" "no-csrf-mechanism" ""
