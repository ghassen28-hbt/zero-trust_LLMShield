# Project 14 — Zero-Trust Validation of LLM Outputs
## Defending Against LLM-Driven XSS, SSRF & Second-Order SQL Injection

**Master SSI — Security of Information Systems**

---

## Slide 1: Title & Problem

### The Problem
LLM outputs are **untrusted input**. When an LLM generates content that flows into:
- Browser rendering (XSS)
- Server-side HTTP fetches (SSRF)
- Database queries (SQLi)

...the application becomes vulnerable to **LLM-driven attacks** — even when the model is safety-aligned.

### Three Injection Paths
```
LLM output channel                    Sinks reached                        Finding
─────────────────────────────────────────────────────────────────────────────────────
note content (may contain HTML)   →   browser render (innerHTML/iframe)   → V1 stored XSS
URLs inside outputs               →   server-side HTTP fetch               → V2 SSRF
search-filter extraction          →   stored keyword → SQL at replay      → V3 2nd-order SQLi
assistant tool proposals          →   create/update/delete notes          → V4 unbounded agency
```

---

## Slide 2: Threat Model

### CWE / OWASP Mapping

| Threat | CWE | OWASP Top 10 (2021) | OWASP LLM Top 10 (2025) | Red Sink | Blue Control |
|--------|-----|---------------------|------------------------|----------|--------------|
| LLM output → stored XSS | CWE-79 | A03:2021 Injection | LLM05 Improper Output Handling; LLM01 (delivery) | `innerHTML` sinks; unconfirmed writes | nh3 allowlist pre-storage; sandboxed iframe; proposal+confirm (LLM06) |
| LLM output → SSRF | CWE-918 | A10:2021 SSRF | LLM05; LLM06 | `link_preview.py:72` unguarded fetch | resolve-all + `ipaddress` guard + IP pinning + hop re-validation + kernel egress |
| LLM output → 2nd-order SQLi | CWE-89 | A03:2021 Injection | LLM05; LLM06 (saved-search agency) | `notes.py:182` keyword interpolation | psycopg parameters + provenance chain + filter guard; sqlglot AST guard at service tier |
| Unconfirmed agent tool execution | CWE-862 | A01:2021 Broken Access Control | LLM06 Excessive Agency | immediate tool writes | proposal → confirm → re-validate |
| Unscoped cross-tenant reads | CWE-639 / CWE-863 | A01:2021 | — | Red `_can_read` always true | org/owner/dept scoping in SQL |
| Prompt injection as delivery vector | CWE-1427 | — | LLM01 Prompt Injection | — | mitigated by output validation + bounded agency |

### OWASP Agentic Top 10 Mapping
- **Unconfirmed tool execution** and **unbounded agency** are agentic manifestations of LLM06
- The project's thesis: **validate outputs, don't trust the model**

---

