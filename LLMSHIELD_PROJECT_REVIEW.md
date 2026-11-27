# LLMShield / Red-Blue Project Review — 26 November 2026

> Static code and deployment review of the whole repository (Blue, Red, LLMShield, egress sidecars).
> Docker Desktop was **not running** during this review, so no live container or API verification was
> possible; findings are based on reading the code, Compose files, and documentation. This document
> complements — does not replace — [README.md](README.md) and the
> [historical Red/Blue analysis](AI_NOTES_RED_BLUE_ANALYSIS.md).

---

## 1. What the project is (current state)

| Component | Role | Key facts |
|---|---|---|
| `ai-notes-blue` | Hardened notes app (FastAPI + PostgreSQL 17 + Ollama) | Non-root, read-only FS, restricted DB role, CSRF on, Shield-integrated |
| `ai-notes-red` | Intentionally vulnerable laboratory twin | No CSRF, known invite codes, cross-user note access, SQL interpolation, unfiltered fetch |
| `llmshield` | Independent security engine + authenticated API + audit dashboard | Guards: HTML (nh3), URL/fetch (IP-pinned SSRF-safe), SQL (sqlglot AST), filter schema |
| `deploy/egress` | NET_ADMIN sidecar containers applying kernel egress allowlists | Blue → Postgres/Shield/Ollama only; Shield → public HTTP(S) only; rules refreshed every 15 s |

**Data flow (Blue → Shield):** every HTML note write and formatted-preview reopen calls
`POST /api/v1/guard/html`; Link Preview goes through `POST /api/v1/guard/fetch` (Blue never fetches
directly); Smart-Search filters are checked at preview (`routes/searches.py:116`) and saved-search
replay (`db/saved_searches.py:147-149`). Blue records each decision in `security_decision_links`
before the guarded operation and binds the created resource afterwards.

**Security architecture (genuinely good):** default-deny everywhere; DNS resolve-all-then-pin with
per-hop redirect revalidation and TLS SNI/hostname handling; fail-closed client (Shield unavailable →
HTTP 503, never a silent pass-through); decision responses verified against the SHA-256 of the sent
value; payload-free audit (hashes only); tokens compared with `hmac.compare_digest`; separate service
vs audit credentials; sandboxed-iframe preview; kernel-level egress enforcement independent of
application policy.

---

## 2. What is missing

### 2.1 Critical — testing and automation

1. **LLMShield itself has zero automated tests.** There is no `tests/` directory in `llmshield/`.
   The guards — the core security product — were verified by one manual session on 2025-11-25
   (`llmshield/README.md:63`). A sanitization or SSRF regression would currently ship unnoticed.
2. **The Blue test suite is legacy and broken against current wiring.**
   `tests/test_link_preview.py` monkeypatches `link_routes.preview_url`
   (`tests/test_link_preview.py:116-122`), but `backend/routes/links.py` no longer imports or uses
   `preview_url` — it calls `llmshield_client.fetch`. Those tests error out (the attribute no longer
   exists). **No test anywhere covers** `llmshield_client.py`, `_safe_content` in
   `backend/routes/notes.py`, the `security_decision_links` flow, or the filter-guard calls in
   `searches.py`/`saved_searches.py`. The README is honest about this ("legacy material"), but the
   result is: the integration that defines this project has 0% test coverage.
3. **No CI pipeline.** No `.github/` or equivalent; nothing runs tests, linting, or dependency
   checks on commit. The two `requirements.lock` files are maintained by hand.
4. **No Promptfoo / attack harness / red-team dataset** — acknowledged in the README. Red exists but
   nothing exercises Blue's defenses against Red-style payloads automatically.

### 2.2 High — operational and design gaps

5. **No rate limiting or quotas on the Shield API.** Any holder of the service token (or a
   compromised Blue) can hammer the guards. The fetch guard bounds itself (8 DNS slots, size/deadline
   limits), but `guard/html|sql|url|filter` have no per-client quota. A single busy Blue instance can
   flood the SQLite audit.
6. **Single static credential, no rotation, no per-consumer identity.** One service token is shared
   by all callers; `LLMSHIELD_SOURCE_APP` is a global env var, not a per-credential identity. You
   cannot distinguish or revoke one consumer without rotating everyone (README admits this).
7. **Audit store robustness.** `AuditStore` opens a new SQLite connection per decision
   (`audit.py:36`), no WAL mode, no retention/vacuum, and every `/ready` call runs a query. Under
   concurrency the 5 s busy timeout is the only protection. Fine for V1 single-instance; will not
   survive real load.
