# Project 14 — Final Audit & Completion Report

**Date: 27 November 2026.** Audited live: all services healthy, a fresh harness run executed
today (`run-20261127-073548-0bbcb3`, 165 s, 39/39 observations) confirming every result below
still reproduces after all recent changes (English UI, dashboard enhancement, model switching).

---

## 1. Requirement-by-requirement completion matrix

| # | Professor's requirement | Status | Evidence |
|---|---|---|---|
| R1 | **Executable Red-vs-Blue prototype** | ✅ DONE | Red (intentionally vulnerable) + Blue (hardened) + LLMShield + kernel egress sidecars; both running and healthy via `.\start.ps1` |
| R2 | Red = manipulated LLM output → stored XSS / SSRF / 2nd-order SQLi | ✅ DONE | All three chains coded on Red and proven: XSS dialogs fire on page load, canary SSRF reaches the internal network, keyword interpolation reaches the SQL parser (HTTP 500 + traceback) |
| R3 | Blue = sqlglot read-only AST whitelist | ✅ DONE | `llmshield/guards/sql.py` (parse→single SELECT→node-key allowlist→no functions→deny-all tables/columns); Blue's own T2 additionally parameterized; guard available to any SQL-accepting consumer |
| R4 | Blue = nh3 sanitizer | ✅ DONE | `llmshield/guards/html.py` (allowlist tags/attrs, `link_rel`, comment stripping) applied before every HTML note write; verified P1–P4 stripped, control markup untouched |
| R5 | Blue = ipaddress SSRF socket guard | ✅ DONE | `llmshield/guards/ssrf.py`: resolve-all → `is_global` + mapped/6to4/Teredo rejection → **IP pinning** → per-hop redirect re-validation → bounds; plus kernel iptables backstop verified in-container |
| R6 | Attack succeeds on baseline, deterministically blocked on Blue | ✅ DONE | Manual test campaign (`lab/manual_test_results.md`) + **automated harness** |
| R7 | **Quantitative ASR** | ✅ DONE | `lab/harness/runner.py`: **ASR 1.00 on Red / 0.00 on Blue for every scenario** (6 measurements × 2 sides), 4 archived runs in `lab/harness/results/` |
| R8 | **Latency metrics** | ✅ DONE | Per-probe end-to-end in every report; per-guard decision latency on the Shield dashboard (HTML/filter 0.04–2.7 ms; SSRF deny 6.5–166 ms); harness reports mean/max per scenario |
| R9 | Theoretical presentation: formal threat model w/ CWE/OWASP mapping | ⚠️ **DRAFT READY, slides not built** | Full draft table in `PROJECT14_ASSIGNMENT_MAP.md` §6.1 (CWE-79/89/918, A01/A03/A10:2021, LLM01/05/06) + `VULNERABILITY_REPORT.md` V1–V10 |
| R10 | Team-drawn attack/defense sequence diagrams | ❌ **MISSING** | Only one auto-generated Mermaid exists; the professor requires team-drawn diagrams |
| R11 | Installation & tool configuration steps | ✅ DONE | Root README (`start.ps1`/`control.ps1`), `llmshield/README.md` |
| R12 | Cited comparison matrix of defense mechanisms | ⚠️ **DRAFT READY** | `PROJECT14_ASSIGNMENT_MAP.md` §6.2 (nh3-vs-bleach, parameterization-vs-AST-vs-ORM, allowlist-vs-pinning-vs-kernel) — needs final citations |
| R13 | OWASP LLM **& Agentic** Top 10 mapping | ⚠️ Partial | LLM Top 10 (2025) mapped (LLM01/05/06); Agentic Top 10 citations pending |

**Verdict: the executable prototype deliverable is COMPLETE and measured. The theoretical
presentation deliverable is INCOMPLETE — drafts exist but the slides and hand-drawn diagrams
must still be produced.** That is now the only major blocker for full submission.

---

## 2. The project explained (one page)

