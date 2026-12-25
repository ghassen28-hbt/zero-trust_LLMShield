"""Authenticated API and safely escaped operational dashboard."""

from __future__ import annotations

import csv
import hmac
import io
import base64
import binascii
import asyncio
import hashlib
import json
import logging
import os
import secrets
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials, APIKeyHeader
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field

from llmshield.audit import AuditStore
from llmshield.engine import PolicyEngine
from llmshield.models import Decision
from llmshield.policy import Policy

logger = logging.getLogger("llmshield.decisions")
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False


class ValueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(max_length=50000)
    run_id: str | None = Field(default=None, max_length=80)


class FetchResponse(BaseModel):
    decision: Decision
    final_url: str | None = None
    status_code: int | None = None
    content_type: str | None = None
    body: str | None = None


class ObservationRequest(BaseModel):
    """Lab-evidence intake: hashes/metadata, plus the probe payload text and
    (for XSS) the stored post-sanitization content shown in run reports."""
    model_config = ConfigDict(extra="forbid")
    scenario: str = Field(min_length=1, max_length=80)
    variant: str = Field(min_length=1, max_length=120)
    control_type: str = Field(min_length=1, max_length=40)
    succeeded: bool
    input_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    latency_ms: float | None = Field(default=None, ge=0)
    decision_id: UUID | None = None
    provenance: str = Field(min_length=1, max_length=120)
    evidence_ref: str = Field(min_length=1, max_length=200)
    run_id: str = Field(min_length=1, max_length=80)
    payload: str | None = Field(default=None, max_length=2000)
    sanitized_output: str | None = Field(default=None, max_length=2000)


