# Agentic Threat Model — ASI02 (Tool Misuse) & ASI03 (Privilege Abuse)

## Scope confirmed

This project is a **fixed-workflow agent harness**, not an autonomous multi-step planner:

```
User prompt → App selects downstream sink → LLM supplies untrusted args → guards enforce → sink executes
```

The four sinks are:
| Sink | Untrusted LLM argument | Guard at the boundary |
|------|------------------------|-----------------------|
| HTML rendering | note title/content | nh3 allowlist pre-storage + sandboxed iframe + `textContent` |
| SQL execution (replay) | saved-search keyword | psycopg parameters + provenance chain + filter schema + sqlglot AST guard |
| URL fetching | link-preview URL | resolve→validate→pin→re-validate + kernel egress |
| Tool execution (writes) | create/update/delete proposals | proposal persistence + human confirmation + ownership re-check |

No autonomous planning loop exists. This is intentional and sufficient for the brief.

## The explicit policy boundary before every sink

For each sink, the harness enforces three things before the untrusted value reaches execution:

1. **Typed schema validation** — `SearchFilter`, `NoteCreate`, `NoteUpdate`, `IdArgs` (Pydantic, `extra="forbid"`, enumerated fields, length/number bounds).
2. **Context-aware sanitization** — nh3 with link_rel and comment stripping for HTML; keyword normalized to the chosen scope for SQL; URL normalized + IDNA for fetch.
3. **Least-privilege execution** — scoped DB role, role-based read/write permissions, human confirmation for writes, kernel egress allowlist.

## How sink-level guards contain ASI02 (Tool Misuse)

**ASI02 — Tool Misuse:** an agent calls a legitimate tool with malicious arguments, or calls a tool for an unintended purpose.

Concrete cases in this project:
- A prompt-injected note causes the LLM to propose `create_note` with hostile HTML in `content`. → **nh3 sanitizes before storage**; the tool's *argument* is disarmed even though the tool call is genuine.
- The LLM proposes `get_note(note_id=<another user's id>)`. → **ownership check at execution** returns 404/403; the tool cannot be misused to cross tenant boundaries.
- The LLM proposes `list_notes(query=<SQL payload>)`. → the tool is *parameterized*, so the argument is inert data, not SQL.
- The LLM proposes a link-preview URL pointing at `169.254.169.254`. → the **SSRF guard** denies before any connection.

**Key point:** the guards sit *between* the model's proposal and the tool's effect. Even if the model is fully manipulated into misusing a tool, the sink-level policy rejects or neutralizes the argument. The tool definition itself never grants raw capability (no SQL tool, no arbitrary HTTP tool, no file tool is exposed to the LLM).

## How sink-level guards contain ASI03 (Privilege Abuse)

**ASI03 — Privilege Abuse:** an agent uses legitimate credentials/permissions beyond the user's intent or authorization.

Concrete cases:
- The model proposes `delete_note(id=128)` where 128 belongs to another user. → **backend ownership check** fires at execution (403 on Blue), regardless of the model's proposal. Red lacks this check — that is the demonstrated vulnerability.
- The model proposes a write based on content it read (indirect injection). → **proposal + human confirmation** means no state change without explicit user approval; the confirm endpoint re-checks note state (`FOR UPDATE`) and ownership.
- Writing via the assistant uses the **session's identity**, not a model-supplied identity. The source application identity is operator configuration; no request header can elevate it.
- At the transport layer, the **kernel egress allowlist** limits what even a fully compromised process can reach (PostgreSQL, Shield, Ollama only; public 80/443 for Shield). This contains privilege abuse after a hypothetical guard bypass.

**Key point:** the agent never holds privileged credentials of its own. It inherits the user's session, and every state-changing sink re-validates authorization at execution time. Least privilege is therefore enforced *at the sink*, not trusted from the model's intent.

## If the LLM were granted autonomous tool selection

The harness already proves the containment property: Red (no sink guards, immediate execution) is the counterfactual — every manipulated proposal becomes a real effect. Blue (sink guards) blocks the same proposals. The delta between Red ASR 1.00 and Blue ASR 0.00 **is** the measured containment of ASI02/ASI03 at the sink level, even without an autonomous planning loop. Extending to a planner would require adding per-step authorization to the loop, but the sink-level controls demonstrated here would remain the last line of defense.

## Mapping summary

| Sink | ASI02 containment | ASI03 containment |
|------|-------------------|-------------------|
| HTML render | nh3 disarms hostile `content` argument | sandboxed preview + textContent |
| SQL replay | parameterization + schema + AST guard disarms hostile keyword | provenance ownership + scoped role + read-only execution role |
| URL fetch | SSRF guard rejects internal targets | kernel egress allowlist limits reach after compromise |
| Tool writes | typed args + confirmation disarms unintended calls | ownership check + confirmation re-validation + session identity |