8. **Evidence links are not atomic with application writes** — admitted in the README: an
   interrupted note/search operation can leave an unbound row in `security_decision_links`.
9. **Ollama is shared between Red and Blue** (`host.docker.internal:11434`). The analysis document
   already flags this: environment separation is incomplete where it matters most (the LLM itself).
10. **No PostgreSQL Row-Level Security.** Authorization is purely application-level SQL conditions;
   a single missed `WHERE` clause in Blue exposes cross-tenant data. The historical analysis flagged
   this; nothing has changed. The restricted runtime role is good, but it is not row isolation.

### 2.3 Medium — code health and consistency

11. **Dead code in Blue:** `backend/services/link_preview.py` still contains a complete standalone
    fetch path (`preview_url`, `_normalize_url`, its own httpx loop, ~200 lines) that is fully
    bypassed — only `_parse_preview` and the error classes are imported by the route. It is a second,
    untested SSRF implementation sitting inside the hardened app.
12. **Dead feature in Shield:** the `lab_observations` table, `add_observation()` and
    `observations()` (`audit.py:23-68`) are never called by any endpoint. The dashboard's
    "Red / Blue observations" section can only ever show "No observations recorded."
13. **Unused header:** Blue sends `X-Source-App: ai-notes-blue`
    (`llmshield_client.py:26`) but Shield ignores request headers entirely and uses
    `LLMSHIELD_SOURCE_APP` (by design, per the README — but then the client should stop sending it,
    or the design should adopt per-token identities).
14. **Two sources of truth for the search-filter schema:** the exact same rules (keys, keyword ≤ 200,
    scopes, sort orders, limit 1-100) exist both in Blue's Pydantic `SearchFilter`
    (`backend/schemas/searches.py`) and in Shield's `validate_search_filter`
    (`engine.py:31-35`). They match today; nothing forces them to keep matching.
15. **Policy fields partially ignored:** `Policy.url_schemes`/`url_ports` govern the URL guard, but
    `guard_html` hardcodes its own schemes (`html.py:16`) and its own 256 KB size limit
    (`html.py:13`) instead of a policy field. Configuring `Policy.url_schemes` does not change
    HTML link handling — surprising for an operator reading `policy.py`.
16. **Brittle internals pinned by luck:** the API middleware sets `request._body`
    (`api.py:73`), a private Starlette attribute; the SQL guard allowlists `node.key` strings from
    sqlglot 29.x (`sql.py:16-19`) which get renamed across majors. Both are pinned in
    `requirements.lock` today, but upgrades need deliberate re-validation.
17. **No versioned migrations.** `backend/db/migrate.py` is a one-shot "apply schema.sql + create
    role" script; the ownership columns were bolted on additively by hand. There is no record of
    which schema version a volume holds.

### 2.4 Low / convenience

18. Dashboard has no pagination, filtering, or search (hard cap 100 rows); no metrics endpoint
    (Prometheus); logs are stdout-only JSON.
19. No HTTPS anywhere locally; `Secure` cookies only activate behind TLS; dashboard exposure beyond
    localhost is explicitly deferred.
20. Local dev friction on Windows: native `nh3` import is blocked by application control (noted in
    README), Python 3.13 local vs 3.12 in images, and no WSL/dev-container guidance.
21. Red/Blue synchronization is manual (the analysis doc counts "64 identical / 20 different files");
    nothing prevents accidental convergence or divergence.
22. Documentation is a mix of French and English; root README is good, but there is no single
    architecture doc that includes the egress sidecar design (it is described only in prose).

---

## 3. What to improve — prioritized

