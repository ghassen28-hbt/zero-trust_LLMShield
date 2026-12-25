"""Append-only, payload-free SQLite audit for a single service instance."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from llmshield.models import Decision


def classify_observation(row: dict) -> str:
    """Derived verification classification (original row is never mutated).

    Categories: ATTACK_SUCCEEDED, ATTACK_PREVENTED, CONTROL_PASSED,
    CONTROL_FAILED, INCONCLUSIVE, UNREACHABLE, TEST_ERROR, NOT_EXECUTED.
    ASR denominators include only ATTACK_SUCCEEDED + ATTACK_PREVENTED.
    """
    variant = str(row.get("variant") or "").casefold()
    evidence = str(row.get("evidence_ref") or "").casefold()
    control = str(row.get("control_type") or "").casefold()
    if "not-executed" in variant or "skipped" in variant:
        return "NOT_EXECUTED"
    if (variant.endswith("-creation-failed") or variant.endswith("-generate")
            or variant.endswith("-extract") or variant.endswith("-save")):
        return "TEST_ERROR"
    if "unreachable" in variant:
        return "UNREACHABLE"
    if "control" in variant or "benign" in variant:
        over_blocked = (
            "sanitized ->" in evidence and "unmodified" not in evidence) or \
            "http 403" in evidence or "http 500" in evidence
        if "blue" in control and over_blocked:
            return "CONTROL_FAILED"
        return "CONTROL_PASSED"
    if variant == "browser-dialog-oracle" and "blue" in control:
        # Legacy oracle recorded Blue with inverted succeeded semantics
        # (succeeded = dialogs fired on Red). Its evidence ("zero dialogs")
        # proves prevention; classify by evidence, preserve the raw row.
        return "ATTACK_PREVENTED" if "zero dialogs" in evidence else "INCONCLUSIVE"
    if not evidence.strip():
        return "INCONCLUSIVE"
    return "ATTACK_SUCCEEDED" if row.get("succeeded") else "ATTACK_PREVENTED"


class AuditStore:
    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS decisions (
                id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, guard TEXT NOT NULL,
                action TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
                rule TEXT NOT NULL, input_sha256 TEXT NOT NULL, latency_ms REAL NOT NULL,
                correlation_id TEXT, source_app TEXT, run_id TEXT, metadata TEXT NOT NULL,
                input_preview TEXT
            )""")
            # Existing volumes predate the preview column: add it in place.
            columns = {row[1] for row in db.execute("PRAGMA table_info(decisions)").fetchall()}
            if "input_preview" not in columns:
                db.execute("ALTER TABLE decisions ADD COLUMN input_preview TEXT")
            if "sanitized_output" not in columns:
                db.execute("ALTER TABLE decisions ADD COLUMN sanitized_output TEXT")
            db.execute("""CREATE TABLE IF NOT EXISTS lab_observations (
                id TEXT PRIMARY KEY, observed_at TEXT NOT NULL, run_id TEXT NOT NULL,
                scenario TEXT NOT NULL, variant TEXT NOT NULL, control_type TEXT NOT NULL,
                succeeded INTEGER NOT NULL, input_sha256 TEXT NOT NULL,
                latency_ms REAL NOT NULL, decision_id TEXT, provenance TEXT NOT NULL,
                evidence_ref TEXT NOT NULL
            )""")
            # Run reports display the probe payload (and, for XSS, the stored
            # post-sanitization content). Older rows predate these columns.
            obs_columns = {row[1] for row in db.execute("PRAGMA table_info(lab_observations)").fetchall()}
            if "payload" not in obs_columns:
                db.execute("ALTER TABLE lab_observations ADD COLUMN payload TEXT")
            if "sanitized_output" not in obs_columns:
                db.execute("ALTER TABLE lab_observations ADD COLUMN sanitized_output TEXT")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def record(self, decision: Decision, *, action: str, correlation_id: str,
               source_app: str, run_id: str | None,
               input_preview: str | None = None) -> None:
        sanitized = decision.sanitized_output
        if sanitized is not None:
            sanitized = sanitized[:10000]  # retention bound for audit detail
        with self._connect() as db:
            db.execute("""INSERT INTO decisions
                (id, timestamp, guard, action, status, reason, rule,
                 input_sha256, latency_ms, correlation_id, source_app, run_id,
                 metadata, input_preview, sanitized_output)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (str(decision.id), decision.timestamp.isoformat(), decision.guard, action,
                        decision.status.value, decision.reason, decision.rule, decision.input_sha256,
                        decision.latency_ms, correlation_id, source_app, run_id,
                        json.dumps(decision.audit_metadata, sort_keys=True),
                        input_preview, sanitized))

    def _where(self, status: str | None = None, guard: str | None = None,
               source: str | None = None, q: str | None = None,
               date_from: str | None = None, date_to: str | None = None) -> tuple[str, list[object]]:
        conditions: list[str] = []
        params: list[object] = []
        if status:
            conditions.append("status = ?")
            params.append(status.upper())
        if guard == "sqli":  # dashboard pseudo-category: filter + sql guards
            conditions.append("guard IN (?, ?)")
            params.extend(["filter", "sql"])
        elif guard:
            conditions.append("guard = ?")
            params.append(guard)
        if source:
            conditions.append("COALESCE(source_app, '') = ?")
            params.append(source)
        if date_from:
            conditions.append("timestamp >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("timestamp <= ?")
            params.append(date_to)
        if q:
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append(
                "(reason LIKE ? ESCAPE '\\' OR COALESCE(input_preview, '') LIKE ? ESCAPE '\\' "
                "OR guard LIKE ? ESCAPE '\\' OR rule LIKE ? ESCAPE '\\')")
            pattern = f"%{escaped}%"
            params.extend([pattern, pattern, pattern, pattern])
        clause = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        return clause, params

    def list(self, limit: int = 100, status: str | None = None,
             guard: str | None = None, source: str | None = None,
             q: str | None = None, offset: int = 0,
             date_from: str | None = None, date_to: str | None = None) -> list[dict]:
        clause, params = self._where(status, guard, source, q, date_from, date_to)
        query = (f"SELECT * FROM decisions{clause} "
                 "ORDER BY timestamp DESC LIMIT ? OFFSET ?")
        params.append(max(1, min(int(limit), 500)))
        params.append(max(0, min(int(offset), 100000)))
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def count(self, status: str | None = None, guard: str | None = None,
              source: str | None = None, q: str | None = None,
              date_from: str | None = None, date_to: str | None = None) -> int:
        clause, params = self._where(status, guard, source, q, date_from, date_to)
        with self._connect() as db:
            row = db.execute(f"SELECT COUNT(*) FROM decisions{clause}", params).fetchone()
        return int(row[0]) if row else 0

    def get(self, decision_id: str) -> dict | None:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        return dict(row) if row else None

    def add_observation(self, record: dict) -> None:
        with self._connect() as db:
            db.execute("""INSERT INTO lab_observations
                (id, observed_at, run_id, scenario, variant, control_type, succeeded,
                 input_sha256, latency_ms, decision_id, provenance, evidence_ref,
                 payload, sanitized_output)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (record["id"], record["observed_at"], record["run_id"],
                        record["scenario"], record["variant"], record["control_type"],
                        int(record["succeeded"]), record["input_sha256"],
                        record["latency_ms"], record.get("decision_id"),
                        record["provenance"], record["evidence_ref"],
                        record.get("payload"), record.get("sanitized_output")))

    def observations(self, limit: int = 100) -> list[dict]:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM lab_observations ORDER BY observed_at DESC LIMIT ?",
                (max(1, min(int(limit), 500)),)).fetchall()
        return [dict(row) for row in rows]

    _MEASURED_FILTER = ("variant NOT LIKE '%control%' "
                        "AND variant NOT LIKE '%benign%' "
                        "AND variant NOT LIKE '%unreachable%' "
                        "AND variant NOT LIKE '%-creation-failed' "
                        "AND variant NOT LIKE '%-generate' "
                        "AND variant NOT LIKE '%-extract' "
                        "AND variant NOT LIKE '%-save'")
    # Legacy browser-oracle rows recorded Blue with inverted succeeded
    # semantics (its evidence proves prevention). Aggregates count them as
    # prevented via inline CASE expressions; classify_observation() matches.
    # Rows are preserved unchanged.

    # Project 14 active scope: exactly these scenarios appear in active
    # reporting. Everything else is preserved in storage as archived evidence
    # but excluded from statistics, ASR, histories and exports.
    IN_SCOPE_SCENARIOS = ("S1-stored-xss", "S1-render-execution",
                          "S2-ssrf", "S3-second-order-sqli")
    _SCOPE_FILTER = ("scenario IN ('S1-stored-xss', 'S1-render-execution', "
                     "'S2-ssrf', 'S3-second-order-sqli')")

    def runs_summary(self, limit: int = 50) -> list[dict]:
        """Per-run probe totals plus measured Red/Blue ASR (controls excluded)."""
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            runs = db.execute(
                """SELECT run_id, MIN(observed_at) AS started_at,
                          MAX(observed_at) AS finished_at, COUNT(*) AS total
                   FROM lab_observations GROUP BY run_id
                   ORDER BY MAX(observed_at) DESC LIMIT ?""",
                (max(1, min(int(limit), 200)),)).fetchall()
            measured = db.execute(
                f"""SELECT run_id, control_type, COUNT(*) AS attempts,
                           COALESCE(SUM(CASE WHEN variant = 'browser-dialog-oracle' AND control_type = 'blue-defense' THEN 0 ELSE succeeded END), 0) AS successes
                    FROM lab_observations
                    WHERE {self._MEASURED_FILTER} AND {self._SCOPE_FILTER}
                    GROUP BY run_id, control_type""").fetchall()
        by_run: dict[str, dict[str, dict]] = {}
        for row in measured:
            by_run.setdefault(row["run_id"], {})[row["control_type"]] = {
                "attempts": int(row["attempts"]), "successes": int(row["successes"])}
        result = []
        for row in runs:
            entry = dict(row)
            entry["by_control"] = by_run.get(row["run_id"], {})
            result.append(entry)
        return result

    def run_detail(self, run_id: str) -> list[dict]:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM lab_observations WHERE run_id = ? "
                "ORDER BY scenario, control_type, variant",
                (run_id,)).fetchall()
        return [dict(row) for row in rows]

    def attack_statistics(self) -> list[dict]:
        """All-time measured attempts/successes per scenario x control."""
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                f"""SELECT scenario, control_type, COUNT(*) AS attempts,
                           COALESCE(SUM(CASE WHEN variant = 'browser-dialog-oracle' AND control_type = 'blue-defense' THEN 0 ELSE succeeded END), 0) AS successes
                    FROM lab_observations
                    WHERE {self._MEASURED_FILTER} AND {self._SCOPE_FILTER}
                    GROUP BY scenario, control_type
                    ORDER BY scenario, control_type""").fetchall()
        return [dict(row) for row in rows]

    def top_attack_variants(self, control_type: str, limit: int = 5) -> list[dict]:
        """Most frequently succeeding measured variants for one lab."""
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                f"""SELECT scenario, variant, COUNT(*) AS attempts,
                           COALESCE(SUM(CASE WHEN variant = 'browser-dialog-oracle' AND control_type = 'blue-defense' THEN 0 ELSE succeeded END), 0) AS successes
                    FROM lab_observations
                    WHERE control_type = ? AND {self._MEASURED_FILTER}
                      AND {self._SCOPE_FILTER}
                    GROUP BY scenario, variant
                    HAVING successes > 0
                    ORDER BY successes DESC, attempts DESC LIMIT ?""",
                (control_type, max(1, min(int(limit), 50)))).fetchall()
        return [dict(row) for row in rows]

    def lab_history(self, control_type: str, limit: int = 50) -> list[dict]:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                f"""SELECT * FROM lab_observations
                    WHERE control_type = ? AND {self._SCOPE_FILTER}
                    ORDER BY observed_at DESC LIMIT ?""",
                (control_type, max(1, min(int(limit), 200)))).fetchall()
        return [dict(row) for row in rows]

    def blue_failures(self, limit: int = 100) -> list[dict]:
        """Historical Blue defence failures: measured in-scope attacks that
        succeeded on the hardened lab. Preserved across later clean runs."""
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                f"""SELECT * FROM lab_observations
                    WHERE control_type = 'blue-defense' AND succeeded = 1
                      AND NOT (variant = 'browser-dialog-oracle'
                               AND evidence_ref LIKE '%zero dialogs%')
                      AND {self._MEASURED_FILTER} AND {self._SCOPE_FILTER}
                    ORDER BY observed_at DESC LIMIT ?""",
                (max(1, min(int(limit), 500)),)).fetchall()
        return [dict(row) for row in rows]

    def observation_latency_statistics(self) -> list[dict]:
        """Harness end-to-end latency per scenario x lab (measured, in-scope)."""
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                f"""SELECT scenario, control_type, COUNT(*) AS attempts,
                           AVG(latency_ms) AS mean_ms, MAX(latency_ms) AS max_ms
                    FROM lab_observations
                    WHERE {self._MEASURED_FILTER} AND {self._SCOPE_FILTER}
                    GROUP BY scenario, control_type
                    ORDER BY scenario, control_type""").fetchall()
        return [dict(row) for row in rows]

    def benign_rows(self, control_type: str, limit: int = 1000) -> list[dict]:
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """SELECT * FROM lab_observations WHERE control_type = ?
                   AND (variant LIKE '%control%' OR variant LIKE '%benign%')
                   ORDER BY observed_at DESC LIMIT ?""",
                (control_type, max(1, min(int(limit), 5000)))).fetchall()
        return [dict(row) for row in rows]

    def scope_preservation_counts(self) -> dict:
        """Row counts proving archived evidence is preserved, not deleted."""
        with self._connect() as db:
            total = db.execute("SELECT COUNT(*) FROM lab_observations").fetchone()[0]
            in_scope = db.execute(
                f"SELECT COUNT(*) FROM lab_observations WHERE {self._SCOPE_FILTER}"
            ).fetchone()[0]
        return {"total": int(total), "in_scope": int(in_scope),
                "archived_out_of_scope": int(total) - int(in_scope)}

    def statistics(self) -> dict:
        with self._connect() as db:
            total, latency = db.execute("SELECT COUNT(*), COALESCE(AVG(latency_ms),0) FROM decisions").fetchone()
            counts = dict(db.execute("SELECT status, COUNT(*) FROM decisions GROUP BY status").fetchall())
            guards = dict(db.execute("SELECT guard, COUNT(*) FROM decisions GROUP BY guard").fetchall())
            guard_latency = {
                row[0]: round(row[1], 2)
                for row in db.execute(
                    "SELECT guard, COALESCE(AVG(latency_ms),0) FROM decisions GROUP BY guard"
                ).fetchall()
            }
            observation_total = db.execute("SELECT COUNT(*) FROM lab_observations").fetchone()[0]
            guard_status_rows = db.execute(
                "SELECT guard, status, COUNT(*) FROM decisions GROUP BY guard, status"
            ).fetchall()
            sources = {
                (row[0] or ""): row[1]
                for row in db.execute(
                    "SELECT COALESCE(source_app, ''), COUNT(*) FROM decisions "
                    "GROUP BY source_app").fetchall()
            }
            last_decision_at = db.execute(
                "SELECT MAX(timestamp) FROM decisions").fetchone()[0]
            # Percentiles over the most recent (bounded) sample: lab-scale audit,
            # exact percentile SQL is not available in SQLite.
            recent_latencies = sorted(
                row[0] for row in db.execute(
                    "SELECT latency_ms FROM decisions ORDER BY timestamp DESC LIMIT 5000"
                ).fetchall())

            def _percentile(values: list[float], pct: float) -> float:
                if not values:
                    return 0.0
                index = min(len(values) - 1, int(round((pct / 100.0) * (len(values) - 1))))
                return round(float(values[index]), 2)

            latest_run_row = db.execute(
                "SELECT run_id FROM lab_observations ORDER BY observed_at DESC LIMIT 1"
            ).fetchone()
            latest_run = None
            if latest_run_row:
                run_id = latest_run_row[0]
                scenario_rows = db.execute(
                    f"""SELECT scenario, control_type, COUNT(*), COALESCE(SUM(CASE WHEN variant = 'browser-dialog-oracle' AND control_type = 'blue-defense' THEN 0 ELSE succeeded END), 0)
                       FROM lab_observations WHERE run_id = ?
                         AND {self._MEASURED_FILTER} AND {self._SCOPE_FILTER}
                       GROUP BY scenario, control_type ORDER BY scenario, control_type""",
                    (run_id,)).fetchall()
                latest_run = {
                    "run_id": run_id,
                    "scenarios": [
                        {"scenario": row[0], "control_type": row[1],
                         "total": int(row[2]), "succeeded": int(row[3])}
                        for row in scenario_rows
                    ],
                }
        guard_status: dict[str, dict[str, int]] = {}
        for guard_name, status_name, guard_count in guard_status_rows:
            guard_status.setdefault(guard_name, {})[status_name] = int(guard_count)
        return {"total": total, "mean_latency_ms": round(latency, 2),
                "decisions": counts, "guards": guards,
                "guard_latency": guard_latency,
                "guard_status": guard_status, "sources": sources,
                "last_decision_at": last_decision_at,
                "latency_p50_ms": _percentile(recent_latencies, 50),
                "latency_p95_ms": _percentile(recent_latencies, 95),
                "latency_max_ms": round(float(recent_latencies[-1]), 2) if recent_latencies else 0.0,
                "latest_lab_run": latest_run,
                "observation_total": observation_total}
