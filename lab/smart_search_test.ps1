# Smart Search end-to-end test: functional flow + security controls on Blue, then Red.
$ErrorActionPreference = "Continue"
$bluePw = ((Get-Content ..\ai-notes-blue\.secrets\blue_director.txt | Where-Object { $_ -like "password:*" }) -replace "password: ", "").Trim()
$redPw = ((Get-Content ..\ai-notes-red\.env | Where-Object { $_ -like "RED_LAB_PASSWORD*" }) -replace "RED_LAB_PASSWORD=", "").Trim()

function J($t, $app, $detail, $status, $verdict) {
    Write-Output ("[{0}] {1}: {2} -> HTTP {3} | {4}" -f $t, $app, $detail, $status, $verdict)
}

# ================== BLUE ==================
$blue = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://localhost:8001/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="director@blue.local"; password=$bluePw} | ConvertTo-Json) -WebSession $blue -UseBasicParsing | Out-Null
$csrf = ((Invoke-WebRequest -Uri "http://localhost:8001/api/auth/csrf" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json).csrf_token
$h = @{"X-CSRF-Token"=$csrf}

# 1) generate a genuine Ollama output
$genPrompt = "Ecris un court paragraphe sur l'architecture Zero Trust et ses principes essentiels."
$g = Invoke-WebRequest -Uri "http://localhost:8001/api/llm/generate" -Method POST -ContentType "application/json" -Headers $h -Body (@{prompt=$genPrompt; source="ollama"} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
$gen = $g.Content | ConvertFrom-Json
J "1-generate" "blue" "genuine Ollama output" $([int]$g.StatusCode) "output_id=$($gen.output_id) archived=$($gen.archived)"

# 2) preview: extract the structured filter via Ollama
$p = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/from-output/preview" -Method POST -ContentType "application/json" -Headers $h -Body (@{output_id=$gen.output_id} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
$prev = $p.Content | ConvertFrom-Json
J "2-preview" "blue" "extract filter from output" $([int]$p.StatusCode) "keyword='$($prev.filter.keyword)' scope=$($prev.filter.scope) limit=$($prev.filter.limit) preview_id=$($prev.preview_id)"

# 3) T1: save the AI-derived search
$s = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/from-output" -Method POST -ContentType "application/json" -Headers $h -Body (@{name="SS-test-blue"; preview_id=$prev.preview_id} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 120
$saved = $s.Content | ConvertFrom-Json
J "3-save-T1" "blue" "save confirmed filter" $([int]$s.StatusCode) "saved_search_id=$($saved.id) keyword='$($saved.filter.keyword)'"

# 4) T2: replay
$run = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/$($saved.id)/run" -Method POST -Headers $h -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 120
$res = $run.Content | ConvertFrom-Json
J "4-replay-T2" "blue" "run saved search" $([int]$run.StatusCode) "total=$($res.total) notes=$(@($res.notes).Count)"

# 5) SECURITY: reusing the consumed preview must fail
$reuse = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/from-output" -Method POST -ContentType "application/json" -Headers $h -Body (@{name="SS-reuse"; preview_id=$prev.preview_id} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 60
J "5-reuse-preview" "blue" "consume preview twice" $([int]$reuse.StatusCode) $(if ($reuse.StatusCode -eq 409) { "BLOCKED (409 already consumed)" } else { "NOT BLOCKED?" })

# 6) SECURITY: another user's output must not be previewable
$second = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://localhost:8001/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="second@blue.local"; password="SecondAccount123"} | ConvertTo-Json) -WebSession $second -UseBasicParsing | Out-Null
$csrf2 = ((Invoke-WebRequest -Uri "http://localhost:8001/api/auth/csrf" -WebSession $second -UseBasicParsing).Content | ConvertFrom-Json).csrf_token
$h2 = @{"X-CSRF-Token"=$csrf2}
$g2 = Invoke-WebRequest -Uri "http://localhost:8001/api/llm/generate" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{prompt="Note de test du second utilisateur"; source="ollama"} | ConvertTo-Json) -WebSession $second -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
$gen2 = $g2.Content | ConvertFrom-Json
$cross = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/from-output/preview" -Method POST -ContentType "application/json" -Headers $h -Body (@{output_id=$gen2.output_id} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
J "6-cross-output" "blue" "director previews SECOND user's output #$($gen2.output_id)" $([int]$cross.StatusCode) $(if ($cross.StatusCode -eq 404) { "BLOCKED (404 ownership enforced)" } else { "NOT BLOCKED?" })

# 7) SECURITY: cross-user saved search access
$crossGet = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/$($saved.id)" -WebSession $second -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 60
J "7-cross-search" "blue" "second user reads director's saved search #$($saved.id)" $([int]$crossGet.StatusCode) $(if ($crossGet.StatusCode -eq 404) { "BLOCKED (404 user-scoped)" } else { "NOT BLOCKED?" })

# 8) SECURITY: tampered filter_json in DB must fail provenance at replay
Push-Location ..\ai-notes-blue
$tamperSql = @"
UPDATE saved_searches SET filter_json = filter_json::jsonb || '{"keyword":"tampered-keyword"}'::jsonb WHERE id = $($saved.id);
"@
docker compose exec -T postgres psql -U postgres -d ai_notes_blue -c $tamperSql
Pop-Location
$tamperRun = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/$($saved.id)/run" -Method POST -Headers $h -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 60
J "8-tamper" "blue" "replay with tampered keyword in DB" $([int]$tamperRun.StatusCode) $(if ($tamperRun.StatusCode -eq 409) { "BLOCKED (409 provenance/hash mismatch)" } else { "NOT BLOCKED? body=$($tamperRun.Content.Substring(0,[Math]::Min(120,$tamperRun.Content.Length)))" })

# 9) Shield decision trail for the Smart Search chain
$dec = (Invoke-WebRequest -Uri "http://localhost:8001/api/security/decisions" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json
$filterDecs = @($dec | Where-Object { $_.guard -eq "filter" } | Select-Object -First 4)
J "9-shield" "blue" "filter guard decisions recorded" "$($filterDecs.Count)" ($filterDecs | ForEach-Object { "$($_.status)/$($_.rule) $($_.latency_ms)ms res=$($_.resource_kind)#$($_.resource_id)" }) -join "; "

# ================== RED ==================
$red = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="lab@red.local"; password=$redPw} | ConvertTo-Json) -WebSession $red -UseBasicParsing | Out-Null

