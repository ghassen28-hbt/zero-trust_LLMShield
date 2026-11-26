"""Expose only the authenticated user's payload-free decision links."""
from fastapi import APIRouter, Depends, Query
from psycopg.rows import dict_row
from backend.auth import AuthenticatedUser, require_user
from backend.db.connection import open_database_connection

router = APIRouter(prefix="/api/security", tags=["security"])


@router.get("/decisions")
def decisions(limit: int = Query(default=50, ge=1, le=100),
              user: AuthenticatedUser = Depends(require_user)):
    with open_database_connection() as db:
        with db.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SELECT * FROM security_decision_links WHERE user_id=%s ORDER BY created_at DESC LIMIT %s",
                           (user.id, limit))
            return cursor.fetchall()