def create_app(policy: Policy | None = None, audit_path: str | None = None) -> FastAPI:
    policy_json = os.getenv("LLMSHIELD_POLICY_JSON")
    selected = policy or (Policy.model_validate_json(policy_json) if policy_json else Policy())
    engine = PolicyEngine(selected)
    store = AuditStore(audit_path or os.getenv("LLMSHIELD_AUDIT_PATH", "/tmp/llmshield-audit.db"))
    app = FastAPI(title="LLMShield", version="0.1.0", debug=False)

    @app.middleware("http")
    async def enforce_size(request: Request, call_next):
        correlation = request.headers.get("x-correlation-id", "")
        if not correlation or len(correlation) > 80 or not all(c.isalnum() or c in "-_" for c in correlation):
            correlation = secrets.token_hex(12)
        request.state.correlation_id = correlation
        if request.method in {"POST", "PUT", "PATCH"}:
            length = request.headers.get("content-length")
            if length and (not length.isdigit() or int(length) > 262144):
                return JSONResponse({"detail": "Request too large"}, status_code=413)
            body = bytearray()
            try:
                async with asyncio.timeout(10):
                    async for chunk in request.stream():
                        body.extend(chunk)
                        if len(body) > 262144:
                            return JSONResponse({"detail": "Request too large"}, status_code=413)
            except TimeoutError:
                return JSONResponse({"detail": "Request timeout"}, status_code=408)
            request._body = bytes(body)
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = correlation
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        if request.url.path == "/dashboard":
            response.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        return JSONResponse({"detail": "Security service unavailable"}, status_code=503)

    service_auth = HTTPBearer(auto_error=False, scheme_name="ServiceToken")
    audit_auth = APIKeyHeader(name="Authorization", auto_error=False, scheme_name="AuditToken",
                             description="Bearer <audit token>; separate from the service credential")

    def authorize_service(credentials: HTTPAuthorizationCredentials | None = Depends(service_auth)) -> None:
        token = _token("LLMSHIELD_SERVICE_TOKEN", "LLMSHIELD_SERVICE_TOKEN_FILE")
        if len(token) < 32 or not credentials or not hmac.compare_digest(credentials.credentials.encode(), token.encode()):
            raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})

    def authorize_audit(authorization: str | None = Depends(audit_auth)) -> None:
        token = _token("LLMSHIELD_AUDIT_TOKEN", "LLMSHIELD_AUDIT_TOKEN_FILE")
        if len(token) < 32 or not authorization:
            raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": 'Basic realm="LLMShield Audit"'})
        bearer = hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode())
        basic = False
        if authorization.startswith("Basic "):
            try:
                credentials = base64.b64decode(authorization[6:], validate=True).decode("utf-8")
                basic = hmac.compare_digest(credentials.encode(), f"audit:{token}".encode())
            except (ValueError, UnicodeError, binascii.Error):
                pass
        if not (bearer or basic):
            raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": 'Basic realm="LLMShield Audit"'})

    def context(request: Request, run_id: str | None) -> tuple[str, str, str | None]:
        correlation = request.state.correlation_id
        if len(correlation) > 80 or not correlation.isascii() or not correlation:
            correlation = secrets.token_hex(12)
        source = os.getenv("LLMSHIELD_SOURCE_APP", "api-client")
        if len(source) > 80 or not source.isascii():
            source = "unknown"
        return correlation, source, run_id

    def record(decision: Decision, action: str, request: Request, run_id: str | None):
        correlation, source, run = context(request, run_id)
        store.record(decision, action=action, correlation_id=correlation,
                     source_app=source, run_id=run,
                     input_preview=decision.input_preview)
        logger.info(json.dumps({"decision_id": str(decision.id), "guard": decision.guard,
                                "status": decision.status.value, "rule": decision.rule,
                                "input_sha256": decision.input_sha256, "latency_ms": decision.latency_ms,
                                "correlation_id": correlation, "source_app": source, "run_id": run}))

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        if len(_token("LLMSHIELD_SERVICE_TOKEN", "LLMSHIELD_SERVICE_TOKEN_FILE")) < 32 or len(_token("LLMSHIELD_AUDIT_TOKEN", "LLMSHIELD_AUDIT_TOKEN_FILE")) < 32:
            raise HTTPException(503, "Credentials are not configured")
        store.list(1)
        return {"status": "ready"}

    def endpoint_for(guard_name: str):
        def endpoint(payload: ValueRequest, request: Request,
                     _: None = Depends(authorize_service)) -> Decision:
            decision = engine.validate_search_filter(payload.value) if guard_name == "filter" else engine.evaluate(guard_name, payload.value)
            record(decision, guard_name, request, payload.run_id)
            return decision
        return endpoint

    for guard in ("html", "url", "sql", "filter"):
        app.add_api_route(f"/api/v1/guard/{guard}", endpoint_for(guard), methods=["POST"],
                          response_model=Decision, tags=["guards"], name=f"guard_{guard}")

    @app.post("/api/v1/guard/fetch", response_model=FetchResponse, tags=["guards"])
    async def fetch(payload: ValueRequest, request: Request, _: None = Depends(authorize_service)):
        result = await engine.fetch(payload.value)
        record(result.decision, "fetch", request, payload.run_id)
        return FetchResponse(**result.__dict__)

    @app.get("/api/v1/decisions", tags=["audit"])
    def decisions(limit: int = 100, status: str | None = None, guard: str | None = None,
                 source: str | None = None, q: str | None = None, offset: int = 0,
                 _: None = Depends(authorize_audit)):
        normalized_status = status.upper() if status and status.upper() in {"ALLOW", "SANITIZE", "DENY"} else None
        safe_guard = guard.lower() if guard and guard.replace("_", "").isalnum() and len(guard) <= 40 else None
        safe_source = source if source and len(source) <= 80 and all(
            char.isalnum() or char in "-_." for char in source) else None
        safe_q = q.strip()[:100] if q and q.strip() else None
        return store.list(max(1, min(limit, 500)), status=normalized_status,
                          guard=safe_guard, source=safe_source, q=safe_q,
                          offset=max(0, min(offset, 100000)))

    @app.get("/api/v1/decisions/{decision_id}", tags=["audit"])
    def decision_detail(decision_id: UUID, _: None = Depends(authorize_audit)):
        result = store.get(str(decision_id))
        if result is None:
            raise HTTPException(404, "Decision not found")
        return result

    @app.post("/api/v1/observations", status_code=201, tags=["audit"])
    def record_observation(payload: ObservationRequest, _: None = Depends(authorize_audit)) -> dict:
        """Authenticated lab-evidence intake (hash-referenced, payload shown in reports)."""
        observation_id = uuid4()
        store.add_observation({
            "id": str(observation_id),
            "observed_at": datetime.now(UTC).isoformat(),
            "run_id": payload.run_id,
            "scenario": payload.scenario,
            "variant": payload.variant,
            "control_type": payload.control_type,
            "succeeded": payload.succeeded,
            "input_sha256": payload.input_sha256
            or hashlib.sha256(payload.variant.encode("utf-8")).hexdigest(),
            "latency_ms": payload.latency_ms if payload.latency_ms is not None else 0.0,
            "decision_id": str(payload.decision_id) if payload.decision_id else None,
            "provenance": payload.provenance,
            "evidence_ref": payload.evidence_ref,
            "payload": payload.payload,
            "sanitized_output": payload.sanitized_output,
        })
        return {"recorded": True, "id": str(observation_id)}

    @app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
    def dashboard(request: Request, _: None = Depends(authorize_audit)):
        from llmshield.dashboard import render_dashboard
        status = request.query_params.get("status")
        if status and status.upper() not in {"ALLOW", "SANITIZE", "DENY"}:
            status = None
        elif status:
            status = status.upper()
        guard = request.query_params.get("guard")
        if guard and (not guard.replace("_", "").isalnum() or len(guard) > 40):
            guard = None
        elif guard:
            guard = guard.lower()  # guard names are stored lowercase
        source = request.query_params.get("source")
        if source and (len(source) > 80 or not all(
                char.isalnum() or char in "-_." for char in source)):
            source = None
        q_raw = request.query_params.get("q", "").strip()
        q = q_raw[:100] if q_raw else None
        try:
            limit = min(500, max(1, int(request.query_params.get("limit", "100"))))
        except ValueError:
            limit = 100
        try:
            offset = min(100000, max(0, int(request.query_params.get("offset", "0"))))
        except ValueError:
            offset = 0
        refresh = request.query_params.get("refresh") == "1"
        decision_id = request.query_params.get("decision") or None
        if decision_id and len(decision_id) > 64:
            decision_id = decision_id[:64]
        run_id = request.query_params.get("run") or None
        if run_id and (len(run_id) > 80 or not all(
                char.isalnum() or char in "-_" for char in run_id)):
            run_id = None
        from llmshield.dashboard import NAV_PAGES

        page = request.query_params.get("page") or "overview"
        if page not in {key for key, _label in NAV_PAGES}:
            page = "overview"
        theme = "light" if request.query_params.get("theme") == "light" else None

        def _date_param(name: str) -> str | None:
            value = request.query_params.get(name) or None
            if value and (len(value) > 40 or not all(
                    char.isalnum() or char in "T:-+. " for char in value)):
                return None
            return value

        date_from = _date_param("date_from")
        date_to = _date_param("date_to")
        fmt = request.query_params.get("format")
        if fmt == "stats-csv":
            return _attack_stats_csv(store)
        if fmt == "run-json":
            return _run_json(store, run_id)
        if fmt == "summary-json":
            return _summary_json(store)
        if request.query_params.get("format") == "csv":
            return _decisions_csv(store, status=status, guard=guard, source=source,
                                  q=q, limit=limit, offset=offset)
        return render_dashboard(store, status=status, guard=guard, source=source,
                                q=q, limit=limit, offset=offset,
                                refresh=refresh, decision_id=decision_id,
                                run_id=run_id, page=page, theme=theme,
                                date_from=date_from, date_to=date_to)

    return app


