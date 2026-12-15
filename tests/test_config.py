from pathlib import Path

import pytest

from invoice_pipeline.config import (
    DEFAULT_EXTRACTION_MODEL,
    ConfigError,
    load_settings,
)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """Run in an empty temp dir with no config variables set."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")  # never load a real .env
    for name in ("ANTHROPIC_API_KEY", "DATA_DIR", "LOG_LEVEL", "EXTRACTION_MODEL"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


def test_missing_api_key_raises():
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        load_settings()


def test_blank_api_key_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        load_settings()


def test_defaults_when_only_api_key_is_set(api_key):
    settings = load_settings()
    assert settings.data_dir == Path("data")
    assert settings.log_level == "INFO"
    assert settings.extraction_model == DEFAULT_EXTRACTION_MODEL


def test_blank_values_fall_back_to_defaults(api_key, monkeypatch):
    monkeypatch.setenv("DATA_DIR", "  ")
    monkeypatch.setenv("LOG_LEVEL", "  ")
    monkeypatch.setenv("EXTRACTION_MODEL", "  ")
    settings = load_settings()
    assert settings.data_dir == Path("data")
    assert settings.log_level == "INFO"
    assert settings.extraction_model == DEFAULT_EXTRACTION_MODEL


def test_extraction_model_is_read_and_stripped(api_key, monkeypatch):
    monkeypatch.setenv("EXTRACTION_MODEL", "  claude-sonnet-5-5  ")
    assert load_settings().extraction_model == "claude-sonnet-5-5"


def test_log_level_is_uppercased(api_key, monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    assert load_settings().log_level == "DEBUG"


def test_invalid_log_level_raises(api_key, monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "VERBOSE")
    with pytest.raises(ConfigError, match="LOG_LEVEL"):
        load_settings()


def test_raw_dir_is_inside_data_dir(api_key, monkeypatch):
    monkeypatch.setenv("DATA_DIR", "/some/path")
    assert load_settings().raw_dir == Path("/some/path/raw")


def test_output_dir_is_inside_data_dir(api_key, monkeypatch):
    monkeypatch.setenv("DATA_DIR", "/some/path")
    assert load_settings().output_dir == Path("/some/path/output")


def test_api_key_is_not_in_repr(api_key):
    assert "test-key" not in repr(load_settings())
