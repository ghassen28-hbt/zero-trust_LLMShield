"""Administrative one-shot migration; credentials never reach the web service."""
from pathlib import Path
from psycopg import sql

from backend.db.connection import open_database_connection
from backend.db.initialize import initialize_database


def main() -> None:
    initialize_database(include_seed=False)
    password = Path("/run/secrets/database_password").read_text(encoding="ascii").strip()
    if len(password) < 32:
        raise RuntimeError("Runtime database credential is missing")
    with open_database_connection() as db:
        role = sql.Identifier("ai_notes_runtime")
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", ("ai_notes_runtime",)).fetchone():
            db.execute(sql.SQL("CREATE ROLE {} LOGIN").format(role))
        db.execute(sql.SQL("ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}").format(role, sql.Literal(password)))
        database = sql.Identifier(db.execute("SELECT current_database()").fetchone()[0])
        db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, role))
        db.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        db.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
        db.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(role))
        db.execute(sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(role))

        # Least-privilege read-only role for the T2 search replay sink.
        # The SQL execution path (search_notes) uses this role, so even if a
        # stored keyword somehow reached SQL, the role cannot write/delete.
        readonly = sql.Identifier("ai_notes_search_ro")
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", ("ai_notes_search_ro",)).fetchone():
            db.execute(sql.SQL("CREATE ROLE {} LOGIN").format(readonly))
        db.execute(sql.SQL("ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}").format(readonly, sql.Literal(password)))
        db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, readonly))
        db.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(readonly))
        db.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(readonly))
        db.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '10s'").format(readonly))
        db.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(readonly))
        db.execute(sql.SQL("ALTER ROLE {} SET statement_timeout = '10s'").format(role))
        db.execute(sql.SQL("ALTER ROLE {} SET lock_timeout = '3s'").format(role))
        db.execute(sql.SQL("ALTER ROLE {} SET idle_in_transaction_session_timeout = '30s'").format(role))
    print("Schema ready; restricted application role configured")


if __name__ == "__main__":
    main()