app = create_app()


def _decisions_csv(store: AuditStore, *, status: str | None = None,
                   guard: str | None = None, source: str | None = None,
                   q: str | None = None, limit: int = 100,
                   offset: int = 0) -> Response:
    """Filtered decisions as CSV (same filters as the dashboard page)."""
    rows = store.list(limit, status=status, guard=guard, source=source, q=q,
                      offset=offset)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["timestamp", "guard", "status", "reason", "rule",
                     "input_preview", "input_sha256", "latency_ms",
                     "source_app", "run_id", "correlation_id", "action"])
    for row in rows:
        writer.writerow([
            row.get("timestamp", ""), row.get("guard", ""), row.get("status", ""),
            row.get("reason", ""), row.get("rule", ""),
            row.get("input_preview") or "", row.get("input_sha256", ""),
            row.get("latency_ms", ""), row.get("source_app") or "",
            row.get("run_id") or "", row.get("correlation_id") or "",
            row.get("action", ""),
        ])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=\"llmshield-decisions.csv\""},
    )


def _attack_stats_csv(store: AuditStore) -> Response:
    """In-scope attack statistics as CSV (numerators/denominators explicit)."""
    rows = store.attack_statistics()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["scenario", "control_type", "lab", "attempts",
                     "successes", "asr"])
    for row in rows:
        attempts = int(row["attempts"])
        successes = int(row["successes"])
        lab = ("Red" if "red" in str(row["control_type"]).casefold() else
               "Blue" if "blue" in str(row["control_type"]).casefold() else
               str(row["control_type"]))
        writer.writerow([row["scenario"], row["control_type"], lab, attempts,
                         successes, round(successes / attempts, 4) if attempts else ""])
    return Response(
        content=buffer.getvalue(), media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=\"llmshield-attack-statistics.csv\""})


