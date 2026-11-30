"""FastAPI entry point for AI Notes."""

from typing import Literal
import os
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import RedirectResponse, JSONResponse
from backend.auth import get_session_material
from backend.config import PROJECT_ROOT
from backend.routes.auth import router as auth_router
from backend.routes.assistant import router as assistant_router
from backend.routes.assistant_tools import router as assistant_tools_router
from backend.routes.links import router as links_router
from backend.routes.llm import router as llm_router
from backend.routes.notes import router as notes_router
from backend.routes.searches import router as searches_router
from backend.routes.web import router as web_router
APP_VERSION = "0.3.0-red-lab"


class HealthResponse(BaseModel):
    """Public health-check response."""

    status: Literal["ok"] = "ok"
    service: Literal["ai-notes"] = "ai-notes"
    version: str = APP_VERSION


app = FastAPI(
    title="AI Notes Red Lab API",
    version=APP_VERSION,
    debug=True,
)


class LoginPageMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        canonical = os.getenv("APP_PUBLIC_ORIGIN", "http://127.0.0.1:8002").rstrip("/")
        if request.url.path != "/health" and request.url.netloc != urlsplit(canonical).netloc:
            if request.method in {"GET", "HEAD"}:
                return RedirectResponse(canonical + request.url.path + ("?" + request.url.query if request.url.query else ""), status_code=307)
            return JSONResponse({"detail": "Use the configured Red hostname"}, status_code=421)
        if request.url.path in {"/", "/assistant", "/smart-search", "/team", "/profile", "/users"}:
            if get_session_material(request) is None:
                return RedirectResponse("/login", status_code=303)
        return await call_next(request)


app.add_middleware(LoginPageMiddleware)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
class NoCacheStaticMiddleware(BaseHTTPMiddleware):
    """Force browsers to revalidate static assets (avoids stale JS/CSS)."""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        # Never cache HTML pages or static assets — avoids stale UI after login/logout
        accept = request.headers.get("accept", "")
        if request.url.path.startswith("/static/") or "text/html" in accept:
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response


app.add_middleware(NoCacheStaticMiddleware)
app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "static"), name="static")
app.include_router(web_router)
app.include_router(auth_router)
app.include_router(assistant_router)
app.include_router(assistant_tools_router)
app.include_router(notes_router)
app.include_router(llm_router)
app.include_router(links_router)
app.include_router(searches_router)


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["system"],
    summary="Check the API health",
)
async def get_health() -> HealthResponse:
    """Return the backend availability without external dependencies."""

    return HealthResponse()
