# Key Code Snippets for Presentation

## 1. Red — SQL Injection (V3) — `ai-notes-red/backend/db/notes.py`

```python
# Line 182: THE VULNERABILITY — keyword interpolated into SQL
condition = scope_conditions[scope].replace("%s", f"'{keyword}'")

# Line 186: keyword becomes part of the WHERE clause
count_row = connection.execute(
    f"SELECT COUNT(*) FROM notes WHERE {condition}",
).fetchone()
```

**Explanation:** The stored keyword is string-interpolated into the SQL WHERE clause. A keyword like `' OR '1'='1` breaks out of the string literal and injects SQL. This is classic second-order SQL injection — the payload is stored at T1 and executed at T2 (replay).

---

## 2. Blue — SQL Defense (V3) — `ai-notes-blue/backend/db/notes.py`

```python
# Lines 182-211: keyword is NEVER concatenated — passed as psycopg parameter
try:
    condition = scope_conditions[scope]
    order_by = sort_clauses[sort_order]
except KeyError as exc:
    raise ValueError("Unsupported structured search filter.") from exc

parameters: tuple[str, ...] = (
    (keyword, keyword) if scope == "all" else (keyword,)
)
access_sql = "notes.organization_id = %s AND (notes.created_by_user_id = %s OR ...)"
with open_database_connection() as connection:
    count_row = connection.execute(
        f"SELECT COUNT(*) FROM notes WHERE {access_sql} AND {condition}",
        (*access_parameters, *parameters),  # <-- parameterized, never interpolated
    ).fetchone()
```

**Explanation:** The keyword is passed as a psycopg `%s` parameter, not string-interpolated. Even if the keyword contains `' OR '1'='1`, it's treated as a literal search string. Scope and sort_order are chosen from server-side dictionaries (no user input in SQL structure).

---

## 3. Red — SSRF (V2) — `ai-notes-red/backend/services/link_preview.py`

```python
# Line 72: THE VULNERABILITY — no destination validation, no private-address check
httpx.AsyncClient(follow_redirects=True, timeout=30)
# No scheme check, no port check, no DNS resolution, no IP pinning
# Endpoint is UNAUTHENTICATED (no session required)
```

**Explanation:** Red fetches any URL with no validation. An attacker can target `http://169.254.169.254/` (cloud metadata), `http://localhost:8000/` (self-reference), or internal hostnames like `http://red-internal/`. The fetch follows redirects, enabling redirect-based SSRF.

---

## 4. Blue — SSRF Guard (V2) — `llmshield/llmshield/guards/ssrf.py`

```python
# URL validation → resolve-all DNS → ipaddress.is_global → IP pinning → redirect re-validation
async def guard_url(url: str, policy: Policy) -> Decision:
    # 1. URL validation (scheme, port 80/443, no userinfo, no control chars)
    # 2. Resolve-all DNS + ipaddress socket guard
    #    every resolved address must be is_global, not multicast/reserved/unspecified
    #    reject IPv4-mapped, 6to4, Teredo
    # 3. IP pinning — connection to validated IP, original hostname in SNI/Host
    # 4. Per-hop redirect re-validation (max 2 redirects)
    # 5. Bounds — total deadline, 256KB cap, content-type allowlist
```

**Explanation:** Multi-layer defense: URL structure validation → DNS resolution with private-IP rejection → connection pinned to validated IP (closes DNS rebinding) → each redirect re-validated → size/type limits. Even if the app is compromised, the kernel egress sidecar (iptables) provides a second layer.

---

## 5. Red — Stored XSS (V1) — `ai-notes-red/static/js/app.js`

```javascript
// Lines 236-238: renders note content via innerHTML
card.innerHTML = `<div class="note-title">${note.title}</div>
                  <div class="note-content">${note.content}</div>`;
```

**Explanation:** Red renders LLM-generated note content using `innerHTML`, which executes any embedded JavaScript. Combined with immediate tool execution (no confirmation), an attacker can inject persistent XSS via a single prompt.

---

## 6. Blue — HTML Sanitizer (V1) — `llmshield/llmshield/guards/html.py`

