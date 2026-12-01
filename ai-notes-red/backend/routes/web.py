"""Server-rendered web interface routes."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from backend.auth import require_user
from backend.config import PROJECT_ROOT
from backend.db import notes as note_repository
from backend.db.connection import open_database_connection

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(PROJECT_ROOT / "templates"))


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"page_title": "Sign in", "auth_page": True},
    )


@router.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="signup.html",
        context={"page_title": "Create an account", "auth_page": True},
    )


@router.get("/users", response_class=HTMLResponse)
def users_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="users.html",
        context={"active_nav": "users", "page_title": "Members"},
    )


@router.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    """Render the responsive AI Notes workspace overview."""

    user = require_user(request)
    notes = note_repository.list_notes(
        limit=100,
        user_id=user.id,
        organization_id=user.organization_id,
        role=user.role,
        department_id=user.department_id,
    )
    note_count = len(notes)
    with open_database_connection() as connection:
        policy_row = connection.execute(
            "SELECT sharing_policy FROM organizations WHERE id = %s", (user.organization_id,)
        ).fetchone()
    allowed_roles = (policy_row[0] if policy_row else {}).get(user.role, [])

    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "active_nav": "notes",
            "database_unavailable": False,
            "note_count": note_count,
            "notes": notes,
            "page_title": "My notes",
            "current_user_role": user.role,
            "current_user_id": user.id,
            "sharing_allowed_roles": allowed_roles,
        },
    )


@router.get("/assistant", response_class=HTMLResponse)
def assistant(request: Request) -> HTMLResponse:
    """Render the interactive LLM assistant workspace."""

    user = require_user(request)
    response = templates.TemplateResponse(
        request=request,
        name="assistant.html",
        context={
            "active_nav": "assistant",
            "page_title": "AI Assistant",
            "current_user_id": user.id,
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/smart-search", response_class=HTMLResponse)
def smart_search(request: Request) -> HTMLResponse:
    """Render the standalone Smart Search workspace."""

    return templates.TemplateResponse(
        request=request,
        name="smart_search.html",
        context={
            "active_nav": "smart-search",
            "page_title": "Smart Search",
        },
    )


@router.get("/tools", response_class=RedirectResponse)
def legacy_smart_tools() -> RedirectResponse:
    """Preserve old links while Smart Search moves to its dedicated page."""

    return RedirectResponse(url="/smart-search", status_code=307)
