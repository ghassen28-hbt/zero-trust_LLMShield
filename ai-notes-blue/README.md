# AI Notes Blue

Blue integrates LLMShield for HTML and Link Preview, and validates AI-derived search filters while preserving psycopg parameters, RBAC and organization isolation. Replay is restricted to the archive owner. Blue never executes complete LLM-generated SQL.

Run `python scripts/init_secrets.py`, generate Shield credentials with `python ../llmshield/init_secrets.py`, then `docker compose up --build -d`. Open http://localhost:8001. Add `-f docker-compose.yml -f compose.dashboard.yml` before `up` to enable the local Shield dashboard.

Create the first director interactively with `docker compose exec app python -m backend.bootstrap_admin`. Choose the password locally. Existing unowned notes are assigned to this director. Existing users prevent bootstrap from running again.

The `migrate` service applies schema changes and provisions `ai_notes_runtime`. The web container has no administrator database credentials, runs as UID 10001 and has a read-only filesystem. Its network namespace permits only PostgreSQL, Shield and host Ollama. See the [root README](../README.md) for deployment details.

Security events are linked to users, requests and resources in `security_decision_links`. `GET /api/security/decisions` returns only the current user's entries. Original LLM archives remain separate from sanitized notes.

Legacy tests in `tests/` have not been ported to every current authentication boundary and are not a passing regression suite. No new automated suite or attack demonstration was added. Secrets, backups and generated caches are excluded from Git and images.
