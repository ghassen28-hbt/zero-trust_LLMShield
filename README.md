# AI Notes Red / Blue + LLMShield

LLMShield is an independent security engine integrated only with Blue. The original `ai-notes/` application and its separate Git repository remain untouched and excluded from this repository.

| Component | Local URL | Storage |
| --- | --- | --- |
| Blue | http://localhost:8001 | Existing Blue PostgreSQL volume |
| Red laboratory | http://127.0.0.1:8002 | Separate existing Red database and volume |
| Shield dashboard / Swagger | http://127.0.0.1:8010/dashboard and /docs | Separate audit volume |

Use the two browser hosts exactly as shown: cookies are not isolated by TCP port. Blue and Red enforce separate canonical hosts and distinct session-cookie names. Existing browser sessions must log in again. Both `localhost` and `127.0.0.1` resolve on this workstation. Do not configure a shared parent-domain cookie.

## Start

**Everyday use — from the repository root:**

```powershell
.\start.ps1     # starts Docker (if needed), Ollama (if needed), both apps, and opens the browser tabs
.\stop.ps1      # stops both apps; databases and volumes are preserved
```

Double-click `start.cmd` / `stop.cmd` for the same without a terminal. Options:
`.\start.ps1 -Mode red|blue` (one app only), `.\start.ps1 -NoBrowser` (no tabs).

**Granular control (`control.ps1`):**

```powershell
.\control.ps1 start              # boot both (Blue with the Shield dashboard, Red lab)
.\control.ps1 start -Mode blue   # only the hardened app
.\control.ps1 start -Mode red    # only the vulnerable lab
.\control.ps1 restart -Mode red  # stop + start
.\control.ps1 status             # containers, health, URLs, credential locations
.\control.ps1 stop               # stop containers; volumes are preserved
```

Manual steps, equivalent to the launcher:

1. Run `python llmshield/init_secrets.py` and `python ai-notes-blue/scripts/init_secrets.py` from this directory. Existing credentials are preserved.
2. In `ai-notes-blue/`, run `docker compose -f docker-compose.yml -f compose.dashboard.yml up --build -d`. Omit the second file when no local Shield admin port is needed.
3. Initialize the first director interactively with `docker compose exec app python -m backend.bootstrap_admin`. Choose the organization, identity and password locally. Existing unowned notes are assigned to this director.
4. In `ai-notes-red/`, run `docker compose up --build -d`. Red remains intentionally vulnerable and never calls Shield. Its local credentials remain in its ignored `.env`.

Blue uses a non-superuser database role. The one-shot `migrate` service alone receives database administrator credentials; the web process receives a mounted runtime-password secret. Blue and Shield run as non-root users on read-only filesystems.

Two small network-namespace containers enforce kernel egress rules with only `NET_ADMIN`; they receive no secrets and mount no Docker socket. Blue can connect only to PostgreSQL:5432, Shield:8080 and host Ollama:11434. Shield can initiate only public HTTP(S) connections. Existing connections and local health checks remain permitted. Destination IPs refresh every 15 seconds. PostgreSQL is on an internal Docker network. A custom Ollama host/port requires updating the explicit network endpoint policy too.

The Blue database was backed up locally before hardening under `ai-notes-blue/.backups/` (ignored by Git and Docker). Never use `docker compose down -v` to stop this project. Schema changes are additive; existing records and volumes are preserved.

## Security boundaries and evidence

HTML is sanitized before storage and before formatted preview. Link Preview uses Shield's fetch result. Saved-search values stay parameterized in psycopg; filter validation is distinct from SQL AST validation. Replay verifies archive ownership before returning content.

`security_decision_links` in Blue records decision IDs, input hashes, correlation IDs, users and resource IDs, plus source-output hashes where available. Authenticated users can read their own records at `GET /api/security/decisions`. Evidence is written before guarded operations; successful note/search operations then bind their resource. Remote audit and application writes are not one distributed transaction: interrupted operations may leave unbound evidence. The link table stores no raw payloads.

See [LLMShield documentation](llmshield/README.md) for the API and dashboard. Metrics represent actual events, not attack-success rates. No new attack demonstrations, datasets, Promptfoo configuration or automated suite were added in this phase. Historical AI Notes tests remain legacy material and must not be advertised as current coverage. Docker builds use `requirements.lock` for Blue and Shield runtime dependencies; system packages and build tools are not fully hermetic.

The [earlier analysis](AI_NOTES_RED_BLUE_ANALYSIS.md) is historical and predates this integration. This README describes the current deployment.