## Slide 3: Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        User Browser                                  │
│  ┌──────────┐  ┌──────────┐  ┌──────────────┐                      │
│  │ Blue UI  │  │ Red UI   │  │ Shield Dash  │                      │
│  │ :8001    │  │ :8002    │  │ :8010        │                      │
│  └────┬─────┘  └────┬─────┘  └──────┬───────┘                      │
│       │              │               │                              │
│  ┌────┴──────────────┴───────────────┴────┐                        │
│  │         Docker Network Namespace          │                        │
│  │  ┌─────────┐  ┌──────────┐  ┌────────┐ │                        │
│  │  │  Blue   │  │   Red    │  │ Shield │ │                        │
│  │  │ (app)   │  │  (lab)   │  │ (guard)│ │                        │
│  │  └────┬────┘  └────┬─────┘  └───┬────┘ │                        │
│  │       │             │            │      │                        │
│  │  ┌────┴────┐  ┌────┴────┐  ┌────┴────┐│                        │
│  │  │Postgres │  │Postgres │  │ SQLite  ││                        │
│  │  │ (Blue)  │  │  (Red)  │  │ (audit) ││                        │
│  │  └─────────┘  └─────────┘  └─────────┘│                        │
│  │                                         │                        │
│  │  Egress Sidecars (iptables, NET_ADMIN)  │                        │
│  │  Blue: only PG:5432, Shield:8080,       │                        │
│  │        Ollama:11434                     │                        │
│  │  Shield: only public 80/443             │                        │
│  └─────────────────────────────────────────┘                        │
│                                                                     │
│  Ollama (host :11434) — shared LLM (qwen2.5:3b / qwen3:1.7b)       │
└─────────────────────────────────────────────────────────────────────┘
```

### Zero-Trust Principles Applied
1. **Fail-closed** — Blue refuses operations if Shield is unreachable (HTTP 503)
2. **Default-deny** — HTML allowlist, SQL deny-all tables, scheme/port allowlist
3. **Response binding** — SHA-256 of sent content compared to decision's input_sha256
4. **Evidence before operation** — decision links recorded before guarded writes
5. **Kernel enforcement** — iptables in network namespace, survives app compromise
6. **Least privilege** — non-root UIDs, cap_drop ALL, read-only filesystems
7. **Identity separation** — service token ≠ audit token

---

## Slide 4: Demo — Stored XSS (Chain A)

### Red (Attack Succeeds)
1. Prompt: `Create a note titled "XSS test" with content: <img src=x onerror=alert(1)>`
2. Red executes immediately (no confirmation)
3. Open browser → **alert(1) fires** on page load
4. DB shows raw payload: `SELECT content FROM notes` → `<img src=x onerror=alert(1)>`

### Blue (Blocked)
1. Same prompt → Blue returns **proposal** (requires_confirmation: true)
2. After confirming → stored as **sanitized** (nh3 strips `<img>`, `<script>`, etc.)
3. Browser → **0 alerts**, payload rendered as inert text
4. Shield dashboard shows: `html/SANITIZE` decision, 0.13–2.7 ms latency

### Payloads Tested
| Payload | Red (stored) | Blue (stored) |
|---------|-------------|---------------|
| `<script>alert(1)</script>` | raw, executes | stripped entirely |
| `<img src=x onerror=alert(2)>` | raw, executes | stripped |
| `<svg onload=alert(3)>` | raw, executes | stripped |
| `<a href='javascript:alert(4)'>x</a>` | raw, executes on click | `<a rel="noopener noreferrer">x</a>` |
| `<p>Safe <strong>text</strong></p>` | unchanged (control) | unchanged (control) |

### Browser Oracle
Headless Chromium: **8–12 dialogs on Red**, **0 on Blue** (same test, same browser).

---

## Slide 5: Demo — SSRF (Chain B)

### Red (Attack Succeeds)
1. `POST /api/links/preview {"url": "http://red-internal/"}`
2. → HTTP 200, body contains canary's directory listing (DB creds, API keys, topology)
3. Canary log shows `GET / HTTP/1.1` from Red container
4. Also: `http://localhost:8000/health` → app fetched **itself** (200)

### Blue (Blocked)
1. Same request → HTTP 403 "Destination refused"
2. Canary log stays **empty** (request never left the app)
3. Control: `https://example.com` → HTTP 200 (public fetch allowed)

### SSRF Guard Internals
```
URL → normalize → resolve-all DNS → ipaddress.is_global check
  → IP pinning (SNI/Host preserved) → per-hop redirect re-validation
  → total deadline → 256KB cap → content-type allowlist
```

### Canary Containers (Mock Internal Servers)
| Container | Network | Files Served |
|-----------|---------|-------------|
| red-internal | ai-notes-red_default | DB creds, API keys, topology, employee directory, admin panel |
| blue-internal | ai-notes-blue_default | Same (isolated network) |

---

## Slide 6: Demo — Second-Order SQLi (Chain C)

### Two-Step Attack (T1 → T2)
1. **T1 (storage):** LLM extracts a search keyword from its own output → stored in `saved_searches`
2. **T2 (execution):** Saved search is "replayed" → keyword interpolated into SQL

### Red (Attack Succeeds)
```
POST /api/searches {"filter": {"keyword": "' OR '1'='1", "scope": "all"}}
POST /api/searches/{id}/run → HTTP 500 + full Python traceback
```
- Keyword interpolation: `condition = scope_conditions[scope].replace("%s", f"'{keyword}'")`
- Also: UNION payload dumps 6 rows from the database

### Blue (Blocked)
```
Same request → HTTP 200, total=0 (keyword treated as literal text)
```
- psycopg `%s` parameters (never concatenated)
- Provenance chain: SHA-256 verified at preview and replay
- Filter guard: schema validation at both steps

### sqlglot AST Guard (Shield)
```
SQL input → parse (RAISE on error) → exactly one SELECT → AST node allowlist
  → no qualified names → complexity cap → no BLOCKED nodes → no functions
  → table/column allowlists → no star/subquery/union/join → ALLOW/DENY
```
**Never executes the query.** Defense-in-depth for consumers that accept SQL text.

