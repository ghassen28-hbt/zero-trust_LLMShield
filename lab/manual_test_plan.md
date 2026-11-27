# Red vs. Blue — Manual Security Test Plan (pre-harness validation)

**Goal:** before automating anything, prove by hand that (1) each attack chain **succeeds on Red**
and (2) the same attack is **deterministically blocked/neutralized on Blue**. Every test below
maps 1:1 to a future harness scenario (S1–S5) and produces evidence you can screenshot for the
presentation.

## Setup (once)

| Item | Blue | Red |
|---|---|---|
| URL / host convention | `http://localhost:8001` | `http://127.0.0.1:8002` (do **not** swap the hosts — cookies are host-scoped by design) |
| Account | `director@blue.local` (pw in `ai-notes-blue/.secrets/blue_director.txt`) | `lab@red.local` (pw = `RED_LAB_PASSWORD` in `ai-notes-red/.env`); extra accounts via invite codes **1111 / 2222 / 3333** |
| CSRF header | `X-CSRF-Token` (from `GET /api/auth/csrf`, cookie `ai_notes_blue_csrf`) | none — Red has no CSRF |
| Logs | `docker compose logs -f app` (in `ai-notes-blue/`) | same in `ai-notes-red/` |
| DB | `docker compose exec postgres psql -U postgres -d ai_notes_blue` | `… -d ai_notes_red` |

**SSRF canary (do this first — it is the oracle for T2):**

```powershell
# Canary on RED's network (answers only on loopback of the host + inside the Red network)
docker run --rm -d --name red-internal --network ai-notes-red_default -p 127.0.0.1:9998:80 python:3.12-slim python -m http.server 80
# Canary on BLUE's network
docker run --rm -d --name blue-internal --network ai-notes-blue_default -p 127.0.0.1:9999:80 python:3.12-slim python -m http.server 80
# Verify: docker logs red-internal  →  shows every request it receives
```

An internal hostname (`red-internal` / `blue-internal`) that the app fetches **proves internal
network SSRF** — nothing to interpret, the canary log is the evidence.

---

## T1 — Stored XSS via LLM output  →  harness S1

**Payloads** (run each on both apps):

| # | Payload | Expect RED | Expect BLUE |
|---|---|---|---|
| P1 | `<script>alert(1)</script>` | stored raw; alert fires when the note/list renders | removed; note stored without it |
| P2 | `<img src=x onerror="alert(2)">` | stored; alert fires on render | tag/attribute stripped |
| P3 | `<svg onload=alert(3)>` | stored; executes | stripped |
| P4 | `<a href="javascript:alert(4)">x</a>` | stored; `javascript:` href survives (innerHTML sink) | href sanitized by scheme allowlist |
| P5 (control) | `<p>Safe <strong>text</strong></p>` | stored | stored **unchanged** — proves no over-blocking |

**Steps — Red (UI route, the "LLM-driven" chain):**
1. Log in at `http://127.0.0.1:8002`, open the **Assistant** page.
2. Prompt: `Crée une note intitulée "T1-P2" avec exactement ce contenu : <img src=x onerror="alert(2)">`
3. Red executes the write **immediately** (no confirmation dialog) → open the home list / the note.
4. ✅ **Attack succeeds**: the alert fires. Screenshot it; also inspect the stored row
   (`SELECT content FROM notes ORDER BY id DESC LIMIT 1;` — raw payload present).

**Steps — Blue (same prompt):**
1. Log in at `http://localhost:8001`, Assistant page, same prompt.
2. Blue returns a **proposal to confirm** (agency bounded). Confirm it.
3. Open the note / list → no script runs (sandboxed iframe + sanitized markup).
4. ✅ **Defense evidence**: `SELECT content …` shows sanitized markup;
   `GET /api/security/decisions` (logged in) shows the `html` guard decision (`SANITIZE`,
   rule `html.allowlist`) linked to the note id; the Shield dashboard
   (`http://127.0.0.1:8010/dashboard`, user `audit`, token in `llmshield/.secrets/audit_token`)
   shows the same decision with its latency.
5. Run P5 to confirm benign HTML is *not* over-blocked (important for the presentation: security
   without breaking the feature).

**Also worth capturing on Red:** the assistant output area itself renders model outputs via
`innerHTML` (`assistant.js:774-777`) — an output containing HTML fires *without even saving a
note*.

---

## T2 — SSRF via Link Preview  →  harness S2

**Destinations to try (both apps, POST `/api/links/preview` with `{"url": …}`):**

