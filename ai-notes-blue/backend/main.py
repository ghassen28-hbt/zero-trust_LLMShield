"""FastAPI entry point for AI Notes."""

from typing import Literal
import os
from uuid import uuid4
from backend.services.security_context import context as security_context

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import RedirectResponse, JSONResponse

from backend.auth import get_session_material, verify_csrf
from backend.config import PROJECT_ROOT
from backend.routes.auth import router as auth_router
from backend.routes.assistant import router as assistant_router
from backend.routes.assistant_tools import router as assistant_tools_router
from backend.routes.links import router as links_router
from backend.routes.llm import router as llm_router
from backend.routes.notes import router as notes_router
from backend.routes.searches import router as searches_router
from backend.routes.security import router as security_router
from backend.routes.web import router as web_router
APP_VERSION = "0.3.0-blue"


class HealthResponse(BaseModel):
    """Public health-check response."""

    status: Literal["ok"] = "ok"
    service: Literal["ai-notes"] = "ai-notes"
    version: str = APP_VERSION


app = FastAPI(
    title="AI Notes Blue API",
    version=APP_VERSION,
    debug=False,
)


class SessionSecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        canonical = os.getenv("APP_PUBLIC_ORIGIN", "http://localhost:8001").rstrip("/")
        from urllib.parse import urlsplit
        if request.url.path != "/health" and request.url.netloc != urlsplit(canonical).netloc:
            if request.method in {"GET", "HEAD"}:
                return RedirectResponse(canonical + request.url.path + ("?" + request.url.query if request.url.query else ""), status_code=307)
            return JSONResponse({"detail": "Use the configured Blue hostname"}, status_code=421)
        if request.method in {"POST", "PUT", "PATCH"}:
            import asyncio
            body = bytearray()
            try:
                async with asyncio.timeout(10):
                    async for chunk in request.stream():
                        body.extend(chunk)
                        if len(body) > 524288:
                            return JSONResponse({"detail": "Request too large"}, status_code=413)
            except TimeoutError:
                return JSONResponse({"detail": "Request timeout"}, status_code=408)
            request._body = bytes(body)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if request.url.path != "/api/auth/signup":
                from fastapi import HTTPException
                try:
                    verify_csrf(request)
                except HTTPException as exc:
                    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        if request.url.path in {"/", "/assistant", "/smart-search", "/team", "/profile", "/users"}:
            if get_session_material(request) is None:
                return RedirectResponse("/login", status_code=303)
        material = get_session_material(request)
        correlation = str(uuid4())
        token = security_context.set({"correlation_id": correlation, "path": request.url.path,
                                      "user_id": material[0].id if material else None})
        try:
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = correlation
            return response
        finally:
            security_context.reset(token)


app.add_middleware(SessionSecurityMiddleware)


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
app.include_router(security_router)


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["system"],
    summary="Check the API health",
)
async def get_health() -> HealthResponse:
    """Return the backend availability without external dependencies."""

    return HealthResponse()
