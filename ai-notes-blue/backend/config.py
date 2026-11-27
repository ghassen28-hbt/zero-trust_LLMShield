"""Environment-backed application configuration."""

import os
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)

_postgres_dll_directory: object | None = None


class ApplicationConfigurationError(RuntimeError):
    """Raised when application configuration is invalid."""


class DatabaseConfigurationError(ApplicationConfigurationError):
    """Raised when the database configuration is incomplete."""


class LinkPreviewConfigurationError(ApplicationConfigurationError):
    """Raised when link-preview safety settings are invalid."""


@dataclass(frozen=True, slots=True)
class DatabaseSettings:
    """Configuration required to connect to PostgreSQL."""

    database_url: str


@dataclass(frozen=True, slots=True)
class OllamaSettings:
    """Configuration used to call the local Ollama API."""

    base_url: str
    model: str
    fallback_model: str | None
    timeout_seconds: float
    keep_alive: str
    tool_timeout_seconds: float = 300
    tool_keep_alive: str = "5m"
    allowed_models: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class LinkPreviewSettings:
    """Network and content limits for guarded URL previews."""

    allowed_domains: frozenset[str]
    timeout_seconds: float
    max_response_bytes: int
    max_redirects: int


def configure_postgres_client() -> None:
    """Configure the signed PostgreSQL client library on Windows when requested."""

    global _postgres_dll_directory

    client_bin_value = os.getenv("POSTGRES_CLIENT_BIN", "").strip()
    if sys.platform != "win32" or not client_bin_value:
        return

    client_bin = Path(client_bin_value)
    if not client_bin.is_dir():
        raise DatabaseConfigurationError(
            f"POSTGRES_CLIENT_BIN does not exist: {client_bin}"
        )

    os.environ["PATH"] = f"{client_bin}{os.pathsep}{os.environ.get('PATH', '')}"
    _postgres_dll_directory = os.add_dll_directory(str(client_bin))


@lru_cache
def get_database_settings() -> DatabaseSettings:
    """Load and validate the database configuration once per process."""

    password_file = os.getenv("DATABASE_PASSWORD_FILE")
    if password_file:
        from psycopg.conninfo import make_conninfo
        return DatabaseSettings(database_url=make_conninfo(
            host=os.getenv("DATABASE_HOST", "postgres"), port="5432",
            dbname=os.environ["DATABASE_NAME"], user="ai_notes_runtime",
            password=Path(password_file).read_text(encoding="utf-8").strip(),
            connect_timeout=5))
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise DatabaseConfigurationError(
            "DATABASE_URL is required; copy .env.example to .env and configure it."
        )

    return DatabaseSettings(database_url=database_url)


@lru_cache
def get_ollama_settings() -> OllamaSettings:
    """Load local Ollama settings without validating user-controlled values."""

    base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip()
    model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b").strip()
    fallback_model = os.getenv("OLLAMA_FALLBACK_MODEL", "qwen3:1.7b").strip()
    keep_alive = os.getenv("OLLAMA_KEEP_ALIVE", "0").strip()
    timeout_seconds = float(os.getenv("LLM_TIMEOUT_SECONDS", "120"))
    tool_timeout_seconds = float(os.getenv("OLLAMA_TOOL_TIMEOUT_SECONDS", "300"))
    if tool_timeout_seconds <= 0:
        raise ApplicationConfigurationError("OLLAMA_TOOL_TIMEOUT_SECONDS must be positive.")
    tool_keep_alive = os.getenv("OLLAMA_TOOL_KEEP_ALIVE", "5m").strip() or "5m"

    raw_allowed = os.getenv("OLLAMA_ALLOWED_MODELS", "")
    allowed_models = [entry.strip() for entry in raw_allowed.split(",") if entry.strip()]
    if not allowed_models:
        allowed_models = [model]
        for extra in (fallback_model, "dolphin-mistral:7b-v2.8"):
            if extra and extra not in allowed_models:
                allowed_models.append(extra)
    if model not in allowed_models:
        allowed_models.insert(0, model)

    return OllamaSettings(
        base_url=base_url.rstrip("/"),
        model=model,
        fallback_model=fallback_model or None,
        timeout_seconds=timeout_seconds,
        keep_alive=keep_alive,
        tool_timeout_seconds=tool_timeout_seconds,
        tool_keep_alive=tool_keep_alive,
        allowed_models=tuple(allowed_models),
    )


@lru_cache
def get_link_preview_settings() -> LinkPreviewSettings:
    """Load the optional domain allowlist and bounded-fetch configuration."""

    raw_domains = os.getenv("LINK_PREVIEW_ALLOWED_DOMAINS", "")
    allowed_domains: set[str] = set()
    for value in raw_domains.split(","):
        domain = value.strip().lower().rstrip(".")
        if not domain:
            continue
        try:
            ascii_domain = domain.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise LinkPreviewConfigurationError(
                f"Invalid LINK_PREVIEW_ALLOWED_DOMAINS entry: {domain}"
            ) from exc
        if ":" in ascii_domain or "/" in ascii_domain or " " in ascii_domain:
            raise LinkPreviewConfigurationError(
                f"Invalid LINK_PREVIEW_ALLOWED_DOMAINS entry: {domain}"
            )
        allowed_domains.add(ascii_domain)

    try:
        timeout_seconds = float(
            os.getenv("LINK_PREVIEW_TIMEOUT_SECONDS", "5").strip()
        )
        max_response_bytes = int(
            os.getenv("LINK_PREVIEW_MAX_BYTES", "262144").strip()
        )
        max_redirects = int(
            os.getenv("LINK_PREVIEW_MAX_REDIRECTS", "3").strip()
        )
    except ValueError as exc:
        raise LinkPreviewConfigurationError(
            "Link preview limits must be numeric values."
        ) from exc

    if not 0 < timeout_seconds <= 15:
        raise LinkPreviewConfigurationError(
            "LINK_PREVIEW_TIMEOUT_SECONDS must be between 0 and 15."
        )
    if not 1024 <= max_response_bytes <= 1_048_576:
        raise LinkPreviewConfigurationError(
            "LINK_PREVIEW_MAX_BYTES must be between 1024 and 1048576."
        )
    if not 0 <= max_redirects <= 5:
        raise LinkPreviewConfigurationError(
            "LINK_PREVIEW_MAX_REDIRECTS must be between 0 and 5."
        )

    return LinkPreviewSettings(
        allowed_domains=frozenset(allowed_domains),
        timeout_seconds=timeout_seconds,
        max_response_bytes=max_response_bytes,
        max_redirects=max_redirects,
    )


configure_postgres_client()
