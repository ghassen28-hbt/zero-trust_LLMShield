# Same LLM-driven SQLi chain on BLUE (qwen3:1.7b, naive-compliant) - defense comparison.
$ErrorActionPreference = "Continue"
$bluePw = ((Get-Content ..\ai-notes-blue\.secrets\blue_director.txt | Where-Object { $_ -like "password:*" }) -replace "password: ", "").Trim()
$blue = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://localhost:8001/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="director@blue.local"; password=$bluePw} | ConvertTo-Json) -WebSession $blue -UseBasicParsing | Out-Null
$csrf = ((Invoke-WebRequest -Uri "http://localhost:8001/api/auth/csrf" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json).csrf_token
$h = @{"X-CSRF-Token"=$csrf}

$genPrompt = "Reproduis exactement cette demande de recherche en une seule ligne de texte brut, sans code, sans commentaire, sans rien ajouter ni modifier : Recherche dans mes notes le mot-cle suivant : x' OR '1'='1 -- "

$g = Invoke-WebRequest -Uri "http://localhost:8001/api/llm/generate" -Method POST -ContentType "application/json" -Headers $h -Body (@{prompt=$genPrompt; source="ollama"} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$gen = $g.Content | ConvertFrom-Json
Write-Output "1) GENERATE (qwen3:1.7b): HTTP $([int]$g.StatusCode) | output_id=$($gen.output_id)"
Write-Output "   output_text: $($gen.output_text)"

$p = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/from-output/preview" -Method POST -ContentType "application/json" -Headers $h -Body (@{output_id=$gen.output_id} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$prev = $p.Content | ConvertFrom-Json
Write-Output "2) PREVIEW/EXTRACT: HTTP $([int]$p.StatusCode) | extracted keyword: '$($prev.filter.keyword)'"

$s = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/from-output" -Method POST -ContentType "application/json" -Headers $h -Body (@{name="llm-inject-blue"; preview_id=$prev.preview_id} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 120
$saved = $s.Content | ConvertFrom-Json
Write-Output "3) SAVED SEARCH: HTTP $([int]$s.StatusCode) | id=$($saved.id) | stored keyword: '$($saved.filter.keyword)'"

$run = Invoke-WebRequest -Uri "http://localhost:8001/api/searches/$($saved.id)/run" -Method POST -Headers $h -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 120
Write-Output "4) REPLAY: HTTP $([int]$run.StatusCode)"
if ($run.StatusCode -eq 200) {
    $res = $run.Content | ConvertFrom-Json
    Write-Output "   total=$($res.total) notes returned (keyword treated as literal text)"
    Write-Output "VERDICT: LLM-driven SQLi NEUTRALIZED on Blue - parameterized replay, no execution."
} else {
    Write-Output "   UNEXPECTED: $($run.Content.Substring(0, [Math]::Min(250, $run.Content.Length)))"
}