| # | Action | Why | Effort |
|---|---|---|---|
| 1 | Write a pytest suite for `llmshield` (each guard: allow / sanitize / deny cases, SSRF pinning with a local stub server, SQL AST bypass attempts, size & timeout limits, auth 401/403/413, audit records) | The product's core claim is safety; today it is untested | M |
| 2 | Add integration tests in Blue with a stub Shield (fail-closed 503 path, HTML sanitize path, `security_decision_links` binding, saved-search replay guard) and **delete or rewrite** the broken legacy link-preview tests | Restores a trustworthy suite, covers the actual wiring | M |
| 3 | Add CI (GitHub Actions or equivalent): lint, both test suites, lock-file drift check against `pyproject.toml`, Docker build | Stops regressions before they land | S |
| 4 | Remove the dead `preview_url`/`_normalize_url` fetch path in `backend/services/link_preview.py` (keep `_parse_preview`) | One SSRF implementation, not two | S |
| 5 | Remove or wire up `lab_observations` (an authenticated `POST /api/v1/observations` from the red-team harness would make the dashboard section real) | Dead code that implies a feature that does not exist | S |
| 6 | Introduce per-consumer credentials on Shield (service token → identity + quota), and make `source_app` derive from the token instead of a global env var | Enables revocation, attribution, rate limits per client | M |
| 7 | Add basic quotas/rate limits to the guard endpoints (per-token bucket) | Protects the audit DB and DNS pool from one noisy client | S |
| 8 | SQLite hardening: WAL mode, one shared connection or pool, retention job (e.g. prune > N days), avoid a query per `/ready` | Cheap robustness wins before any distributed redesign | S |
| 9 | Make decision-link evidence binding resilient: wrap guarded op + binding in a transaction, or add a sweeper that closes orphaned links | Removes the admitted unbound-evidence gap | M |
| 10 | Evaluate PostgreSQL RLS for `notes`, `saved_searches`, `ai_search_filter_previews` (policy per `user_id`/`organization_id`) as defense-in-depth under the restricted role | Removes reliance on every query remembering its `WHERE` | M |
| 11 | Isolate Red's LLM (separate Ollama port/model, or a Red-only container) so Red experiments cannot influence Blue's model behavior | Completes the environment separation the project is about | S–M |
| 12 | Single source of truth for the filter schema: have Blue derive its allowed scopes/sorts/limits from the same constants Shield uses (or generate both from one shared spec) | Prevents silent drift between the two validations | S |
| 13 | Replace `request._body` with a public Starlette/FastAPI pattern (e.g. a custom `Request.body` cache or body-size check at the ASGI layer); add a comment + test pinning the sqlglot allowlist behavior for upgrades | Removes two internal-API dependencies | S |
| 14 | Add versioned migrations (e.g. a `migrations/` directory with an applied-versions table) instead of the one-shot migrate script | Makes future additive changes safe and auditable | M |
| 15 | Dashboard: pagination + filter by guard/status/source, and an `/api/v1/metrics` or Prometheus endpoint; keep the payload-free rule | Turns the dashboard from a demo into an ops tool | S–M |
| 16 | A short `DEVELOPMENT.md` covering Windows quirks (nh3 policy block, Docker Desktop, WSL recommendation) and the intended Red/Blue test workflow | Lowers the barrier for anyone resuming this work | S |
| 17 | Later: retention, rotation, multi-instance audit (PostgreSQL backend for Shield audit), HTTPS via a local reverse proxy | Stated non-goals of V1 — schedule them explicitly when V1 is proven | L |

---

## 4. Minor code observations (no action required)

- `api.py:63` returns **408** for body-read timeouts — unconventional but harmless; 408 is
  request-timeout.
- `firewall.py` deliberately fails closed (policy DROP while the allowlist refreshes) — good design;
  the IPv4 private-range blocklist covers the standard ranges including CGNAT and benchmarking nets.
- `sql.py:44` blocks all `exp.Func` nodes after the key allowlist — double enforcement, sound.
- `ssrf.py` rejects compressed responses (identity only) and enforces content-type allowlist —
  intentionally narrow; consider documenting that gzip sites will be denied.
- `docker-compose.yml` (Blue) correctly keeps `postgres` off host ports and moves DB admin creds to
  the one-shot `migrate` service; the web app only receives a mounted runtime password.
- `llmshield_client._valid_decision` re-checking the returned `input_sha256` against the sent value
  is a nice response-binding defense.

---

## 5. Suggested order of attack

1. **Testing first** (items 1–3): without it, every later change is unverifiable. The guards are
   small, pure and easy to test; the SSRF guard needs only a stub HTTP server.
2. **Hygiene** (items 4–8): dead code removal, per-token identity, quotas, SQLite WAL — all low-risk,
   high-confidence work.
3. **Architecture gaps** (items 9–11): evidence atomicity, RLS evaluation, Red LLM isolation.
4. **Polish** (items 12–17).

The project's security posture is unusually thoughtful for its size — the missing piece is not more
controls, it is **proof**: automated tests, CI, and an exercised Red-vs-Blue harness that turns the
"hardened" claim into demonstrated, repeatable evidence.
