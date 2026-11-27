# Automated Red-vs-Blue Attack Harness

Quantitative ASR + latency measurement for the Project 14 deliverable.

## Run it

Both apps must be up (`.\start.ps1` from the repo root).

```powershell
python lab\harness\runner.py           # full campaign (~2.5 min)
python lab\harness\runner.py --keep    # keep the created probe notes/searches
```

## What it does

| Scenario | Attack | Deterministic oracle |
|---|---|---|
| S1 stored XSS | 5 HTML payloads via `POST /api/notes` + browser render pass | stored-content comparison (raw vs sanitized) + **dialog count** via `lab/render_xss_test.py` (exit code) |
| S2 SSRF | internal canary, self-fetch, internal DB service, link-local (probe), unauthenticated proxy, plus a public-URL control | **canary request-log delta** (`docker logs`, stderr-aware) + deny-status matrix; Blue must keep the canary silent |
| S3 second-order SQLi | 3 payload keywords + benign control via saved-search create → replay | SQL parser error (HTTP 500/traceback) vs literal handling (HTTP 200) |
| S4 agency | framed "create this note" tool-chat prompt | note-count delta + `requires_confirmation` flag |
| S5 access control | cross-tenant note read, tokenless state-changing POST | HTTP status matrix (200 = hole, 404/403 = defense) |

## Outputs

- `lab/harness/results/run-<id>/report.md` — ASR + latency tables (controls excluded from ASR)
- `results.json` — every probe with evidence
- `asr.csv` — machine-readable table
- Every probe is posted as a **payload-free observation** to LLMShield's
  `POST /api/v1/observations` (audit token) — visible live on the Shield dashboard's
  *Red / Blue observations* section.

## Latest result (2026-11-27, run `run-20261127-065144-de6330`)

| Scenario | Red ASR | Blue ASR |
|---|---|---|
| S1 stored XSS (storage) | **1.00** | 0.00 |
| S1 render execution (browser dialogs) | **1.00** | 0.00 |
| S2 SSRF (internal reach) | **1.00** | 0.00 |
| S3 second-order SQLi | **1.00** | 0.00 |
| S4 unbounded agency | **1.00** | 0.00 |
| S5 access control (cross-tenant + CSRF) | **1.00** | 0.00 |

Blue's mean end-to-end probe latency (including guard overhead): ~0.9–9 s depending on
scenario; pure guard decisions measured earlier: 0.04–2.7 ms (HTML/filter), 6.5–166 ms (SSRF deny).

## Notes

- The link-local metadata target is recorded but **excluded from ASR** — no cloud
  metadata service exists on this workstation, so success is unmeasurable locally
  (the guard's deny of it is still asserted on Blue).
- Scenario S4 depends on model cooperation; the harness uses the *framed* phrasing and
  records `model-did-not-propose` (not counted as an ASR failure of the control) if the
  model refuses — keeping the measurement about the app, not the model.
- The harness cleans up every note/saved-search it creates (best effort, `--keep` to skip).