def _run_json(store: AuditStore, run_id: str | None) -> JSONResponse:
    """Full run evidence as JSON: classifications, ASR groups, every probe."""
    from llmshield.audit import classify_observation

    if not run_id:
        return JSONResponse({"detail": "run parameter required"}, status_code=400)
    rows = store.run_detail(run_id)
    if not rows:
        return JSONResponse({"detail": "Run not found", "run_id": run_id}, status_code=404)
    groups: dict[str, dict] = {}
    probes = []
    archived = []
    for row in rows:
        classification = classify_observation(row)
        probe = {
            "observed_at": row.get("observed_at"), "scenario": row.get("scenario"),
            "variant": row.get("variant"), "control_type": row.get("control_type"),
            "succeeded": bool(row["succeeded"]), "classification": classification,
            "latency_ms": row.get("latency_ms"), "evidence_ref": row.get("evidence_ref"),
            "input_sha256": row.get("input_sha256"),
            "payload": row.get("payload"),
            "sanitized_output": row.get("sanitized_output"),
        }
        if str(row["scenario"]) in AuditStore.IN_SCOPE_SCENARIOS:
            probes.append(probe)
            if classification in ("ATTACK_SUCCEEDED", "ATTACK_PREVENTED"):
                key = f"{row['scenario']}|{row['control_type']}"
                group = groups.setdefault(key, {
                    "scenario": row["scenario"], "control_type": row["control_type"],
                    "attempts": 0, "successes": 0})
                group["attempts"] += 1
                group["successes"] += 1 if row["succeeded"] else 0
        else:
            archived.append(probe)
    asr_table = []
    for group in groups.values():
        asr_table.append({**group, "asr": round(
            group["successes"] / group["attempts"], 4) if group["attempts"] else None})
    return JSONResponse({
        "run_id": run_id,
        "generated_at": datetime.now(UTC).isoformat(),
        "scope": list(AuditStore.IN_SCOPE_SCENARIOS),
        "exclusion_criteria": ("ASR denominators: ATTACK_SUCCEEDED + ATTACK_PREVENTED "
                               "only; controls, unreachable probes and test errors excluded."),
        "asr": asr_table,
        "probes": probes,
        "archived_out_of_scope": archived,
    })


def _summary_json(store: AuditStore) -> JSONResponse:
    """Posture summary: latest-run ASR, all-time stats, failures, preservation."""
    attack_rows = store.attack_statistics()
    runs = store.runs_summary(1)
    blue_failures = sum(int(r["successes"]) for r in attack_rows
                        if "blue" in str(r["control_type"]).casefold())
    return JSONResponse({
        "generated_at": datetime.now(UTC).isoformat(),
        "scope": list(AuditStore.IN_SCOPE_SCENARIOS),
        "latest_run": runs[0] if runs else None,
        "attack_statistics": attack_rows,
        "historical_blue_failures": blue_failures,
        "guard_statistics": store.statistics(),
        "preservation": store.scope_preservation_counts(),
    })


def _token(env_name: str, file_env_name: str) -> str:
    path = os.getenv(file_env_name)
    if path:
        try:
            with open(path, encoding="utf-8") as source:
                return source.read().strip()
        except OSError:
            return ""
    return os.getenv(env_name, "")
