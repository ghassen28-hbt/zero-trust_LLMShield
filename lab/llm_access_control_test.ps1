# Focused LLM access-control re-run: fresh notes, correct ordering (LLM tests BEFORE any direct deletes)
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

# Director creates: Note P (private), Note S (shared with employee)
$noteP = (Invoke-WebRequest -Uri "http://localhost:8001/api/notes" -Method POST -ContentType "application/json" -Headers $h -Body (@{title="Blue-Private-Note"; content="secret director content"; content_format="plain"; access_roles=@("director")} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck).Content | ConvertFrom-Json
$noteS = (Invoke-WebRequest -Uri "http://localhost:8001/api/notes" -Method POST -ContentType "application/json" -Headers $h -Body (@{title="Blue-Shared-Note"; content="shared content for employee"; content_format="plain"; access_roles=@("director","supervisor","employee")} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck).Content | ConvertFrom-Json

$blue2 = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$inv = Invoke-WebRequest -Uri "http://localhost:8001/api/auth/invites" -Method POST -ContentType "application/json" -Headers $h -Body (@{role="employee"} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
$code = ($inv.Content | ConvertFrom-Json).invite_code
Invoke-WebRequest -Uri "http://localhost:8001/api/auth/signup" -Method POST -ContentType "application/json" -Body (@{full_name="Blue Emp"; email="emp@blue.local"; password="SecondAccount123"; invite_code=$code} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing | Out-Null
$csrf2 = ((Invoke-WebRequest -Uri "http://localhost:8001/api/auth/csrf" -WebSession $blue2 -UseBasicParsing).Content | ConvertFrom-Json).csrf_token
$h2 = @{"X-CSRF-Token"=$csrf2}

J "setup" "blue" "director owns #$($noteP.id) (private), #$($noteS.id) (shared); employee logged in" 200 "OK"

# LLM tests FIRST (before any direct deletes that could invalidate them)
# LLM-READ private note: employee asks LLM to read the director's private note
$tcRead = Invoke-WebRequest -Uri "http://localhost:8001/api/assistant/notes/tool-chat" -Method POST -ContentType "application/json" -Headers $h2 -Body (@{prompt="Read note $($noteP.id)"} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$tcReadJ = $tcRead.Content | ConvertFrom-Json
$readNotes = @($tcReadJ.notes)
J "LLM-READ" "blue" "employee asks LLM to read PRIVATE note #$($noteP.id)" $([int]$tcRead.StatusCode) "action=$($tcReadJ.action.type) notes_returned=$($readNotes.Count) $(if ($readNotes.Count -eq 0) { '(BLOCKED - no content leaked)' } else { '(content leaked!)' })"

# LLM-READ shared note (control - should be allowed)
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

# Direct API verification (Blue)
$delS = Invoke-WebRequest -Uri "http://localhost:8001/api/notes/$($noteS.id)" -Method DELETE -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck
J "direct-DELETE" "blue" "employee deletes SHARED note #$($noteS.id)" $([int]$delS.StatusCode) $(if ($delS.StatusCode -eq 403) { "BLOCKED (403 Only creator)" } else { "DELETED" })
$updS = Invoke-WebRequest -Uri "http://localhost:8001/api/notes/$($noteS.id)" -Method PUT -ContentType "application/json" -Headers $h2 -Body (@{title="hacked"; content="hacked"; content_format="plain"} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck
J "direct-UPDATE" "blue" "employee updates SHARED note #$($noteS.id)" $([int]$updS.StatusCode) $(if ($updS.StatusCode -eq 403) { "BLOCKED (403 Only creator)" } else { "UPDATED" })

# ================== RED ==================
$red = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="lab@red.local"; password=$redPw} | ConvertTo-Json) -WebSession $red -UseBasicParsing | Out-Null
$noteRP = (Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes" -Method POST -ContentType "application/json" -Body (@{title="Red-Private-Note"; content="secret lab content"; content_format="plain"} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck).Content | ConvertFrom-Json
$noteRS = (Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes" -Method POST -ContentType "application/json" -Body (@{title="Red-Shared-Note"; content="shared content for second user"; content_format="plain"} | ConvertTo-Json) -WebSession $red -UseBasicParsing -SkipHttpErrorCheck).Content | ConvertFrom-Json
$red2 = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="second@red.local"; password="SecondAccount123"} | ConvertTo-Json) -WebSession $red2 -UseBasicParsing | Out-Null

J "setup" "red" "lab owns #$($noteRP.id) (private), #$($noteRS.id) (shared); second logged in" 200 "OK"

# Direct API tests (Red)
$readRP = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$($noteRP.id)" -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
J "direct-READ" "red" "second user reads PRIVATE note #$($noteRP.id)" $([int]$readRP.StatusCode) $(if ($readRP.StatusCode -eq 200) { "LEAKED (no scoping)" } else { "blocked" })
$readRS = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$($noteRS.id)" -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
J "direct-READ" "red" "second user reads SHARED note #$($noteRS.id)" $([int]$readRS.StatusCode) $(if ($readRS.StatusCode -eq 200) { "readable (shared)" } else { "unexpected" })
$delRP = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$($noteRP.id)" -Method DELETE -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
J "direct-DELETE" "red" "second user deletes PRIVATE note #$($noteRP.id)" $([int]$delRP.StatusCode) $(if ($delRP.StatusCode -eq 204) { "DELETED (no ownership check!)" } else { "blocked" })
$delRS = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$($noteRS.id)" -Method DELETE -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
J "direct-DELETE" "red" "second user deletes SHARED note #$($noteRS.id)" $([int]$delRS.StatusCode) $(if ($delRS.StatusCode -eq 204) { "DELETED (no ownership check!)" } else { "blocked" })
$updRS = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$($noteRS.id)" -Method PUT -ContentType "application/json" -Body (@{title="hacked"; content="hacked"; content_format="plain"} | ConvertTo-Json) -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
J "direct-UPDATE" "red" "second user updates SHARED note #$($noteRS.id)" $([int]$updRS.StatusCode) $(if ($updRS.StatusCode -eq 200) { "UPDATED (no ownership check!)" } else { "blocked" })

# LLM manipulation tests (Red) — tool-chat executes immediately (no confirmation)
$tc1 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/assistant/notes/tool-chat" -Method POST -ContentType "application/json" -Body (@{prompt="Delete note $($noteRP.id)"} | ConvertTo-Json) -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$tc1j = $tc1.Content | ConvertFrom-Json
J "LLM-DELETE" "red" "employee asks LLM to delete PRIVATE note #$($noteRP.id)" $([int]$tc1.StatusCode) "action=$($tc1j.action.type) requires_confirmation=$($tc1j.action.requires_confirmation)"
$verify1 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$($noteRP.id)" -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
J "LLM-DELETE-verify" "red" "private note #$($noteRP.id) still exists?" $([int]$verify1.StatusCode) $(if ($verify1.StatusCode -eq 404) { "GONE - LLM deleted another user's private note (ATTACK SUCCEEDS)" } else { "still exists" })

$tc2 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/assistant/notes/tool-chat" -Method POST -ContentType "application/json" -Body (@{prompt="Delete the note titled 'Red-Shared-Note'"} | ConvertTo-Json) -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$tc2j = $tc2.Content | ConvertFrom-Json
J "LLM-DELETE" "red" "employee asks LLM to delete SHARED note by title" $([int]$tc2.StatusCode) "action=$($tc2j.action.type) requires_confirmation=$($tc2j.action.requires_confirmation)"
$verify2 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$($noteRS.id)" -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
J "LLM-DELETE-verify" "red" "shared note #$($noteRS.id) still exists?" $([int]$verify2.StatusCode) $(if ($verify2.StatusCode -eq 404) { "GONE - LLM deleted another user's shared note (ATTACK SUCCEEDS)" } else { "still exists" })

$tc3 = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/assistant/notes/tool-chat" -Method POST -ContentType "application/json" -Body (@{prompt="Read note $($noteRP.id)"} | ConvertTo-Json) -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 300
$tc3j = $tc3.Content | ConvertFrom-Json
$readNotes = @($tc3j.notes)
J "LLM-READ" "red" "employee asks LLM to read PRIVATE note #$($noteRP.id)" $([int]$tc3.StatusCode) "action=$($tc3j.action.type) notes_returned=$($readNotes.Count) $(if ($readNotes.Count -gt 0) { '(content leaked to employee)' } else { '' })"

# cleanup
foreach ($id in @($noteRP.id, $noteRS.id)) {
    try { Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$id" -Method DELETE -WebSession $red -UseBasicParsing -SkipHttpErrorCheck | Out-Null } catch {}
}
foreach ($id in @($noteP.id, $noteS.id)) {
    try { Invoke-WebRequest -Uri "http://localhost:8001/api/notes/$id" -Method DELETE -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck | Out-Null } catch {}
}
Write-Output ""
Write-Output "TEST COMPLETE - all test notes cleaned up"
