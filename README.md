# AI Notes Red / Blue + LLMShield

**Project 14 — Zero-Trust Validation of LLM Outputs** (Master SSI)

A Red-vs-Blue prototype: Red is an intentionally vulnerable AI notes app, Blue is the hardened twin, and LLMShield is an independent security engine. Demonstrates defending against LLM-driven XSS, SSRF, and second-order SQLi.

---

## Quick Start

### Prerequisites
- Docker Desktop (running)
- Python 3.12+
- Ollama (with models `qwen2.5:3b` and `qwen3:1.7b`)

### Start everything

```powershell
.\start.ps1
```

This starts Docker (if needed), Ollama (if needed), both apps, and opens browser tabs.

**Alternative (granular control):**
```powershell
.\control.ps1 start          # both apps
.\control.ps1 start -Mode blue  # only hardened app
.\control.ps1 start -Mode red   # only vulnerable lab
.\control.ps1 status           # check health + URLs
.\control.ps1 stop            # stop (volumes preserved)
```

**Double-click** `start.cmd` / `stop.cmd` to run without a terminal.

### URLs & Credentials

| App | URL | Login |
|-----|-----|-------|
| Blue (hardened) | http://localhost:8001 | `director@blue.local` / (see .secrets/blue_director.txt) |
| Red (vulnerable) | http://127.0.0.1:8002 | `lab@red.local` / (see .env RED_LAB_PASSWORD) |
| Shield Dashboard | http://127.0.0.1:8010/dashboard | `audit` / (token in `llmshield/.secrets/audit_token`) |

> **Important:** Use `localhost` for Blue and `127.0.0.1` for Red. Cookies are host-scoped — do not swap.

### SSRF Canary (optional, for demo)
```powershell
docker run --rm -d --name red-internal --network ai-notes-red_default -p 127.0.0.1:9998:80 python:3.12-slim python -m http.server 80
docker run --rm -d --name blue-internal --network ai-notes-blue_default -p 127.0.0.1:9999:80 python:3.12-slim python -m http.server 80
powershell -File lab/populate_canaries.ps1
```

---

## Project Structure

```
zero-trust_LLMShield/
├── ai-notes-blue/          # Hardened app (Blue)
│   ├── backend/            # FastAPI + LLMShield guards
│   ├── static/             # Frontend (JS, CSS)
│   ├── templates/          # Jinja2 templates
│   ├── database/           # PostgreSQL schema
│   └── docker-compose.yml
├── ai-notes-red/           # Vulnerable lab (Red)
│   ├── backend/            # FastAPI (no guards)
│   └── docker-compose.yml
├── llmshield/              # Independent security engine
│   ├── guards/             # HTML sanitizer, SSRF guard, filter guard
│   ├── dashboard.py        # Audit dashboard
│   └── api.py              # Guard API endpoints
├── lab/                    # Test scripts, harness, results
│   ├── TEST_CHEATSHEET.md  # All test prompts & payloads
│   ├── harness/runner.py   # Automated ASR harness
│   └── manual_test_plan.md
├── start.ps1 / stop.ps1 / control.ps1
└── README.md
```

---

## What's Being Demonstrated

| Vulnerability | Red (vulnerable) | Blue (hardened) |
|---|---|---|
| Stored XSS | Payloads stored raw, execute in browser | Sanitized pre-storage, 0 executions |
| SSRF | Internal services fetched (canary, localhost) | 403, canary stays silent |
| 2nd-order SQLi | Stored keyword reaches SQL parser (500) | Parameterized, 0 rows |
| Excessive agency | Writes execute immediately | Proposal + human confirmation |
| Cross-tenant access | Any user reads/deletes any note | 404/403, scoped |
| CSRF | No protection | Double-submit token required |
| Invite codes | Fixed `1111`/`2222`/`3333` | Random expiring tokens |

---

## Key Files

- **`VULNERABILITY_REPORT.md`** — 10 findings (V1–V10) with CWE/OWASP mapping, PoC, remediation
- **`DEMO_SCRIPT.md`** — 10-minute timed live demo runbook
- **`lab/TEST_CHEATSHEET.md`** — All test prompts, payloads, credentials, and expected results
- **`lab/manual_test_plan.md`** — Manual test plan (T1–T5)
- **`lab/manual_test_results.md`** — All test results + LLM compliance experiments
- **`FINAL_AUDIT.md`** — Completion matrix (R1–R13)
- **`PROJECT14_ASSIGNMENT_MAP.md`** — Requirements map, threat model, slide outline

---

## Credential Rotation

> **Note:** Lab credentials were previously committed to Git history (commit 9208a65).
> Although they have been removed from tracked files, they remain in Git history.
> For production use, rotate all credentials:
> - Blue director password (i-notes-blue/.secrets/blue_director.txt)
> - Red lab password (i-notes-red/.env → RED_LAB_PASSWORD)
> - Shield audit token and service token (llmshield/.secrets/)
> - Database passwords
>
> In this lab environment, rotation is recommended but not critical.

## Notes

- **Never** use `docker compose down -v` (preserves DB volumes)
- Blue uses a non-superuser DB role; schema changes are additive
- Red is intentionally vulnerable — do not deploy outside the lab
- Canary containers: `docker rm -f red-internal blue-internal` to clean up