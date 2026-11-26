"""Canonical hashing for persisted Smart Search filters."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def filter_sha256(filter_data: dict[str, Any]) -> str:
    """Return a stable digest for a validated structured-search filter."""

    canonical = json.dumps(
        filter_data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
