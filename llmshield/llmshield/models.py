"""Typed decisions and policy contracts."""

from __future__ import annotations

import hashlib
import os
import re
from datetime import UTC, datetime
from enum import StrEnum
from time import perf_counter
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class Status(StrEnum):
    ALLOW = "ALLOW"
    SANITIZE = "SANITIZE"
    DENY = "DENY"


def _preview_cap() -> int:
    """Operator-configurable bound for the audit preview (0 disables it)."""
    try:
        return max(0, min(512, int(os.getenv("LLMSHIELD_AUDIT_PREVIEW_CHARS", "96"))))
    except ValueError:
        return 96


def _input_preview(raw: str) -> str | None:
    """Bounded, whitespace-collapsed excerpt kept for operator triage only.

    Full payloads are never retained; the preview is capped by
    LLMSHIELD_AUDIT_PREVIEW_CHARS (default 96, 0 restores payload-free audits).
    """
    cap = _preview_cap()
    if cap <= 0:
        return None
    collapsed = re.sub(r"\s+", " ", raw).strip()
    if not collapsed:
        return None
    return collapsed[:cap]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID = Field(default_factory=uuid4)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    guard: str
    status: Status
    reason: str
    rule: str
    input_sha256: str
    sanitized_output: str | None = None
    latency_ms: float
    audit_metadata: dict[str, str | int | bool] = Field(default_factory=dict)
    input_preview: str | None = None


def make_decision(guard: str, status: Status, reason: str, rule: str,
                  raw: str, started: float, sanitized: str | None = None,
                  metadata: dict[str, str | int | bool] | None = None) -> Decision:
    return Decision(guard=guard, status=status, reason=reason, rule=rule,
                    input_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                    sanitized_output=sanitized,
                    latency_ms=round((perf_counter() - started) * 1000, 3),
                    audit_metadata=metadata or {},
                    input_preview=_input_preview(raw))
