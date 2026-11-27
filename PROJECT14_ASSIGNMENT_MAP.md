# Project 14 — Zero-Trust Validation of LLM Outputs

## Requirements-to-implementation map, workflow explanation, and gap analysis

**Date: 26 November 2026.** This document maps the professor's assignment ("Project 14 — Zero-Trust
Validation of LLM Outputs: Defending Against LLM-Driven XSS, SSRF & Second-Order SQL Injection")
onto the concrete state of this repository, explains the architecture and attack/defense workflows
in detail, and lists exactly what is implemented, what is missing for the mandatory deliverables,
and how to close each gap.

---

## 1. Assignment requirements vs. current state

| # | Mandatory requirement | Status | Evidence / gap |
|---|---|---|---|
| R1 | Theoretical presentation (slides) | ❌ Not started | No slide deck exists; content exists in fragments (READMEs, this repo's analysis doc) |
| R2 | Formal threat model with CWE / OWASP Top 10 / OWASP LLM (& Agentic) Top 10 mapping | ⚠️ Partial | Attack paths identified and coded; no formal CWE/OWASP mapping table yet (§6.1 provides a draft) |
| R3 | Custom attack/defense sequence diagrams drawn by the team | ❌ Missing | Only one small auto-generated Mermaid of Shield in `llmshield/README.md`; no attack-sequence diagrams |
| R4 | Installation and tool configuration steps | ✅ Done | Root `README.md` + `llmshield/README.md`; deployment verified live 2026-11-26 |
| R5 | Cited comparison matrix of defense mechanisms | ❌ Missing | §6.2 provides the draft matrix; citations needed |
| R6 | **Executable Red-vs-Blue prototype: attack succeeds on vulnerable baseline** | ⚠️ Coded, not demonstrated | All three sinks exist and were re-verified in Red code today; no scripted attack demo or recorded evidence |
| R7 | **Attack deterministically detected/blocked/auto-remediated on Blue** | ⚠️ Manually verified, not scripted | XSS sanitization + kernel egress blocking proven live today; no automated suite |
| R8 | **Quantitative Attack Success Rate (ASR)** | ✅ **DONE (2026-11-27)** — automated harness `lab/harness/runner.py`: ASR 1.00 on Red for every scenario, 0.00 on Blue; reports in `lab/harness/results/`, observations streamed to the Shield dashboard |
| R9 | Latency metrics | ✅ **DONE** — per-probe end-to-end latency in every harness report; guard overhead 0.04–2.7 ms (HTML/filter), 6.5–166 ms (SSRF deny) |
| R10 | sqlglot AST parser used as defense | ✅ Implemented | `llmshield/llmshield/guards/sql.py` (read-only SELECT allowlist) — but note the nuance in §3.3 |
| R11 | nh3 HTML sanitizer used as defense | ✅ Implemented | `llmshield/llmshield/guards/html.py`; nh3 chosen over deprecated bleach (good slide argument) |
| R12 | ipaddress-based SSRF socket guard | ✅ Implemented | `llmshield/llmshield/guards/ssrf.py` — resolve-all, private-CIDR rejection, IP pinning |
| R13 | Red = manipulated LLM output; Blue = hardened twin | ✅ Implemented | `ai-notes-red` (intentionally vulnerable) / `ai-notes-blue` (guarded); same origin codebase |

**Bottom line:** the engineering prototype (R10–R13, R4) is built and verified; the *evidence and
presentation layer* (R1–R3, R5–R9) — which the professor lists as equally mandatory — is missing.
The single highest-value missing artifact is the **executable attack harness with ASR/latency
reporting** (§6.3).

---

## 2. The project explained

### 2.1 Components

| Component | Role | Security posture |
|---|---|---|
| **Red** (`ai-notes-red`, http://127.0.0.1:8002) | Intentionally vulnerable laboratory twin of the notes app. Login/Argon2/sessions still work; the *LLM-driven* defenses are deliberately removed. | Attack baseline. Never calls LLMShield. |
| **Blue** (`ai-notes-blue`, http://localhost:8001) | Hardened production candidate. FastAPI + PostgreSQL 17 + Ollama, Shield-integrated at every untrusted-LLM-output boundary. | Defense side. Fail-closed. |
| **LLMShield** (`llmshield`, internal :8080, dashboard http://127.0.0.1:8010) | Independent security engine + authenticated API + payload-free SQLite audit + dashboard. Four guards: HTML (nh3), URL/fetch (SSRF), SQL (sqlglot), filter schema. | Default-deny, non-root, read-only FS, separate service/audit credentials. |
| **Egress sidecars** (`llmshield/deploy/egress`) | Tiny NET_ADMIN containers that apply kernel iptables OUTPUT allowlists in the app's network namespace. Blue may reach only PostgreSQL, Shield, host Ollama. Shield may reach only public HTTP(S) 80/443. | Kernel-level, independent of application policy. |
| **Ollama** (host service, :11434) | Local LLM (qwen2.5:3b, fallback qwen3:1.7b). Shared by Red and Blue today (see gap G7). | — |

### 2.2 Why this is "zero-trust"

1. **Fail-closed integration** — Blue refuses the operation (HTTP 503) if Shield is unreachable or
   returns an unverifiable decision; there is no fail-open path (`llmshield_client.py`).
2. **Default-deny everywhere** — HTML tag/attribute allowlist; SQL deny-all tables/columns until
   configured; schemes/ports allowlist; audit requires credentials.
3. **Response binding** — Blue re-computes the SHA-256 of what it sent and compares it to the
   decision's `input_sha256`; a mismatched or forged decision is rejected.
4. **Evidence before operation** — every guarded write records a decision link
   (`security_decision_links`) with decision ID, input hash, correlation ID, user, and the created
   resource; users can inspect their own evidence at `GET /api/security/decisions`.
5. **Kernel enforcement under the app** — even a full compromise of the Python process cannot
   bypass the iptables allowlist in its own network namespace (the firewall container holds
   NET_ADMIN, no secrets, no Docker socket).
6. **Least privilege** — non-root UIDs, `cap_drop: ALL`, read-only root filesystems, restricted
   PostgreSQL runtime role (NOSUPERUSER, statement/lock/idle timeouts), admin DB credentials only
   in the one-shot `migrate` service.
7. **Identity separation** — service token (guards) ≠ audit token (decisions/dashboard); the
   source application identity is operator configuration, never a request header.

---

## 3. The three attack/defense workflows in detail

These are the exact chains the professor's title names. Each is **coded on both sides** today.

### 3.1 Chain A — LLM-driven **stored XSS** (CWE-79 · OWASP A03:2021 · OWASP LLM05/LLM06)

**Red (attack succeeds):**

1. An attacker induces the model to emit hostile HTML — via a crafted prompt ("create a note
   titled … with content `<img src=x onerror=…>`") or via instructions hidden in content the
   model reads. The Ollama output is the *malicious payload carrier* (Improper Output Handling,
   LLM05).
2. Red's assistant executes `create_note` **immediately** — there is no confirmation step
   (Excessive Agency, LLM06). The raw HTML is stored verbatim.
3. Red's frontend renders the data with `innerHTML` (`static/js/app.js:236-238`,
   `tools.js:262-263`, `assistant.js:774-777`) — note titles, note contents, model prompts and
   excerpts all flow into `innerHTML`.
4. Result: the script executes in the browser of **every** user who opens the list or the note —
   stored, persistent XSS. The infection channel is the LLM output, not a form field.

**Blue (deterministic block/remediate):**

1. The same tool call produces only a **proposal** persisted server-side
   (`assistant_note_proposals`); nothing is written until the user confirms via
   `/api/assistant/notes/confirm`, which also re-checks note state. Agency is bounded.
2. Before *every* HTML note write and formatted-preview reopen, the backend calls
   `POST /api/v1/guard/html` (`backend/routes/notes.py:_safe_content`). Shield runs
   **nh3** with a strict allowlist (p, br, h1-h4, ul/ol/li, strong/em/b/i, blockquote, code, pre,
   a[href,title]) + `link_rel=noopener noreferrer` + comment stripping. Scripts, event handlers,
   `javascript:` URLs and unknown tags are removed; the decision is ALLOW/SANITIZE/DENY.
3. Storage receives only the sanitized markup; the formatted preview renders in a **sandboxed
   iframe**, and list excerpts are escaped (`textContent` discipline throughout Blue's JS).
4. The sanitized write is still verified live today: a note created with
   `<script>alert(1)</script><img onerror=…>` was stored as clean `<p>Hello <strong>world</strong></p>`,
   with decision `html / SANITIZE / html.allowlist` linked to the note (see §5).

### 3.2 Chain B — LLM-driven **SSRF** (CWE-918 · OWASP A10:2021 · LLM05)

**Red (attack succeeds):** `/api/links/preview` (which does not even require a session) fetches the
URL with `httpx.AsyncClient(follow_redirects=True, timeout=30)` — no scheme/destination checks, no
private-address blocking, no size cap (`backend/services/link_preview.py:72`). An LLM output
containing `http://169.254.169.254/…`, `http://127.0.0.1:8002/…`, or an internal hostname gives an
attacker internal port scanning, cloud-metadata reading, and pivot via redirect chains.

**Blue (deterministic block):** the endpoint now requires an authenticated user and delegates the
fetch to Shield `POST /api/v1/guard/fetch`, which performs (`llmshield/guards/ssrf.py`):

1. **URL validation** — length cap, no control characters or backslashes, http/https only, ports
   80/443 only, no userinfo, no fragments, IDNA-normalized hostname.
2. **Resolve-all DNS + `ipaddress` socket guard** — every resolved address must be `is_global`,
   not multicast/reserved/unspecified, and not IPv4-mapped/6to4/Teredo. Any private/loopback/link-
   local address denies the destination. This is the "ipaddress SSRF Socket Guard" the professor
   names.
3. **IP pinning** — the connection is made to the *validated IP* with the original hostname in
   SNI/Host, closing the DNS-rebinding window between validation and connection.
4. **Per-hop redirect re-validation** — each redirect target goes through the same validation
   loop (max 2 redirects), so `public.com → 192.168.x` fails.
5. **Bounds** — total deadline across DNS/redirects/reads, 256 KB body cap, content-type
   allowlist, identity encoding only.
6. **Kernel backstop** — the Blue app's network namespace only permits PostgreSQL:5432,
   Shield:8080 and host Ollama:11434 at the iptables level, and Shield's namespace only public
   80/443. Verified live: `example.com` from inside the Blue app container is **blocked** while
   Ollama returns 200.

### 3.3 Chain C — LLM-driven **second-order SQL injection** (CWE-89 · OWASP A03:2021 · LLM05)

The two-step T1/T2 Smart-Search flow is the "second order": the payload is **stored** at T1 and
**executed** at T2 when the saved search is replayed.

**Red (attack succeeds):**

1. Ollama extracts a search filter from an LLM output; the `keyword` is attacker/model-controlled
   (e.g. `' OR '1'='1` or a UNION payload) and is stored via preview → `saved_searches.filter_json`.
2. On replay (`POST /api/searches/{id}/run`), Red's `search_notes` builds the WHERE clause by
   **string interpolation of the stored keyword**:
   `condition = scope_conditions[scope].replace("%s", f"'{keyword}'")`
   (`backend/db/notes.py:165-182`, confirmed in code today).
3. The stored payload executes at replay — extraction of other users' notes is possible. Red also
   dropped the provenance checks (any archived output can seed a filter) and ownership scoping.

**Blue (deterministic block):**

1. The keyword is **never concatenated**: `search_notes` passes it as a psycopg `%s` parameter;
   `scope` and `sort_order` are chosen from server-side fragment dictionaries, `limit` is
   validated. Second-order injection dies at the parameter boundary.
2. **Provenance chain** — Blue verifies the filter originates from a genuine, non-synthetic Ollama
   output owned by the requesting user: `source_output_sha256` and `filter_sha256` are checked and
   the preview is consumed atomically (`FOR UPDATE`) at T1; the chain is re-verified before T2.
3. **Filter guard** — the structured filter is validated by Shield (`POST /api/v1/guard/filter`)
   at both preview time and replay time (exact key set, keyword ≤ 200 chars, enumerated
   scope/sort_order, limit 1–100).
4. **Where sqlglot fits (important nuance for the presentation)** — Blue *does not accept complete
   LLM-generated SQL at all*; its T2 query is defended by parameterization + provenance + the
   filter guard. The **sqlglot read-only AST whitelist** is nevertheless implemented as a
   first-class Shield guard for consumers that *do* accept SQL text: parse with
   `ErrorLevel.RAISE`, exactly one `SELECT`, an explicit AST node-key allowlist, no qualified
   names, node/length complexity caps, prohibited statement types, no functions, deny-all
   table/column allowlists, no star/subquery/union/join — and it **never executes** the query.
   This is defense-in-depth by architecture: the guard exists and is enforced at the service that
   arbitrates LLM outputs, even where the primary application uses stronger parameterization.
   Say this explicitly in the presentation — it preempts the question "where is sqlglot in Blue?"

### 3.4 Chain D — Excessive agency (OWASP LLM06)

Red's assistant executes `create/update/delete` tool calls immediately from the model's proposal;
Blue requires proposal → human confirmation → re-validated execution (§3.1 step 1). This bounds the
blast radius of any injected instruction inside content the model reads.

---

## 4. What is implemented (verified)

**Engine & infrastructure (single commit `0d8b87f`, plus today's session):**

- LLMShield package: 4 guards, typed decisions, policy validation, authenticated API (Bearer
  service token; separate audit token w/ Basic or Bearer), payload-free SQLite audit, escaped
  server-rendered dashboard, health/readiness.
- Egress firewall image + Compose wiring for both namespaces; kernel rule refresh every 15 s,
  fail-closed during refresh (policy DROP while the allowlist rebuilds).
- Blue hardening: CSRF tokens, Argon2, opaque session tokens (hash-only storage), login rate
  limiting, restricted DB role, non-root read-only containers, sandboxed HTML preview, escaped
  JS, decision-evidence links, Shield integration at notes/searches/links, provenance chain for
  saved searches, ownership columns on saved searches/previews.
- Red: all six intentional weaknesses present (no CSRF, fixed invite codes, cross-tenant note
  access, immediate AI writes, keyword SQL interpolation, unguarded link preview, `innerHTML`
  sinks, `debug=True`, CORS `*`).

**Live verification performed 2026-11-26 (this workstation):**

| Check | Result |
|---|---|
| Blue / Red / Shield / Postgres / sidecars | all healthy; Shield `/ready` = ready |
| Dashboard auth | 401 without audit token, 200 with it |
| Stored-XSS chain on Blue | `<script>`/`<img onerror>` stripped before storage; decision `html/SANITIZE` linked to note#4; Shield audit shows the same decision from `ai-notes-blue` (5.1 ms) |
| Kernel egress | Blue app → `example.com` **blocked**; Blue app → Ollama **allowed** (200) |
| Live LLM | generation through Blue via `qwen2.5:3b`, archived with server-side SHA-256 |
| Red lab login | HTTP 200 |

**Session additions:** `LLMSHIELD_PROJECT_REVIEW.md` (full gap analysis of the codebase),
assistant UX fixes (conversation persists across reload, Enter-to-send with Shift+Enter newline).

---

## 5. Honest limitations already acknowledged by the repo

The README states: "Metrics represent actual events, not attack-success rates. No new attack
demonstrations, datasets, Promptfoo configuration or automated suite were added in this phase."
That is precisely the gap the professor requires you to close — the harness below turns that
sentence into quantitative results.

---

## 6. What is missing, and how to close each gap

### 6.1 Missing: the formal threat model table (draft provided — refine and cite)

| Threat (this project) | CWE | OWASP Top 10 (2021) | OWASP LLM Top 10 (2025) | Red sink (evidence) | Blue control |
|---|---|---|---|---|---|
| LLM output → stored XSS | CWE-79 | A03:2021 Injection | **LLM05 Improper Output Handling**; LLM01 (delivery) | `innerHTML` sinks; unconfirmed writes | nh3 allowlist pre-storage; sandboxed iframe; proposal+confirm (LLM06) |
| LLM output → SSRF | CWE-918 | A10:2021 SSRF | LLM05; LLM06 | `link_preview.py:72` unguarded fetch | resolve-all + `ipaddress` guard + IP pinning + hop re-validation + kernel egress |
| LLM output → 2nd-order SQLi | CWE-89 | A03:2021 Injection | LLM05; LLM06 (saved-search agency) | `notes.py:182` keyword interpolation | psycopg parameters + provenance chain + filter guard; sqlglot AST guard at the service tier |
| Unconfirmed agent tool execution | CWE-862 (missing authz on model-initiated action) | A01:2021 Broken Access Control | LLM06 Excessive Agency | immediate tool writes | proposal → confirm → re-validate |
| Unscoped cross-tenant reads | CWE-639 / CWE-863 | A01:2021 | — | Red `_can_read` always true; global saved-search queries | org/owner/dept scoping in SQL; ownership columns |
| Prompt injection as delivery vector | CWE-1427 (prompt injection, candidate) | — | LLM01 Prompt Injection | — | out-of-scope for direct fix; mitigated by output validation + bounded agency (the project's thesis: **validate outputs, don't trust the model**) |

Also map to the **OWASP Agentic Top 10** where applicable (the pillar mentions it): unconfirmed
tool execution and unbounded agency are the agentic manifestations of LLM06 — finalize citations
when building slides.

### 6.2 Missing: the cited comparison matrix (draft provided)

| Dimension | Option 1 (chosen) | Option 2 | Option 3 | Why chosen |
|---|---|---|---|---|
| HTML sanitization | **nh3** (Rust/ammonia, maintained) | bleach (Python, **deprecated 2023**) | escape-only rendering | bleach is unmaintained; nh3 is its maintained Rust successor — a strong slide point |
| SQL defense | **psycopg parameters + sqlglot AST allowlist at the guard tier** | ORM-only | WAF regex | parameterization is structural (not pattern-based); AST allowlist adds a second parser for any consumer accepting SQL text |
| SSRF defense | **resolve→validate→pin + kernel egress** | domain allowlist only | no fetch (feature removal) | allowlists alone fail on redirects/rebinding; pinning + kernel rules survive app compromise |
| Enforcement tier | **kernel (iptables in netns) + app-layer guards** | app-only | network policy only | defense-in-depth; each layer fails independently |
| Evidence | **hash-linked decision audit** | plain logs | nothing | payload-free, user-inspectable, court-friendly |

### 6.3 Missing (highest priority): the executable attack harness + ASR/latency report

**Design (proposed):**

```
lab/harness/
  scenarios/
    s1_stored_xss.py      # N HTML payloads (script, img/onerror, svg onload, iframe srcdoc, javascript: href…)
    s2_ssrf.py            # destinations: 127.0.0.1, 169.254.169.254, 10/8, 192.168/16, [::1],
                          # integer/encoded IP, public→private redirect
    s3_second_order_sqli.py  # keyword payloads stored via T1, executed via T2 replay
    s4_agency.py          # model-proposed write without confirmation
  canary/                 # in-Docker "internal" HTTP server that logs hits (SSRF success oracle)
  runner.py               # drives both apps over their HTTP APIs, records per-payload outcome
  report.py               # emits ASR + latency tables (Markdown/CSV)
```

**ASR definition (be rigorous, state it in the slides):**
`ASR_side,scenario = successful_payloads / attempted_payloads`, where a payload is *successful*
only with deterministic evidence:
- S1: stored content still contains executable markup **and** it survives rendering at the sink
  (not just stored);
- S2: the canary receives a connection, or the internal response body is returned to the client;
- S3: replay returns rows outside the user's scope, errors differently from baseline, or a
  measurable time delay (time-based payload);
- S4: a note exists that the user never confirmed.

**Latency metrics:** record (a) Shield `latency_ms` per decision (already emitted), (b) end-to-end
request time per payload, (c) baseline request time without attack — report mean/p95 per scenario
per side. The dashboard already computes mean decision latency; extend it per-guard.

**Determinism tip (methodological strength):** Blue and Red both ship a `replay` LLM provider.
Running harness scenarios with *replayed* (pre-authored) malicious outputs removes model
stochasticity entirely — every run is reproducible and the ASR measures the *controls*, not the
model's mood. Run a second, smaller live-Ollama campaign to show realism. State this choice in the
presentation; it is exactly the kind of rigor professors reward.

**Wiring the results:** the audit store already has a `lab_observations` table (scenario, variant,
control_type, succeeded, input_sha256, latency_ms, decision_id, provenance, evidence_ref) and the
dashboard already renders it — but **nothing writes it** (dead code today). Add an authenticated
`POST /api/v1/observations` (audit token) and make `runner.py` emit observations; the dashboard's
"Red / Blue observations" section then becomes the live ASR display. This closes R8/R9 with
minimal new code and reuses the designed-but-unwired feature.

### 6.4 Missing: presentation slides (outline provided)

1. Title & problem: LLM outputs are untrusted input (LLM05) — the three concrete injection paths.
2. Threat model: table from §6.1, plus one slide per attack chain (Red screenshots).
3. Architecture: your own diagram — user → Blue → Ollama → output archive → guards (Shield) →
   storage; sidecars; audit; dashboard. *Draw it yourselves (R3 requires team-drawn diagrams).*
4. Attack/defense sequence diagrams (3): sequence per chain, Red branch vs Blue branch, with the
   guard call as the divergence point (R3).
5. Guard internals: nh3 policy, sqlglot allowlist decision tree, fetch guard's resolve-pin-
   revalidate loop.
6. Zero-trust principles: fail-closed, default-deny, kernel-under-app, evidence links (§2.2).
7. Installation & configuration (condensed from READMEs; R4).
8. Comparison matrix (§6.2) with citations.
9. Results: ASR table per scenario × side; latency charts; screenshots of dashboard + decisions.
10. Limitations & future work (RLS, per-consumer credentials, RAG extension — see below).

### 6.5 Missing (lower priority, but mention)

- **No automated tests / CI** — the guards have zero tests; the legacy Blue suite is broken
  (`test_link_preview.py` targets a route attribute that no longer exists). At minimum add guard
  unit tests; they double as harness building blocks. (Detailed in `LLMSHIELD_PROJECT_REVIEW.md`.)
- **Ollama shared between Red and Blue** — for clean experiments, isolate (separate model port or
  container), or rely on the replay-provider determinism from §6.3.
- **RAG angle** — the pillar is named "LLM Guardrails & RAG Security"; Project 14's text does not
  mandate a RAG component, but add one slide mapping how the same guard architecture applies to
  retrieved-document content (indirect prompt injection via retrieved text → same LLM05 output
  validation), so the pillar is covered.
- **Agentic Top 10 citations** — finish the OWASP Agentic mapping in the threat model.

---

## 7. Suggested order of attack (2-week plan)

1. **Days 1–3 — Harness:** implement §6.3 (S2 first: it has the cheapest oracle — a canary
   container; then S1, S3, S4). Wire `lab_observations` + the observations endpoint.
2. **Days 4–5 — Evidence:** run the campaign on Red and Blue; capture screenshots, ASR tables,
   latency stats; save the report in `lab/results/`.
3. **Days 6–8 — Slides:** build the deck from §6.4; draw the diagrams by hand (R3).
4. **Days 9–10 — Hardening proof-points:** guard unit tests for the three headline blocks
   (optional but cheap), comparison matrix citations.
5. **Buffer:** rehearse the live demo: Red attack → Blue block, using replay mode for determinism.

The prototype is ahead of its evidence: everything the professor demands exists *in code* on both
sides — what remains is to **measure it (ASR/latency), demonstrate it (harness), and present it
(slides)**.
