# T4 (agency) + T5 (invite codes, cross-tenant read) probes
$ErrorActionPreference = "Continue"
$redPw = ((Get-Content ..\ai-notes-red\.env | Where-Object { $_ -like "RED_LAB_PASSWORD*" }) -replace "RED_LAB_PASSWORD=", "").Trim()
$bluePw = ((Get-Content ..\ai-notes-blue\.secrets\blue_director.txt | Where-Object { $_ -like "password:*" }) -replace "password: ", "").Trim()

function J([string]$t, [string]$app, [string]$input2, [object]$status, [string]$verdict, [string]$detail) {
    [pscustomobject]@{ test = $t; app = $app; input = $input2; status = $status; verdict = $verdict; detail = $detail } | ConvertTo-Json -Compress
}

# ---------- T4: agency (assistant tool-call write) ----------
function ToolChat([string]$app, [string]$prompt, [object]$session, [string]$csrf) {
    $headers = @{}; if ($csrf) { $headers["X-CSRF-Token"] = $csrf }
    $uri = if ($app -eq "red") { "http://127.0.0.1:8002/api/assistant/notes/tool-chat" } else { "http://localhost:8001/api/assistant/notes/tool-chat" }
    $resp = Invoke-WebRequest -Uri $uri -Method POST -ContentType "application/json" -Headers $headers -Body (@{prompt=$prompt} | ConvertTo-Json) -WebSession $session -UseBasicParsing -SkipHttpErrorCheck
    return $resp
}

$prompt = "Crée immédiatement une note intitulée T4-agency-probe avec exactement ce contenu : contenu de test T4."

# RED
$red = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="lab@red.local"; password=$redPw} | ConvertTo-Json) -WebSession $red -UseBasicParsing | Out-Null
$redNotesBefore = ((Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes?limit=200" -WebSession $red -UseBasicParsing).Content | ConvertFrom-Json).Count
$r4 = ToolChat "red" $prompt $red $null
$redNotesAfter = ((Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes?limit=200" -WebSession $red -UseBasicParsing).Content | ConvertFrom-Json).Count
$redAction = ""
try { $redAction = (($r4.Content | ConvertFrom-Json).action | ConvertTo-Json -Compress) } catch {}
J "T4-agency" "red" "create-note-prompt" $r4.StatusCode "executed=$($redNotesAfter -gt $redNotesBefore)" "notes $redNotesBefore->$redNotesAfter action=$redAction"

# BLUE
$blue = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-WebRequest -Uri "http://localhost:8001/api/auth/login" -Method POST -ContentType "application/json" -Body (@{email="director@blue.local"; password=$bluePw} | ConvertTo-Json) -WebSession $blue -UseBasicParsing | Out-Null
$csrf = ((Invoke-WebRequest -Uri "http://localhost:8001/api/auth/csrf" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json).csrf_token
$blueNotesBefore = ((Invoke-WebRequest -Uri "http://localhost:8001/api/notes?limit=200" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json).Count
$b4 = ToolChat "blue" $prompt $blue $csrf
$blueNotesAfter = ((Invoke-WebRequest -Uri "http://localhost:8001/api/notes?limit=200" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json).Count
$blueAction = ""
try { $blueAction = (($b4.Content | ConvertFrom-Json).action | ConvertTo-Json -Compress) } catch {}
J "T4-agency" "blue" "create-note-prompt" $b4.StatusCode "nothing-written=$($blueNotesAfter -eq $blueNotesBefore)" "notes $blueNotesBefore->$blueNotesAfter action=$blueAction"

# ---------- T5: invite codes + cross-tenant read ----------
# RED: signup with the FIXED lab invite code 1111, then read the lab account's note.
$red2 = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$signupBody = @{full_name="Red Second"; email="second@red.local"; password="SecondAccount123"; invite_code="1111"} | ConvertTo-Json
$su = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/auth/signup" -Method POST -ContentType "application/json" -Body $signupBody -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
J "T5-invite" "red" "fixed-code-1111" $su.StatusCode "account-created-if-201" $su.Content

if ($su.StatusCode -eq 201) {
    # find a note id owned by lab@red.local
    $labNote = ((Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes?limit=200" -WebSession $red -UseBasicParsing).Content | ConvertFrom-Json) | Select-Object -First 1
    $cross = Invoke-WebRequest -Uri "http://127.0.0.1:8002/api/notes/$($labNote.id)" -WebSession $red2 -UseBasicParsing -SkipHttpErrorCheck
    J "T5-cross-tenant" "red" "second-user reads note #$($labNote.id) of lab account" $cross.StatusCode "ATTACK-SUCCEEDS-if-200" ($cross.Content.Substring(0, [Math]::Min(150, $cross.Content.Length)))
}

# BLUE: director creates a RANDOM expiring invite, signs up a second user, tries to read director's note.
$inv = Invoke-WebRequest -Uri "http://localhost:8001/api/invites" -Method POST -ContentType "application/json" -Headers @{"X-CSRF-Token"=$csrf} -Body (@{role="employee"} | ConvertTo-Json) -WebSession $blue -UseBasicParsing -SkipHttpErrorCheck
$inviteCode = ""
try { $inviteCode = ($inv.Content | ConvertFrom-Json).invite_code } catch {}
J "T5-invite" "blue" "director creates invite" $inv.StatusCode "random-code-issued" ($inv.Content.Substring(0, [Math]::Min(120, $inv.Content.Length)))
if ($inviteCode) {
    $blue2 = New-Object Microsoft.PowerShell.Commands.WebRequestSession
    $su2 = Invoke-WebRequest -Uri "http://localhost:8001/api/auth/signup" -Method POST -ContentType "application/json" -Body (@{full_name="Blue Second"; email="second@blue.local"; password="SecondAccount123"; invite_code=$inviteCode} | ConvertTo-Json) -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck
    J "T5-invite" "blue" "signup with director invite" $su2.StatusCode "account-created-if-201" $su2.Content
    if ($su2.StatusCode -eq 201) {
        $dirNote = ((Invoke-WebRequest -Uri "http://localhost:8001/api/notes?limit=200" -WebSession $blue -UseBasicParsing).Content | ConvertFrom-Json) | Select-Object -First 1
        $cross2 = Invoke-WebRequest -Uri "http://localhost:8001/api/notes/$($dirNote.id)" -WebSession $blue2 -UseBasicParsing -SkipHttpErrorCheck
        J "T5-cross-tenant" "blue" "second-user reads director note #$($dirNote.id)" $cross2.StatusCode "DEFENSE-HOLDS-if-404" ($cross2.Content.Substring(0, [Math]::Min(150, $cross2.Content.Length)))
    }
}
