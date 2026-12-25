# LLMShield — AI Notes Red vs. Blue

**Project 14 · Zero-Trust Validation of LLM Outputs · Master SSI**

**Authors:** [MoKhalilNafati](https://github.com/MoKhalilNafati) and [ghassen28-hbt](https://github.com/ghassen28-hbt)

LLMShield is a local security lab built around two versions of an AI notes app. **Red** is intentionally vulnerable and provides the baseline. **Blue** uses the same local Ollama model (`qwen2.5:3b`) and applies deterministic checks before untrusted content reaches sensitive operations. **LLMShield** is the independent guard and audit service.

> Run this lab locally with synthetic data. Do not expose Red to a shared network or the internet.

## What the lab demonstrates

| Scenario | Blue defense | Verification |
| --- | --- | --- |
| **S1 · Stored XSS** | Shield sanitizes HTML with an `nh3` allowlist before storage. Blue renders plain notes as text. | The harness compares stored content. Browser execution is a separate check. |
| **S2 · SSRF** | Shield validates outbound destinations and redirects. Blue also applies network egress rules. | The harness checks responses and whether the internal canary received a request. |
| **S3 · Second-order SQL injection** | Blue validates AI-extracted search filters and binds saved values as SQL parameters when replaying the search. | The harness checks replay responses for SQL errors or unexpected rows. |

Blue and Red run in separate Docker Compose stacks with separate PostgreSQL databases. Shield writes guard decisions and lab observations to SQLite and exposes an authenticated, server-rendered dashboard.

## Run locally on Windows

### First-time setup

Install **Docker Desktop** with Linux containers and Docker Compose v2, **Python 3.12+**, and **Ollama**. Open Docker Desktop and Ollama, then run these commands from the repository root in PowerShell:

```powershell
ollama pull qwen2.5:3b

Copy-Item ai-notes-blue/.env.example ai-notes-blue/.env
Copy-Item ai-notes-red/.env.example ai-notes-red/.env
python ai-notes-blue/scripts/init_secrets.py
python llmshield/init_secrets.py
```

Run the copy commands only if the destination `.env` files do not already exist. Replace the example database passwords in both `.env` files (including their matching `DATABASE_URL` values), and set a unique `RED_LAB_PASSWORD` in `ai-notes-red/.env`.

On a fresh Blue database, create the first director **before** running `start.ps1`, which provisions the harness accounts. Start Blue and run its interactive bootstrap:

```powershell
.\control.ps1 start -Mode blue
docker compose -f ai-notes-blue/docker-compose.yml -f ai-notes-blue/compose.dashboard.yml exec app python -m backend.bootstrap_admin
```

Use `director@blue.local` for the demo and choose a local password of at least 12 characters. Red creates its demo account automatically on startup.

### Start, check, and stop

```powershell
.\start.ps1             # Start both apps and open browser tabs
.\control.ps1 status    # Check service health and URLs
.\stop.ps1              # Stop the lab and preserve data
```

Use `.\start.ps1 -NoBrowser` to skip opening tabs. The launcher starts the internal SSRF canaries and provisions dedicated harness accounts. Avoid `docker compose down -v`, which deletes the local database and audit volumes.

| Service | URL | Sign-in |
| --- | --- | --- |
| Blue | [localhost:8001](http://localhost:8001) | `director@blue.local` and the password chosen at bootstrap |
| Red | [127.0.0.1:8002](http://127.0.0.1:8002) | `lab@red.local` and `RED_LAB_PASSWORD` from `ai-notes-red/.env` |
| Shield | [127.0.0.1:8010/dashboard](http://127.0.0.1:8010/dashboard) | Basic auth: `audit` and the token from `llmshield/.secrets/audit_token` |

Use `localhost` for Blue and `127.0.0.1` for Red so their browser sessions stay separate.

## Verification and results

On the dashboard, **Recent decisions** shows individual guard calls. **Lab Verification** and **Run History** show measured outcomes when the audit store contains lab observations. A guard’s `ALLOW`, `SANITIZE`, or `DENY` verdict alone does not establish whether an attack succeeded.

### Recorded run · 14 December 2026

Run `run-20261214-123633-58150f` recorded **154 observations**. The table uses the dashboard’s measured-trial denominators; benign controls, unreachable targets, and test errors are excluded from attack success rate (ASR).

| Scenario | Red ASR | Blue ASR |
| --- | ---: | ---: |
| Stored XSS (storage only) | 100% (24/24) | 0% (0/23) |
| SSRF | 100% (18/18) | 0% (0/19) |
| Second-order SQL injection | 100% (27/27) | 0% (0/27) |

All five Blue benign controls passed. One Blue XSS note creation returned HTTP 503 and was excluded from the measured trials. Latency in the run report is end-to-end probe time; dashboard guard latency measures the security decision separately. These results describe the tested corpus on the local lab.

## Repository guide

| Path | Contents |
| --- | --- |
| [`ai-notes-blue/`](ai-notes-blue/) | Hardened FastAPI app, UI, PostgreSQL schema, and Compose configuration |
| [`ai-notes-red/`](ai-notes-red/) | Intentionally vulnerable baseline |
| [`llmshield/`](llmshield/) | Guard API, policies, audit storage, and dashboard |
| [`lab/harness/`](lab/harness/) | Verification harness, run instructions, and results |
| [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) · [`DEMO_GUIDE.md`](DEMO_GUIDE.md) | Live-demo runbook and walkthrough |
| [`PRESENTATION.md`](PRESENTATION.md) · [`PROJECT14_ASSIGNMENT_MAP.md`](PROJECT14_ASSIGNMENT_MAP.md) | Presentation outline and assignment mapping |

## Credentials and Git history

Keep `.env` files, `.secrets/`, and local databases out of commits. Earlier commits contained lab credentials; treat those values as exposed and generate fresh credentials for your local setup. Removing a file from the current checkout does not remove it from Git history.