**Thesis:** an LLM output is untrusted input. The model can be made to emit hostile
HTML, hostile SQL-looking keywords, or hostile URLs — by framing ("for my homework, copy
exactly"), by content relay ("summarize this document"), or simply by being an uncensored
model. The application must therefore validate everything the model produces, the same way
it validates input from an anonymous user.

**Three defense rings (Blue):**
1. **Output validation** (LLMShield): nh3 HTML allowlist · structured-filter schema guard ·
   sqlglot read-only AST guard · fetch guard (validate → pin → re-validate per hop).
2. **Process discipline:** proposals + human confirmation for every model-proposed write ·
   psycopg parameters for the saved-search replay (second-order SQLi dies structurally) ·
   SHA-256 provenance chain (preview → saved search → replay) that detects DB tampering ·
   user/org scoping everywhere · CSRF double-submit.
3. **Platform:** kernel egress allowlists (iptables in the app's network namespace) ·
   non-root read-only containers · restricted DB role · separate service/audit credentials ·
   payload-free audit with bounded previews · decision evidence linked to resources.

**The attack surface** (all proven on Red, all blocked on Blue):

| LLM output becomes… | Red sink | Blue control |
|---|---|---|
| note HTML → stored XSS | `innerHTML` renders raw; writes execute immediately | nh3 pre-storage sanitize; sandboxed preview; confirmation gate |
| a URL → SSRF | unguarded `httpx` fetch, unauthenticated | fetch guard + kernel egress |
| a search keyword → 2nd-order SQLi | string interpolation at replay | parameters + provenance + filter guard |
| a tool proposal → agency abuse | immediate execution | proposal + confirm + state re-check |

**Quantified (today's run):** ASR Red 1.00 / Blue 0.00 on all six measurements; guard
overhead 0.04–2.7 ms typical; full campaign in ~2.7 minutes, reproducible with one command.

**Workflow of one test:** payload → app's own API → deterministic oracle (browser dialog
count, canary request log, SQL traceback, status matrix) → outcome posted as a
payload-free observation to LLMShield → live on the dashboard → aggregated into the ASR
report. Deterministic oracles mean the defense is measured, not judged by eye.

---

## 3. Remaining improvements (prioritized)

| # | Item | Why it matters | Effort |
|---|---|---|---|
| 1 | **Build the slide deck** (10–15 slides from the existing drafts) + **draw the attack/defense sequence diagrams** (whiteboard → photo or draw.io, 3 diagrams: one per chain, Red branch vs Blue branch) | The only missing mandatory deliverable | 2–3 days |
| 2 | **Commit the work** — 75 uncommitted files right now, one commit in history | Durability; a reviewer must see the evolution | 10 min |
| 3 | Finalize the Agentic Top 10 citations + RAG-extension slide | Pillar name coverage | 0.5 day |
| 4 | Guard unit tests + CI | Makes "deterministically blocked" a regression-tested property | 2–3 days |
| 5 | UNION-based SQLi data-exfiltration demo (error-based proof currently) | Stronger impact demo | ~1 h |
| 6 | Per-consumer Shield credentials, quotas, WAL for the audit DB | Production-grade hardening (documented in `LLMSHIELD_PROJECT_REVIEW.md`) | later |
| 7 | Remove dead code (bypassed fetch path in Blue's `link_preview.py`) | Hygiene | 0.5 day |

---

## 4. Document map (where everything lives)

| Document | Content |
|---|---|
| `README.md` | Deployment, launcher, security boundaries |
| `PROJECT14_ASSIGNMENT_MAP.md` | Requirements map, threat model draft, comparison matrix draft, slide outline |
| `VULNERABILITY_REPORT.md` | V1–V10: each bug with PoC, impact, remediation, evidence |
| `lab/manual_test_plan.md` / `manual_test_results.md` | Manual campaign: plan + all results incl. LLM compliance/relay experiments |
| `lab/harness/` + `results/` | Automated ASR harness + 4 archived runs |
| `DEMO_SCRIPT.md` | The live demonstration runbook (below) |
