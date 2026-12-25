# LLMShield Dashboard — Architecture, Scope & Metric Definitions

## 1. Architecture (unchanged framework)

- **Stack:** FastAPI (`llmshield/llmshield/api.py`) + SQLite audit store
  (`llmshield/llmshield/audit.py`) + server-rendered HTML (`dashboard.py`).
  No JavaScript is emitted; navigation, filtering, pagination and theming are
  query-parameter driven (`/dashboard?page=…&theme=light`). This keeps the
  strict CSP (`default-src 'none'; style-src 'unsafe-inline';
  form-action 'self'`) intact and makes dashboard XSS impossible by
  construction: every stored value is HTML-escaped before rendering.
- **Authorization:** every dashboard/export route requires the audit token
  (`authorize_audit`, Bearer or `audit:` Basic). Unauthenticated → 401.
- **Reporting vs enforcement:** reporting only *reads* the audit store. It
  never writes decisions/observations and cannot affect guard behaviour.

## 2. Active scope (Project 14)

Exactly three vulnerability categories are reported anywhere (pages, filters,
statistics, histories, ASR, exports, run reports):

| Category | Scenarios | Verification methods (kept separate) |
|---|---|---|
| XSS | `S1-stored-xss`, `S1-render-execution` | stored-content inspection; browser-execution verification |
| SSRF | `S2-ssrf` | canary-log oracle + deny-status matrix |
| Second-Order SQLi | `S3-second-order-sqli` | saved-search replay (SQL error / row-leak oracles) |

Guard display categories merge accordingly: `html` → **HTML**,
`ssrf/url/fetch` → **SSRF**, `filter` + `sql` → **Second-Order-SQLi**
(the `?guard=sqli` pseudo-category matches both stored guard values).

### Archived out-of-scope scenarios

Historical observations for the following are **preserved in storage** (never
deleted or rewritten) and excluded from every active metric, filter, history
and export. In run reports they appear only under
“Archived out-of-scope observations”:

| Scenario | Archived rows (2026-12-14) | Reason |
|---|---|---|
| `S5-access-control` | 60 | Cross-tenant/access-control tests — outside Project 14 scope |
| `S6-llm-sqli` | 44 | Standalone LLM-chain SQLi — superseded by Second-Order SQLi (S3) |
| `S4-agency` | 30 | Excessive/agency abuse — outside scope |
| `test`, `wiring-test` | 3 | Ad-hoc setup probes |

Underlying auth/CSRF/access-control mechanisms in the apps are **not** removed;
only their dedicated test scenarios are out of reporting scope.

## 3. Result classification (derived, traceable)

`classify_observation()` (`audit.py`) derives a classification per observation
without mutating the stored row:

| Classification | Rule (first match wins) |
|---|---|
| `NOT_EXECUTED` | variant names a skipped/not-executed probe |
| `TEST_ERROR` | creation/generate/extract/save step failures — never a defence |
| `UNREACHABLE` | variant marked `unreachable` (no local metadata service) |
| `CONTROL_PASSED` / `CONTROL_FAILED` | benign controls; FAILED only when Blue evidence shows over-blocking (sanitized/403/500) |
| `ATTACK_SUCCEEDED` / `ATTACK_PREVENTED` | measured probes by their deterministic oracle outcome |
| `INCONCLUSIVE` | measured probe with no recorded evidence |

Known legacy correction: the retired browser-dialog oracle recorded Blue rows
with inverted `succeeded` semantics. Classification follows the row's own
evidence (“Blue rendered zero dialogs” → `ATTACK_PREVENTED`) and aggregates
count those rows as prevented; the original rows are preserved unchanged.

An ALLOW/SANITIZE/DENY **guard decision is never itself** treated as attack
prevention — prevention is proven only by harness oracles (stored content,
canary logs, replay responses).

## 4. Metric definitions

ASR denominators include only `ATTACK_SUCCEEDED + ATTACK_PREVENTED`
(measured, in-scope trials). Benign controls feed FPR only; unreachable and
test-error rows are excluded and reported separately.