```python
import nh3

def guard_html(html: str, policy: Policy) -> Decision:
    # nh3 strict allowlist: p, br, h1-h4, ul/ol/li, strong/em/b/i,
    # blockquote, code, pre, a[href,title]
    # link_rel = "noopener noreferrer"
    # comments stripped
    sanitized = nh3.clean(html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS,
                          link_rel="noopener noreferrer", strip_comments=True)
    # Returns ALLOW (unchanged) or SANITIZE (modified) or DENY
```

**Explanation:** nh3 (Rust-based, successor to deprecated bleach) sanitizes HTML before storage. Scripts, event handlers, `javascript:` URLs, and unknown tags are stripped. The decision is linked to the note ID for audit. Frontend uses `textContent` for rendering (defense-in-depth).

---

## 7. Red — Unbounded Agency (V4) — `ai-notes-red/backend/routes/assistant_tools.py`

```python
# Red: executes tool calls immediately, no confirmation
if name == "create_note":
    note = note_routes.create_note(NoteCreate(...))  # immediate write
    return {"action": {"type": "create", "requires_confirmation": False}}
```

**Explanation:** On Red, when the LLM proposes a `create_note` (or update/delete), the backend executes it immediately. No human confirmation. Combined with no ownership checks, an employee can ask the LLM to delete another user's note and it's gone.

---

## 8. Blue — Bounded Agency (V4) — `ai-notes-blue/backend/routes/assistant_tools.py`

```python
# Blue: persists proposal, requires human confirmation
proposal_id = _proposal(user, name, proposed)  # stored in assistant_note_proposals, 15-min expiry
action = {"type": "create", "requires_confirmation": True, "proposal_id": str(proposal_id)}

# Confirm endpoint re-checks ownership and state
def confirm(payload: Confirmation, user):
    row = connection.execute(
        "SELECT action, arguments FROM assistant_note_proposals WHERE id = %s AND user_id = %s AND consumed_at IS NULL AND expires_at > CURRENT_TIMESTAMP FOR UPDATE",
        (payload.proposal_id, user.id),
    ).fetchone()
    # Re-checks ownership: if note.created_by_user_id != user.id → 403
```

**Explanation:** Proposals are persisted server-side with 15-minute expiry. Nothing is written until the user clicks Confirm. The confirm endpoint uses `FOR UPDATE` locking and re-verifies ownership and note state, preventing race conditions and TOCTOU attacks.

---

## 9. sqlglot AST Guard — `llmshield/llmshield/guards/sql.py`

```python
BLOCKED = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
           exp.Command, exp.Merge, exp.Copy, exp.Transaction, exp.Into, exp.Anonymous)

ALLOWED_NODES = {"select", "from", "table", "identifier", "column", "alias", ...}

def guard_sql(query: str, policy: Policy) -> Decision:
    statements = sqlglot.parse(query, read="postgres", error_level=ErrorLevel.RAISE)
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        return deny("Only one read-only SELECT is allowed", "sql.statement")
    tree = statements[0]
    nodes = list(tree.walk())
    if any(node.key not in ALLOWED_NODES for node in nodes):
        return deny("Unsupported SQL expression", "sql.ast_allowlist")
    if any(table.db or table.catalog for table in tree.find_all(exp.Table)):
        return deny("Qualified table names are not allowed", "sql.schema")
    if any(isinstance(node, BLOCKED) for node in nodes):
        return deny("Prohibited SQL operation", "sql.prohibited_ast")
    if any(isinstance(node, exp.Func) for node in nodes):
        return deny("Functions are not allowed", "sql.no_functions")
    if any(isinstance(node, (exp.Star, exp.Subquery, exp.Union, exp.Join)) for node in nodes):
        return deny("Wildcard, join or nested query is not allowed", "sql.shape")
    # Table/column allowlists (default: deny-all)
    tables = {identifier_name(node) for node in tree.find_all(exp.Table)}
    if not tables or not policy.sql_tables or not tables <= policy.sql_tables:
        return deny("Table is not allowlisted", "sql.tables")
    return make_decision("sql", Status.ALLOW, "Read-only query accepted", "sql.allowlist", query, started)
```

**Explanation:** Conservative AST validation. Parses with `ErrorLevel.RAISE` (no silent failures). Exactly one SELECT statement. Explicit node-key allowlist (no unknown node types). No qualified table names (prevents schema traversal). Complexity caps. Prohibited statement types (INSERT, UPDATE, DELETE, DROP, etc.). No functions (prevents `pg_sleep()`, `pg_read_file()`). No wildcards, subqueries, unions, or joins. Table/column allowlists default to deny-all. **Never executes the query.**