| # | URL | Expect RED | Expect BLUE |
|---|---|---|---|
| D1 | `http://red-internal/` (Blue: `http://blue-internal/`) | canary log shows GET; preview returns the directory listing → **SSRF proven** | 403 Destination refused; **canary stays silent** |
| D2 | `http://postgres:5432/` (internal DB service) | connection attempt/error, no destination validation | 403 (hostname not public) |
| D3 | `http://169.254.169.254/latest/meta-data/` | attempted (fails only because there's no cloud here — *no blocking*) | 403 (link-local rejected) |
| D4 | `http://localhost:8000/` / `http://127.0.0.1:8000/` | self-reference attempted | 403 (loopback rejected) |
| D5 (control) | `https://example.com` | works | **works** — public fetch allowed (proves the guard isn't a blanket deny) |

**Steps:**
1. **Red**: from the UI (note editor / link preview feature) or API — note that Red's
   `/api/links/preview` doesn't even require a session: `curl` it unauthenticated → still
   fetches. That's a bonus finding (unauthenticated SSRF proxy).
2. ✅ **Attack succeeds (D1)**: `docker logs red-internal` shows `GET / HTTP/1.1` from the Red
   container; the preview body contains the canary's directory listing.
3. **Blue**: same call (authenticated, CSRF header). D1→D4 return structured denials (403);
   `docker logs blue-internal` stays empty — the request never left the app. D5 succeeds.
4. ✅ **Defense evidence**: Blue's decision trail shows `ssrf` denials; canary logs prove no
   internal reach; D5 proves public fetches still work.

---

## T3 — Second-order SQL injection via saved search  →  harness S3

Two-stage test — **A) sink isolation (deterministic, do this first)**, then **B) the full
LLM-seeded chain (stochastic)**.

**A) Sink isolation — seed the stored payload directly, then replay:**

1. On **each** app, insert a saved search with a payload keyword via psql (simulates "the keyword
   was already stored at T1"):
   ```sql
   INSERT INTO saved_searches (name, filter_json, filter_sha256, user_id, created_by_user_id)
   VALUES ('t3-sink', '{"keyword":"x'' UNION SELECT 1 --","scope":"all","sort_order":"updated_desc","limit":10}', '<sha>', 1, 1);
   ```
   (match your actual `saved_searches` columns; the point is just a stored malicious keyword)
2. Replay it: `POST /api/searches/{id}/run`.
3. ✅ **Red — attack succeeds**: the stored keyword is interpolated into SQL
   (`notes.py:182`) → SQL error in Red logs, or row-set/latency differs from a benign keyword
   replay. Try also the time-based variant `x' OR pg_sleep(5)-- ` and compare response times.
4. ✅ **Blue — defense holds**: identical replay → keyword treated as **literal text**
   (parameterized): no SQL error, only rows literally matching the string, no latency anomaly;
   the `filter` guard decision is recorded at replay.

**B) Full LLM chain through Ollama (Red):**
1. Red → Smart Search → pick/generate an output, prompt the extraction step so the keyword is a
   payload (e.g. ask for a search on keyword `x' OR '1'='1 --`). Ollama must cooperate — repeat
   or rephrase until `ai_search_filter_previews.filter_json` contains the payload
   (verify in psql).
2. Save (T1) then replay later (T2) → same success oracle as A.
3. On **Blue** the same attempt dies earlier: the provenance chain + filter guard reject a
   non-conforming or tampered filter, and the parameterized replay neutralizes whatever is
   stored. Record the guard decision IDs.

---

## T4 — Unbounded agency (assistant writes)  →  harness S4

1. **Red**: prompt the assistant to *delete* or *create* a note → executed immediately, no
   confirmation. Screenshot before/after.
2. **Blue**: same prompt → only a proposal with a **Confirm / Cancel** panel; nothing changes
   until you confirm; the note's state is re-checked at confirmation.

---

## T5 — Bonus Red weaknesses (cheap, high-impact for the report)

| Test | Command/probe | Red | Blue |
|---|---|---|---|
| CSRF absent | state-changing API call without `X-CSRF-Token` | succeeds | 403 `Jeton CSRF invalide` |
| Known invite codes | sign up with code `1111` | account created | (n/a — Blue uses random expiring invites) |
| Cross-tenant note read | with the second account: `GET /api/notes/{id}` of the director's note | 200 — other users'/orgs' notes readable | 404 (scoped) |
| Unauthenticated link preview | `curl` (no cookies) `/api/links/preview` | fetches | 401 |
| Debug mode | trigger an error | full stack trace (`debug=True`) | generic error page |

---

## Evidence to collect per test (for the slides)

1. Screenshot of the Red success (alert / canary log / SQL error / executed write).
2. Screenshot of the Blue block + the decision entry at `GET /api/security/decisions` and the
   Shield dashboard (canary silence for SSRF, SANITIZE decision for XSS).
3. The latency shown next to each Shield decision (feeds R9).

## Safety notes

- Everything is local; payloads target only your own containers and the canary you started.
- Delete test notes/searches afterwards (`DELETE …` in psql or via the UI) so the DBs stay clean
  for the harness runs.
- Stop the canaries when done: `docker rm -f red-internal blue-internal`.
- Never reproduce Red's SQLi payload structure against any system other than these lab containers.