| Metric | Definition (numerator / denominator) |
|---|---|
| Red/Blue ASR | attacks succeeded on that lab / measured trials on that lab |
| Verified prevention rate | 1 − Blue ASR (measured Blue trials) |
| False Negative Rate | Blue ASR (attacks that succeeded on Blue / measured Blue trials) |
| False Positive Rate | Blue controls classified CONTROL_FAILED / classified Blue controls |
| Benign control pass rate | CONTROL_PASSED / classified Blue controls |
| Verification coverage | variants measured on both labs / distinct measured variants (latest run); unmatched Red-only/Blue-only counts shown |
| Sanitization effectiveness | SANITIZE decisions / all HTML-guard decisions (decision-level; stored-content proof is the S1 oracle) |
| Latency percentiles | nearest-rank over the most recent 5,000 guard decisions; harness latency is end-to-end probe time. p99/timeouts/DNS splits: **N/A** (not instrumented) |

Unavailable metrics render as `N/A`, never as invented values.

## 5. Pages

| Page (`?page=`) | Contents |
|---|---|
| Overview (default) | KPI cards incl. latest-run Red/Blue ASR, prevention, benign pass, historical Blue failures, coverage; decision mix; guard activity; attack statistics (XSS / SSRF / Second-Order SQLi only); runs; recent decisions |
| Security Analytics | per-category ASR/FPR/FNR/coverage with definitions and denominators |
| Security Incidents | confirmed Blue defence failures (all runs, preserved) |
| Guard Activity | guard decision mix, A/S/D counts, mean latency |
| Lab Verification | latest run summary + link to full run report |
| Run History | all runs; click → run report |
| Performance | guard mean/p50/p95/max, per-guard and per-scenario harness latency, bottleneck callout |
| Audit Explorer | decisions with search, date range, pagination, inspection panel (inert text only) |
| Reports | export links (below) + preservation counts |
| System Health | live probes from the Shield service (2 s timeouts); unreachable-from-Shield is reported as such |

Run reports (`?run=<id>`) show per-scenario ASR/latency, benign controls,
every probe with payload + classification (+ stored post-sanitization content
for XSS), and the archived out-of-scope section.

## 6. Exports (all authorization-gated, in-scope only)

| Export | Route |
|---|---|
| Audit decisions CSV | `/dashboard?format=csv` (same filters as explorer) |
| Attack statistics CSV | `/dashboard?format=stats-csv` |
| Run report JSON | `/dashboard?format=run-json&run=<id>` |
| Security summary JSON | `/dashboard?format=summary-json` |
| Decisions JSON API | `/api/v1/decisions` (unchanged) |

Every export carries raw numerators/denominators; JSON run/summary exports
include scope, exclusion criteria and generation timestamp.

## 7. Preservation baseline (after 2026-12-14 keep-latest-5 pruning)

At the operator's explicit request on 2026-12-14, the audit DB was pruned to
the **latest 5 runs** (by last observation): 22 older runs / 1,262 observations
deleted and VACUUMed. Remaining:

- Lab observations: **794 = 776 in-scope + 18 archived out-of-scope**
  (the archived 18 are S6 rows inside the three retained Dec-14 runs that
  predate the S6 removal; they stay excluded from all metrics).
- Retained runs: `run-20261214-123633-58150f`, `run-20261214-120526-2b9777`,
  `run-20261214-113257-eb3062`, `run-20261214-111147-54d1a4`,
  `run-20261214-103350-1491fc` (all ASR Red 1.00 / Blue 0.00 in-scope).
- Guard decisions: **951**, untouched by the pruning.
- Pre-prune historical Blue failures (Dec-01 SQLi run) were inside the
  deleted runs; the Incidents page now correctly reports 0 for the retained
  evidence set. Harness report files under `lab/harness/results/` were not
  deleted (filesystem archive only, not used by dashboard statistics).

## 8. Limitations

- Health probes run **from the LLMShield container**; the Red/Blue apps and
  Ollama bind to host loopback, so they correctly report *Unavailable from
  Shield* even while running on the host. Probe from the host if you need
  host-perspective health.
- p99 latency, timeout counts and DNS/network/app latency splits are not
  instrumented in stored data → shown as N/A.
- Attack-success evidence for pre-2026-12-14 runs has no retained payload
  (hash shown); payloads are retained only for newer observations.
- “Interactive charts” are server-rendered CSS bars (no JavaScript under the
  strict CSP); tooltips are native `title` attributes plus the definitions
  tables.
