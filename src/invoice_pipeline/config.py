import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class ConfigError(Exception):
    """Raised when the configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    """Application settings read from the environment."""

    anthropic_api_key: str = field(repr=False)
    data_dir: Path
    log_level: str

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"


def load_settings() -> Settings:
    """Load and validate settings from the environment."""
    load_dotenv(find_dotenv(usecwd=True))

    api_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        raise ConfigError("ANTHROPIC_API_KEY is missing or empty")

    data_dir = Path((os.getenv("DATA_DIR") or "").strip() or "data")

    log_level = (os.getenv("LOG_LEVEL") or "").strip().upper() or "INFO"
    if log_level not in LOG_LEVELS:
        raise ConfigError(
            f"LOG_LEVEL={log_level!r} is invalid; "
            f"allowed values: {', '.join(sorted(LOG_LEVELS))}"
        )

    return Settings(anthropic_api_key=api_key, data_dir=data_dir, log_level=log_level)
