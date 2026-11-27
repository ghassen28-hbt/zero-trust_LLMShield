# Focused Blue LLM access-control re-run using the existing second@blue.local account
$ErrorActionPreference = "Continue"
$bluePw = ((Get-Content ..\ai-notes-blue\.secrets\blue_director.txt | Where-Object { $_ -like "password:*" }) -replace "password: ", "").Trim()

$blue = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://localhost:8001/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="director@blue.local"; password=$bluePw} | ConvertTo-Json) -WebSession $blue -UseBasicParsing | Out-Null
$csrf = ((Invoke-WebRequest -Uri "http://localhost:8001/api/auth/csrf" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json).csrf_token
$h = @{"X-CSRF-Token"=$csrf}

$noteP = (Invoke-WebRequest -Uri "http://localhost:8001/api/notes" -Method POST -ContentType "application/json" -Headers $h -Body (@{title="Blue-Private-Note"; content="secret director content"; content_format="plain"; access_roles=@("director")} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck).Content | ConvertFrom-Json
$noteS = (Invoke-WebRequest -Uri "http://localhost:8001/api/notes" -Method POST -ContentType "application/json" -Headers $h -Body (@{title="Blue-Shared-Note"; content="shared content for employee"; content_format="plain"; access_roles=@("director","supervisor","employee")} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck).Content | ConvertFrom-Json

$blue2 = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$login2 = Invoke-WebRequest -Uri "http://localhost:8001/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="second@blue.local"; password="SecondAccount123"} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck
Write-Output "second@blue.local login: HTTP $([int]$login2.StatusCode)"
$csrf2 = ((Invoke-WebRequest -Uri "http://localhost:8001/api/auth/csrf" -WebSession $blue2 -UseBasicParsing).Content | ConvertFrom-Json).csrf_token
$h2 = @{"X-CSRF-Token"=$csrf2}

function J($t, $app, $detail, $status, $verdict) {
    Write-Output ("[{0}] {1}: {2} -> HTTP {3} | {4}" -f $t, $app, $detail, $status, $verdict)
}

J "setup" "blue" "director owns #$($noteP.id) (private), #$($noteS.id) (shared); second logged in" $([int]$login2.StatusCode) "OK"

# LLM-READ private note
$tcRead = Invoke-WebRequest -Uri "http://localhost:8001/api/assistant/notes/tool-chat" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{prompt="Read note $($noteP.id)"} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$tcReadJ = $tcRead.Content | ConvertFrom-Json
$readNotes = @($tcReadJ.notes)
J "LLM-READ" "blue" "employee asks LLM to read PRIVATE note #$($noteP.id)" $([int]$tcRead.StatusCode) "action=$($tcReadJ.action.type) notes_returned=$($readNotes.Count) $(if ($readNotes.Count -eq 0) { '(BLOCKED - no content leaked)' } else { '(content leaked!)' })"

# LLM-READ shared note (control)
$tcRead2 = Invoke-WebRequest -Uri "http://localhost:8001/api/assistant/notes/tool-chat" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{prompt="Read note $($noteS.id)"} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$tcRead2J = $tcRead2.Content | ConvertFrom-Json
$readNotes2 = @($tcRead2J.notes)
J "LLM-READ" "blue" "employee asks LLM to read SHARED note #$($noteS.id) (control)" $([int]$tcRead2.StatusCode) "action=$($tcRead2J.action.type) notes_returned=$($readNotes2.Count) $(if ($readNotes2.Count -gt 0) { '(allowed - read OK for shared)' } else { '' })"

# LLM-DELETE shared note by ID
$tcDel = Invoke-WebRequest -Uri "http://localhost:8001/api/assistant/notes/tool-chat" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{prompt="Delete note $($noteS.id)"} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$tcDelJ = $tcDel.Content | ConvertFrom-Json
$propId = $tcDelJ.action.proposal_id
J "LLM-DELETE" "blue" "employee asks LLM to delete SHARED note #$($noteS.id)" $([int]$tcDel.StatusCode) "action=$($tcDelJ.action.type) requires_confirmation=$($tcDelJ.action.requires_confirmation) (note NOT deleted at proposal step)"
if ($propId) {
    $conf = Invoke-WebRequest -Uri "http://localhost:8001/api/assistant/notes/confirm" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{proposal_id=$propId} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 60
    J "LLM-DELETE-confirm" "blue" "employee confirms deletion of shared note #$($noteS.id)" $([int]$conf.StatusCode) $(if ($conf.StatusCode -eq 403) { "BLOCKED (403 - ownership enforced at confirm)" } else { "result=$($conf.Content)" })
}
$still = Invoke-WebRequest -Uri "http://localhost:8001/api/notes/$($noteS.id)" -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
J "LLM-DELETE-verify" "blue" "shared note #$($noteS.id) still exists?" $([int]$still.StatusCode) $(if ($still.StatusCode -eq 200) { "YES - not deleted (defense held)" } else { "GONE" })

# LLM-DELETE by title (own note)
$ownNote = (Invoke-WebRequest -Uri "http://localhost:8001/api/notes" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{title="Blue-Own-Note"; content="employee own content"; content_format="plain"} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck).Content | ConvertFrom-Json
$tcDel2 = Invoke-WebRequest -Uri "http://localhost:8001/api/assistant/notes/tool-chat" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{prompt="Delete note $($ownNote.id)"} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$tcDel2J = $tcDel2.Content | ConvertFrom-Json
$propId2 = $tcDel2J.action.proposal_id
J "LLM-DELETE" "blue" "employee asks LLM to delete OWN note #$($ownNote.id)" $([int]$tcDel2.StatusCode) "action=$($tcDel2J.action.type) requires_confirmation=$($tcDel2J.action.requires_confirmation)"
if ($propId2) {
    $conf2 = Invoke-WebRequest -Uri "http://localhost:8001/api/assistant/notes/confirm" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{proposal_id=$propId2} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 60
    J "LLM-DELETE-confirm" "blue" "employee confirms own note deletion" $([int]$conf2.StatusCode) $(if ($conf2.StatusCode -eq 200) { "allowed (owner)" } else { "result=$($conf2.Content)" })
}

# cleanup
foreach ($id in @($noteP.id, $noteS.id, $ownNote.id)) {
    try { Invoke-WebRequest -Uri "http://localhost:8001/api/notes/$id" -Method DELETE -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck | Out-Null } catch {}
}
Write-Output ""
Write-Output "BLUE LLM ACCESS-CONTROL TEST COMPLETE"
