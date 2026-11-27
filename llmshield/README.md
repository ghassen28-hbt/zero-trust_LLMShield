# LLMShield V1

Independent Python security engine and authenticated FastAPI service for untrusted LLM outputs. No dependency on AI Notes or Ollama.

```mermaid
flowchart LR
    Blue[AI Notes Blue backend] -->|Service credential| API[LLMShield FastAPI]
    API --> Engine[Policy Engine]
    Engine --> HTML[nh3 HTML Guard]
    Engine --> SSRF[IP-pinned safe_fetch]
    Engine --> SQL[sqlglot AST Guard]
    API --> Audit[(Payload-free SQLite audit)]
    Audit --> Dashboard[Independent dashboard]
    Admin[Administrator] -->|Audit credential| Dashboard
```

## Start

Run `python init_secrets.py` from this directory to generate missing credentials. Existing credentials are preserved. Standalone: `docker compose up --build -d`. With Blue: run `docker compose up --build -d` from `ai-notes-blue/`.

For local dashboard and Swagger access, append `-f docker-compose.yml -f compose.dashboard.yml` before `up --build -d`. Open http://127.0.0.1:8010/dashboard (username `audit`, password in `llmshield/.secrets/audit_token`) or http://127.0.0.1:8010/docs. Without this optional override, no LLMShield host port is published. Never put either token into frontend code. Configure HTTPS before exposing the admin interface beyond this local workstation.

The service token authorizes guards; the separate audit token authorizes decisions and dashboard. Both support environment variables or mounted secret files. Tokens must contain at least 32 characters. SQLite audit persists in a separate Docker volume.

## API

Guard endpoints accept `{"value":"untrusted input","run_id":"optional"}` with `Authorization: Bearer <service token>`:

- `POST /api/v1/guard/html`: nh3 allowlist, sanitized HTML and original input SHA-256.
- `POST /api/v1/guard/url`: destination validation only; not authorization for a later unrestricted fetch.
- `POST /api/v1/guard/fetch`: DNS validation, IP-pinned HTTP fetch, redirect validation, total deadline, content-type and byte limits, no environment proxies.
- `POST /api/v1/guard/sql`: PostgreSQL AST allowlist; never executes SQL.
- `POST /api/v1/guard/filter`: structured search-filter schema check.
- `GET /api/v1/decisions` and `/{id}`: audit-token protected.
- `GET /health`, `GET /ready`: service and configuration readiness.

Decisions contain ID, timestamp, guard, status, reason, rule, input SHA-256, latency and sanitized output where relevant. For operator triage the audit also keeps a bounded, whitespace-collapsed **input preview** (first `LLMSHIELD_AUDIT_PREVIEW_CHARS` characters, default 96; set `0` to restore fully payload-free audits). Full raw payloads are never stored. Correlation IDs are returned in headers and recorded. The source application is operator-configured with LLMSHIELD_SOURCE_APP, rather than trusted from a request header. Policy denials return a structured DENY decision (HTTP 200); invalid requests return 422, authentication failures 401, oversized bodies 413, unavailable service 503.

## Policy and package

Use `PolicyEngine(Policy(...))` directly from Python, or configure the API using validated `LLMSHIELD_POLICY_JSON`. Default HTML tags preserve paragraphs, headings, emphasis, lists and safe links. Public HTTP(S) destinations on ports 80/443 are the default. The optional exact-host `url_allow_hosts` private-address exception is intended only for explicitly authorized isolated laboratory fixtures and is empty by default.

Install the reusable package with `pip install ./llmshield` from the project root. Import `PolicyEngine` from `llmshield` and `Policy` from `llmshield.policy`. For example, `PolicyEngine().evaluate("html", "<p>Hello</p>")` returns a typed decision without starting the API. The API accepts policies only from operator configuration, never from request bodies.

SQL defaults deny every table until `sql_tables` and `sql_columns` are configured. V1 deliberately supports a narrow SELECT subset, rejecting functions, qualified tables, joins, subqueries, wildcards and unsupported AST expressions. It is not an authorization system or a substitute for database limits.

## Blue integration

Blue calls LLMShield before every HTML note write and before formatted preview on reopening. Original LLM archives are preserved. Blue persists decision links with request correlations, resource IDs and archive hashes where available; authenticated users can inspect their own links at `/api/security/decisions`. The sanitized preview is displayed in a sandboxed iframe. Historical list excerpts are escaped. Plain text CRUD and tool calling retain their existing behavior.

Link Preview requires an authenticated user and consumes LLMShield's fetch result; Blue performs no second HTTP fetch. AI search filters are checked at preview and saved-search replay. Complete LLM-generated SQL is not accepted by AI Notes: SQL Guard remains available to independent consumers, while Blue's psycopg parameters and server-side identifiers protect its T2 query.

Saved searches and previews now have nullable ownership columns; new records are user-scoped. Existing rows without ownership remain stored but hidden until deliberately assigned. This additive schema change has been applied to Blue. No data or volumes were deleted.

## Operation and limits

The dashboard uses real audit records for totals, statuses, guard activity, latency and recent events. It displays no invented observations. Red has no LLMShield credentials or integration. Original `ai-notes/` remains untouched. Blue PostgreSQL is no longer host-published. Blue now uses a restricted runtime database role, separate canonical browser hostname, non-root web process and kernel egress allowlist. Ollama remains the shared host service, reachable only on its configured port from Blue.

LLMShield runs as a non-root user with dropped capabilities and a read-only root filesystem. A separate network-namespace container, with only NET_ADMIN and no credentials, applies a kernel public-HTTP(S) egress policy before the API starts. The laboratory private-host exception in application policy alone cannot override this kernel rule. Keep its audit volume and secret files private. SQLite is suitable for this single-instance V1; retention, credential rotation, quotas and distributed deployment are not implemented.

The revised build includes no Promptfoo, automated suite, attack harness or attack dataset. Earlier demo containers were stopped and their volumes retained. Final verification uses service startup and direct API checks. No attack-success rate is claimed.

Verified on 2026-11-25: Docker startup and health checks for Blue, PostgreSQL and LLMShield; Python/JavaScript syntax; health/readiness/Swagger HTTP 200; audit/dashboard HTTP 401 without credentials and HTTP 200 with the audit credential; benign HTML through Blue; a configured read-only SQL decision; and an HTTPS fetch of `example.com` through Blue returning HTTP 200. These checks establish startup and basic integration, not comprehensive security coverage or Red/Blue attack outcomes. The native Windows nh3 import was blocked by local application-control policy; the Docker Linux deployment works.

Library references: [nh3 sanitization](https://nh3.readthedocs.io/en/stable/), [SQLGlot parser](https://sqlglot.com/), [HTTPcore extensions](https://www.encode.io/httpcore/extensions/).
