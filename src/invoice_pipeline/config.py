import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
DEFAULT_EXTRACTION_MODEL = "claude-haiku-5-5"


class ConfigError(Exception):
    """Raised when the configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    """Application settings read from the environment."""

    anthropic_api_key: str = field(repr=False)
    database_url: str = field(repr=False)
    data_dir: Path
    log_level: str
    extraction_model: str

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"


def load_settings() -> Settings:
    """Load and validate settings from the environment."""
    load_dotenv(find_dotenv(usecwd=True))

    api_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        raise ConfigError("ANTHROPIC_API_KEY is missing or empty")

    database_url = load_database_url()

    data_dir = Path((os.getenv("DATA_DIR") or "").strip() or "data")

    log_level = (os.getenv("LOG_LEVEL") or "").strip().upper() or "INFO"
    if log_level not in LOG_LEVELS:
        raise ConfigError(
            f"LOG_LEVEL={log_level!r} is invalid; "
            f"allowed values: {', '.join(sorted(LOG_LEVELS))}"
        )

    extraction_model = (
        os.getenv("EXTRACTION_MODEL") or ""
    ).strip() or DEFAULT_EXTRACTION_MODEL

    return Settings(
        anthropic_api_key=api_key,
        database_url=database_url,
        data_dir=data_dir,
        log_level=log_level,
        extraction_model=extraction_model,
    )


_URL_SCHEMES = ("postgresql://", "postgres://")


def load_database_url() -> str:
    """Load and validate DATABASE_URL (plain libpq form)."""
    load_dotenv(find_dotenv(usecwd=True))

    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url:
        raise ConfigError("DATABASE_URL is missing or empty")
    if not url.startswith(_URL_SCHEMES):
        raise ConfigError("DATABASE_URL must start with postgresql:// or postgres://")
    return url


def sqlalchemy_url(url: str) -> str:
    """Swap the URL scheme for the SQLAlchemy psycopg 3 driver scheme."""
    for scheme in _URL_SCHEMES:
        if url.startswith(scheme):
            return "postgresql+psycopg://" + url[len(scheme) :]
    raise ConfigError("Database URL has an unexpected scheme")
