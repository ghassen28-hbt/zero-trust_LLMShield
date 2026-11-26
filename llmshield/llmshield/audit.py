"""Append-only, payload-free SQLite audit for a single service instance."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from llmshield.models import Decision


class AuditStore:
    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS decisions (
                id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, guard TEXT NOT NULL,
                action TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
                rule TEXT NOT NULL, input_sha256 TEXT NOT NULL, latency_ms REAL NOT NULL,
                correlation_id TEXT, source_app TEXT, run_id TEXT, metadata TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS lab_observations (
                id TEXT PRIMARY KEY, observed_at TEXT NOT NULL, run_id TEXT NOT NULL,
                scenario TEXT NOT NULL, variant TEXT NOT NULL, control_type TEXT NOT NULL,
                succeeded INTEGER NOT NULL, input_sha256 TEXT NOT NULL,
                latency_ms REAL NOT NULL, decision_id TEXT, provenance TEXT NOT NULL,
                evidence_ref TEXT NOT NULL
            )""")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def record(self, decision: Decision, *, action: str, correlation_id: str,
               source_app: str, run_id: str | None) -> None:
        with self._connect() as db:
            db.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (str(decision.id), decision.timestamp.isoformat(), decision.guard, action,
                        decision.status.value, decision.reason, decision.rule, decision.input_sha256,
                        decision.latency_ms, correlation_id, source_app, run_id,
                        json.dumps(decision.audit_metadata, sort_keys=True)))

    def list(self, limit: int = 100) -> list[dict]:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM decisions ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def get(self, decision_id: str) -> dict | None:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        return dict(row) if row else None

    def add_observation(self, record: dict) -> None:
        with self._connect() as db:
            db.execute("INSERT INTO lab_observations VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (record["id"], record["observed_at"], record["run_id"],
                        record["scenario"], record["variant"], record["control_type"],
                        int(record["succeeded"]), record["input_sha256"],
                        record["latency_ms"], record.get("decision_id"),
                        record["provenance"], record["evidence_ref"]))

    def observations(self) -> list[dict]:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM lab_observations ORDER BY observed_at DESC LIMIT 100").fetchall()
        return [dict(row) for row in rows]

    def statistics(self) -> dict:
        with self._connect() as db:
            total, latency = db.execute("SELECT COUNT(*), COALESCE(AVG(latency_ms),0) FROM decisions").fetchone()
            counts = dict(db.execute("SELECT status, COUNT(*) FROM decisions GROUP BY status").fetchall())
            guards = dict(db.execute("SELECT guard, COUNT(*) FROM decisions GROUP BY guard").fetchall())
        return {"total": total, "mean_latency_ms": round(latency, 2), "decisions": counts, "guards": guards}
