"""Backend-only fail-closed LLMShield integration."""

import os
import hashlib
from uuid import uuid4

import httpx
from fastapi import HTTPException
from backend.services.security_context import context, record_decision
from starlette.concurrency import run_in_threadpool


def _headers() -> dict[str, str]:
    path = os.getenv("LLMSHIELD_SERVICE_TOKEN_FILE", "")
    try:
        if path:
            with open(path, encoding="utf-8") as source:
                token = source.read().strip()
        else:
            token = os.getenv("LLMSHIELD_SERVICE_TOKEN", "")
    except OSError:
        token = ""
    if len(token) < 32:
        raise HTTPException(503, "Security service unavailable")
    state = context.get() or {}
    return {"Authorization": f"Bearer {token}", "X-Source-App": "ai-notes-blue",
            "X-Correlation-ID": state.get("correlation_id", str(uuid4()))}


def _base_url() -> str:
    return os.getenv("LLMSHIELD_BASE_URL", "http://llmshield:8080").rstrip("/")


def _valid_decision(decision: object, value: str, guard_name: str) -> bool:
    return (isinstance(decision, dict)
            and decision.get("guard") == guard_name
            and decision.get("input_sha256") == hashlib.sha256(value.encode("utf-8")).hexdigest()
            and isinstance(decision.get("id"), str))


def guard(guard_name: str, value: str) -> dict:
    headers = _headers()
    try:
        with httpx.Client(timeout=8, trust_env=False) as client:
            response = client.post(f"{_base_url()}/api/v1/guard/{guard_name}",
                                   json={"value": value}, headers=headers)
            response.raise_for_status()
            decision = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Security service unavailable") from exc
    if not _valid_decision(decision, value, "ssrf" if guard_name == "url" else guard_name):
        raise HTTPException(503, "Invalid security decision")
    record_decision(decision, headers["X-Correlation-ID"])
    if decision.get("status") == "DENY":
        raise HTTPException(422, "Security policy denied this content")
    if decision.get("status") not in {"ALLOW", "SANITIZE"}:
        raise HTTPException(503, "Invalid security decision")
    if guard_name == "html" and not isinstance(decision.get("sanitized_output"), str):
        raise HTTPException(503, "Invalid security decision")
    return decision


async def fetch(url: str) -> dict:
    headers = _headers()
    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            response = await client.post(f"{_base_url()}/api/v1/guard/fetch",
                                         json={"value": url}, headers=headers)
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Security service unavailable") from exc
    if not isinstance(result, dict) or not _valid_decision(result.get("decision"), url, "ssrf"):
        raise HTTPException(503, "Invalid security decision")
    await run_in_threadpool(record_decision, result["decision"], headers["X-Correlation-ID"])
    if result["decision"].get("status") == "DENY":
        raise HTTPException(403, "Destination refused")
    if result["decision"].get("status") != "ALLOW":
        raise HTTPException(503, "Invalid security decision")
    if (not all(isinstance(result.get(key), str) for key in ("body", "final_url", "content_type"))
            or type(result.get("status_code")) is not int):
        raise HTTPException(503, "Invalid security response")
    return result