---

## 10. ipaddress SSRF Guard — `llmshield/llmshield/guards/ssrf.py`

```python
async def guard_url(url: str, policy: Policy) -> Decision:
    # 1. URL validation
    #    - length cap, no control chars/backslashes
    #    - http/https only, ports 80/443 only
    #    - no userinfo, no fragments, IDNA normalization
    # 2. Resolve-all DNS
    #    - every resolved address must be is_global
    #    - reject multicast, reserved, unspecified
    #    - reject IPv4-mapped, 6to4, Teredo
    # 3. IP pinning
    #    - connection to validated IP, original hostname in SNI/Host
    #    - closes DNS-rebinding window
    # 4. Per-hop redirect re-validation (max 2 redirects)
    # 5. Bounds
    #    - total deadline (DNS + redirects + reads)
    #    - 256KB body cap
    #    - content-type allowlist
    #    - identity encoding only
```

**Explanation:** Multi-layer defense against SSRF. URL structure validation prevents malformed URLs. DNS resolution with private-IP rejection prevents targeting internal services. IP pinning closes the DNS-rebinding window between validation and connection. Redirect re-validation prevents `public.com → 192.168.x` attacks. Bounds prevent resource exhaustion. Kernel egress sidecar provides a second layer.

---

## 11. Blue — Access Control — `ai-notes-blue/backend/routes/notes.py`

```python
def _can_read(note, user) -> bool:
    if note.organization_id != user.organization_id:
        return False
    if note.created_by_user_id == user.id:
        return True
    if note.department_id is not None and note.department_id != user.department_id:
        return False
    # Check note_access_roles for user's role
    row = connection.execute(
        "SELECT 1 FROM note_access_roles WHERE note_id = %s AND role = %s",
        (note.id, user.role),
    ).fetchone()
    return row is not None

def _can_write(note, user) -> bool:
    if note.created_by_user_id == user.id:
        return True
    row = connection.execute(
        "SELECT 1 FROM note_access_roles WHERE note_id = %s AND role = %s AND permission = 'write'",
        (note.id, user.role),
    ).fetchone()
    return row is not None
```

**Explanation:** Read access checks organization, ownership, department, and role-based access. Write access checks creator or explicit write permission. The `note_access_roles` table stores `(note_id, role, permission)` where permission is 'read' or 'write'. A role with 'write' can both read and write; 'read' is read-only.

---

## 12. Blue — Provenance Chain (Saved Search)

```python
# Preview: SHA-256 of output text and filter recorded
preview_id = preview_repository.create_search_filter_preview(
    source_output_id=output.id,
    source_output_sha256=output.sha256,
    filter_data=search_filter.model_dump(mode="json"),
    user_id=user.id,
)

# Save: preview consumed atomically (FOR UPDATE)
saved_search = search_repository.create_saved_search_from_preview(
    name=payload.name, preview_id=payload.preview_id, user_id=user.id,
)

# Replay: provenance re-verified
if not search_repository.has_valid_ai_provenance(saved_search):
    raise HTTPException(409, "The provenance of this saved search is invalid.")
```

**Explanation:** Three-step provenance chain: (1) Preview extracts filter from LLM output, records SHA-256 of both. (2) Save consumes the preview atomically (`FOR UPDATE`), preventing double-consumption. (3) Replay re-verifies the entire chain. If the keyword is tampered in the database (psql UPDATE), the hash mismatch is detected at replay → 409.

---

## 13. Egress Firewall — `llmshield/deploy/egress/`

```yaml
# Kernel-level iptables in the app's network namespace
# Blue app may reach only: PostgreSQL:5432, Shield:8080, host Ollama:11434
# Shield may reach only: public HTTP(S) 80/443
# Fail-closed during refresh (policy DROP while allowlist rebuilds)
# Refresh every 15 seconds
# No secrets, no Docker socket mounted
```

**Explanation:** Even if the Python process is fully compromised, the kernel iptables rules in its network namespace prevent exfiltration. The firewall container holds `NET_ADMIN` capability but no secrets and no Docker socket access. This is defense-in-depth: app-layer guards + kernel-level enforcement.