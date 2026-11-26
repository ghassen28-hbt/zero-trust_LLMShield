"""Request-scoped provenance shared with synchronous endpoint workers."""
from contextvars import ContextVar

context: ContextVar[dict | None] = ContextVar("security_context", default=None)


def bind_resource(kind: str, resource_id: int, source_output_id: int | None = None) -> None:
    state = context.get()
    if state is None:
        return
    from backend.db.connection import open_database_connection
    with open_database_connection() as db:
        db.execute("""UPDATE security_decision_links
                      SET resource_kind=%s, resource_id=%s, source_output_id=%s,
                          source_output_sha256=(SELECT sha256 FROM llm_outputs WHERE id=%s)
                      WHERE correlation_id=%s AND user_id=%s""",
                   (kind, resource_id, source_output_id, source_output_id, state["correlation_id"], state.get("user_id")))


def record_decision(decision: dict, correlation_id: str) -> None:
    state = context.get() or {}
    from backend.db.connection import open_database_connection
    with open_database_connection() as db:
        db.execute("""INSERT INTO security_decision_links
            (decision_id, correlation_id, user_id, request_path, guard, status,
             rule, input_sha256, latency_ms)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (decision["id"], correlation_id, state.get("user_id"), state.get("path", "backend"),
             decision["guard"], decision["status"], decision["rule"], decision["input_sha256"], decision["latency_ms"]))