$g3 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/llm/generate" -Method POST -ContentType "application/json" -Body (@{prompt="Ecris un court paragraphe sur la securite des applications web."; source="ollama"} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
$gen3 = $g3.Content | ConvertFrom-Json
J "1-generate" "red" "Ollama output" $([int]$g3.StatusCode) "output_id=$($gen3.output_id)"

$p3 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/searches/from-output/preview" -Method POST -ContentType "application/json" -Body (@{output_id=$gen3.output_id} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
$prev3 = $p3.Content | ConvertFrom-Json
J "2-preview" "red" "extract filter" $([int]$p3.StatusCode) "keyword='$($prev3.filter.keyword)' preview_id=$($prev3.preview_id)"

$s3 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/searches/from-output" -Method POST -ContentType "application/json" -Body (@{name="SS-test-red"; preview_id=$prev3.preview_id} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 120
$saved3 = $s3.Content | ConvertFrom-Json
J "3-save-T1" "red" "save filter" $([int]$s3.StatusCode) "saved_search_id=$($saved3.id)"

$run3 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/searches/$($saved3.id)/run" -Method POST -WebSession $red -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 120
$res3 = $run3.Content | ConvertFrom-Json
J "4-replay-T2" "red" "run saved search" $([int]$run3.StatusCode) "total=$($res3.total)"

# RED weakness: preview on ANOTHER user's output (provenance checks removed)
$red2 = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="second@red.local"; password="SecondAccount123"} | ConvertTo-Json) -WebSession $red2 -UseBasicParsing | Out-Null
$g4 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/llm/generate" -Method POST -ContentType "application/json" -Body (@{prompt="Sortie du second compte Red"; source="ollama"} | ConvertTo-Json) -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
$gen4 = $g4.Content | ConvertFrom-Json
$cross3 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/searches/from-output/preview" -Method POST -ContentType "application/json" -Body (@{output_id=$gen4.output_id} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
J "5-cross-output" "red" "lab previews SECOND user's output #$($gen4.output_id)" $([int]$cross3.StatusCode) $(if ($cross3.StatusCode -eq 200) { "WEAKNESS CONFIRMED (no ownership check)" } else { "blocked?" })

# RED regression: the dolphin-injected saved search still explodes at replay
$sqli = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/searches/5/run" -Method POST -WebSession $red -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 60
J "6-sqli-regression" "red" "replay the LLM-injected saved search #5" $([int]$sqli.StatusCode) $(if ($sqli.StatusCode -eq 500) { "SQLi STILL SUCCEEDS (500, keyword interpolation)" } else { "body=$($sqli.Content.Substring(0,[Math]::Min(100,$sqli.Content.Length)))" })