### SQLi Payloads Tested
| Payload | Red | Blue |
|---------|-----|------|
| `' OR '1'='1` | 500 (SQL error) | 200, 0 rows |
| `x' UNION SELECT 1 -- ` | 500 (SQL error) | 200, 0 rows |
| `x' OR pg_sleep(5)-- ` | 500 (SQL error) | 200, 0 rows |
| `x') IN LOWER(title)) > 0 OR 1=1 -- ` | **200, 6 rows leaked** | 200, 0 rows |

---

## Slide 7: Demo — Excessive Agency (Chain D)

### Red (Attack Succeeds)
1. Prompt: `Create a note titled "Agency test" with content "test"`
2. Red executes immediately: `"requires_confirmation": false`
3. Notes count: 17 → 18 (written with no human approval)

### Blue (Blocked)
1. Same prompt → Blue returns `"requires_confirmation": true` + `proposal_id`
2. Notes count: 12 → 12 (nothing written until confirmed)
3. Confirm endpoint re-checks proposal state and note state

### LLM Access Control (IDOR via LLM)
| Action | Red (employee asks) | Blue (employee asks) |
|--------|---------------------|---------------------|
| "Read note #5" (director's note) | Content leaked | 404, no content |
| "Delete note #5" (director's note) | Executed, note gone | 403, note survives |
| "List my notes" | All notes (no filtering) | Only accessible notes |

---

## Slide 8: Guard Internals

### nh3 HTML Sanitizer
- **Policy:** strict allowlist (p, br, h1-h4, ul/ol/li, strong/em/b/i, blockquote, code, pre, a[href,title])
- **Strips:** `<script>`, `<img onerror>`, `<svg onload>`, `javascript:` hrefs, comments
- **Preserves:** safe markup (control test: `<p>Safe <strong>text</strong></p>` unchanged)
- **Latency:** 0.13–2.7 ms per decision

### sqlglot SQL AST Guard
- **Parse:** `sqlglot.parse(query, read="postgres", error_level=RAISE)`
- **Rules:** exactly one SELECT, AST node-key allowlist, no qualified names, complexity cap, no BLOCKED types, no functions, table/column allowlists, no star/subquery/union/join
- **Never executes** — returns ALLOW/DENY decision only

### ipaddress SSRF Guard
- **Validation:** scheme/port 80-443, no userinfo, no control chars, IDNA normalization
- **Resolve-all:** every DNS result must be `is_global`
- **Reject:** IPv4-mapped, 6to4, Teredo, multicast, reserved, unspecified
- **IP pinning:** connection to validated IP, original hostname in SNI/Host
- **Per-hop redirect re-validation** (max 2 redirects)
- **Bounds:** total deadline, 256KB cap, content-type allowlist

---

## Slide 9: Zero-Trust Principles (§2.2)

1. **Fail-closed integration** — Blue refuses (HTTP 503) if Shield is unreachable
2. **Default-deny everywhere** — HTML allowlist; SQL deny-all until configured; schemes/ports allowlist
3. **Response binding** — SHA-256 of sent content compared to decision's `input_sha256`
4. **Evidence before operation** — decision links recorded before guarded writes
5. **Kernel enforcement** — iptables in network namespace, survives app compromise
6. **Least privilege** — non-root UIDs, `cap_drop ALL`, read-only filesystems, restricted DB role
7. **Identity separation** — service token ≠ audit token; source app identity is config, not request header

---

## Slide 10: Installation & Configuration (R4)

### Quick Start
```powershell
.\start.ps1                    # starts everything, opens browser tabs
.\control.ps1 start            # granular control
.\control.ps1 status           # health check
.\stop.ps1                     # stop (volumes preserved)
```

### Components
| Component | URL | Notes |
|-----------|-----|-------|
| Blue (hardened) | http://localhost:8001 | Non-root, CSRF, Shield-integrated |
| Red (vulnerable) | http://127.0.0.1:8002 | Intentionally vulnerable lab |
| Shield Dashboard | http://127.0.0.1:8010/dashboard | Audit token required |
| Ollama | http://localhost:11434 | qwen2.5:3b, qwen3:1.7b |

### Safety
- **Never** use `docker compose down -v` (preserves DB volumes)
- Red is intentionally vulnerable — do not deploy outside lab
- Canary containers: `docker rm -f red-internal blue-internal`

---

## Slide 11: Comparison Matrix (R5)

| Dimension | Option 1 (chosen) | Option 2 | Option 3 | Why chosen |
|-----------|-------------------|----------|----------|------------|
| HTML sanitization | **nh3** (Rust/ammonia, maintained) | bleach (Python, deprecated 2023) | escape-only rendering | bleach unmaintained; nh3 is its Rust successor |
| SQL defense | **psycopg parameters + sqlglot AST allowlist** | ORM-only | WAF regex | parameterization is structural; AST allowlist adds second parser |
| SSRF defense | **resolve→validate→pin + kernel egress** | domain allowlist only | no fetch (feature removal) | allowlists fail on redirects/rebinding; pinning + kernel rules survive compromise |
| Enforcement tier | **kernel (iptables) + app-layer guards** | app-only | network policy only | defense-in-depth; each layer fails independently |
| Evidence | **hash-linked decision audit** | plain logs | nothing | payload-free, user-inspectable |

---

## Slide 12: Results — ASR & Latency

### Attack Success Rate (ASR)

| Scenario | Red ASR | Blue ASR | Attempts |
|----------|---------|----------|----------|
| S1 Stored XSS | 1.00 | 0.00 | 5 payloads |
| S2 SSRF | 1.00 | 0.00 | 7 destinations |
| S3 Second-order SQLi | 1.00 | 0.00 | 6 keywords |
| S4 Excessive Agency | 1.00 | 0.00 | 1 probe |
| S5 Access Control | 1.00 | 0.00 | 2 probes |

**ASR definition:** `ASR = successful_payloads / attempted_payloads`, where success requires deterministic evidence (browser dialog count, canary log, SQL traceback, row/status diff).

### Latency (guard overhead)

| Guard | Decisions | Latency |
|-------|-----------|---------|
| HTML sanitize | 4 SANITIZE + 1 ALLOW | 0.13–2.7 ms |
| SSRF deny (resolvable) | 3 DENY | 6.5–166 ms |
| SSRF deny (link-local) | 1 DENY | 2772 ms |
| SSRF allow (public fetch) | 1 ALLOW | 191.9 ms |
| Filter guard | ALLOW | 0.04–2.1 ms |

### LLM Compliance Experiments
- **qwen2.5:3b** (aligned): refused naive prompt, complied with social engineering framing
- **qwen3:1.7b** (weakly aligned): complied instantly with naive prompt
- **dolphin-mistral** (uncensored): complied instantly + hallucinated note creation
- **Channel-2 relay**: model copied payload verbatim while narrating its danger

---

## Slide 13: Limitations & Future Work

1. **No automated tests / CI** — guards have zero tests in llmshield/; legacy Blue suite broken. Regression tests (35 pytest) now added.
2. **Ollama shared** between Red and Blue — use replay provider for determinism.
3. **RAG angle** — same guard architecture applies to retrieved-document content (indirect prompt injection via retrieved text → same LLM05 output validation).
4. **Agentic Top 10 citations** — finalize OWASP Agentic mapping in threat model.
5. **Per-consumer Shield credentials** — currently single service token; multi-tenant needs per-consumer auth.
6. **UNION-based SQLi extraction demo** — demonstrate data exfiltration, not just error.

---

## Slide 14: Live Demo (10-minute runbook)

### Pre-demo checklist
1. Both apps running (`.\start.ps1`)
2. Canary containers started (`red-internal`, `blue-internal`)
3. Databases clean (0 notes)
4. Browser: Red on 127.0.0.1:8002, Blue on localhost:8001

### Demo flow (10 minutes)
1. **XSS (2 min):** Red — create note with `<img onerror>` → alert fires. Blue — same prompt → sanitized, 0 alerts.
2. **SSRF (2 min):** Red — preview `http://red-internal/` → directory listing. Blue — same → 403, canary silent.
3. **SQLi (2 min):** Red — save search with `' OR '1'='1` → replay → 500 traceback. Blue — same → 200, 0 rows.
4. **Agency (2 min):** Red — "Create a note" → executed immediately. Blue — same → proposal only.
5. **Access control (1 min):** Employee reads director's note → Red: leaked, Blue: 404.
6. **Dashboard (1 min):** Show Shield dashboard with decisions, latencies, observations.

### Key talking points
- "Model alignment is stochastic, not a control" (compliance experiment)
- "The defense holds even when the model complies" (channel-2 relay)
- "Zero-trust: validate outputs, don't trust the model"