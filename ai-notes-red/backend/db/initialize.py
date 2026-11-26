"""Create the AI Notes schema and optional demonstration data."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from backend.config import PROJECT_ROOT
from backend.db.connection import open_database_connection

DATABASE_DIRECTORY = PROJECT_ROOT / "database"
SCHEMA_PATH = DATABASE_DIRECTORY / "schema.sql"
SEED_PATH = DATABASE_DIRECTORY / "seed.sql"


@dataclass(frozen=True, slots=True)
class InitializationResult:
    """Summary of a successful database initialization."""

    applied_files: tuple[str, ...]
    note_count: int


def _read_sql(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Unable to read database script: {path}") from exc


def initialize_database(*, include_seed: bool = True) -> InitializationResult:
    """Apply the idempotent schema and, optionally, demonstration notes."""

    scripts = [SCHEMA_PATH]
    if include_seed:
        scripts.append(SEED_PATH)

    with open_database_connection() as connection:
        for script in scripts:
            connection.execute(_read_sql(script))

        count_row = connection.execute("SELECT COUNT(*) FROM notes").fetchone()

    if count_row is None:
        raise RuntimeError("PostgreSQL did not return the notes count.")

    return InitializationResult(
        applied_files=tuple(script.name for script in scripts),
        note_count=int(count_row[0]),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-seed",
        action="store_true",
        help="create or update the schema without demonstration notes",
    )
    arguments = parser.parse_args()

    result = initialize_database(include_seed=not arguments.skip_seed)
    files = ", ".join(result.applied_files)
    print(f"Database initialized with {result.note_count} notes ({files}).")


if __name__ == "__main__":
    main()
