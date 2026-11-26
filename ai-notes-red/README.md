# AI Notes Red — isolated vulnerable lab

This copy is intentionally unsafe. Login and signup work as in the original application, but there is no CSRF token, CSRF cookie, or CSRF check. Red does not enforce note ownership or role-based visibility, executes AI note writes without confirmation, interpolates saved-search keywords into SQL, and fetches link-preview URLs without private-address or redirect guards. Saved-search run no longer checks AI provenance. These choices exist only in Red.

Start with `docker compose up --build -d` and open http://127.0.0.1:8002. Sign in as `lab@red.local` using `RED_LAB_PASSWORD` from the local `.env` file. For signup, the lab's initial one-time invitation codes are `1111` (employee), `2222` (supervisor), and `3333` (director); managers can issue new invitations on the Members page. The database and Docker volume are separate from Blue and the original app.

Keep this environment on loopback, use only disposable synthetic data, and never expose it to a public network. Database schema checks and bounded request models remain where needed for the application to run; this is a deliberately vulnerable lab, not a promise that every possible safeguard has been removed. LLMShield is not installed.

Red now uses the `ai_notes_red_session` cookie and a dedicated canonical hostname. Existing sessions need a fresh login. Its laboratory vulnerabilities remain unchanged.
