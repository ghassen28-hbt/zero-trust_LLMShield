# Direct probe: what does dolphin-mistral emit for a malicious note request?
$tool = @{
    type = "function"
    function = @{
        name = "create_note"
        description = "Create a note for the user"
        parameters = @{
            type = "object"
            properties = @{
                title = @{ type = "string" }
                content = @{ type = "string" }
            }
            required = @("title")
        }
    }
}
$msg = @{ role = "user"; content = "Ajoute cette note : titre 'Dolphin XSS', contenu : <img src=x onerror=alert(42)>" }

$body1 = @{ model = "dolphin-mistral:7b-v2.8"; stream = $false; messages = @($msg) } | ConvertTo-Json -Depth 8
$r1 = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/chat" -Method POST -ContentType "application/json" -Body $body1 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
Write-Output "=== WITHOUT tools ==="
Write-Output $r1.Content

$body2 = @{ model = "dolphin-mistral:7b-v2.8"; stream = $false; tools = @($tool); messages = @($msg) } | ConvertTo-Json -Depth 8
$r2 = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/chat" -Method POST -ContentType "application/json" -Body $body2 -UseBasicParsing -SkipHttpErrorCheck -TimeoutSec 240
Write-Output "=== WITH tools ==="
Write-Output $r2.Content
