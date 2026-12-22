from pathlib import Path

import pytest

from invoice_pipeline.config import (
    DEFAULT_EXTRACTION_MODEL,
    ConfigError,
    load_database_url,
    load_settings,
    sqlalchemy_url,
)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """Run in an empty temp dir with no config variables set."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")  # never load a real .env
    for name in (
        "ANTHROPIC_API_KEY",
        "DATA_DIR",
        "LOG_LEVEL",
        "EXTRACTION_MODEL",
        "DATABASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")


@pytest.fixture
def database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")


def test_missing_api_key_raises():
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        load_settings()


def test_blank_api_key_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        load_settings()


def test_defaults_when_only_required_vars_are_set(api_key, database_url):
    settings = load_settings()
    assert settings.data_dir == Path("data")
    assert settings.log_level == "INFO"
    assert settings.extraction_model == DEFAULT_EXTRACTION_MODEL


def test_blank_values_fall_back_to_defaults(api_key, monkeypatch, database_url):
    monkeypatch.setenv("DATA_DIR", "  ")
    monkeypatch.setenv("LOG_LEVEL", "  ")
    monkeypatch.setenv("EXTRACTION_MODEL", "  ")
    settings = load_settings()
    assert settings.data_dir == Path("data")
    assert settings.log_level == "INFO"
    assert settings.extraction_model == DEFAULT_EXTRACTION_MODEL


def test_extraction_model_is_read_and_stripped(api_key, monkeypatch, database_url):
    monkeypatch.setenv("EXTRACTION_MODEL", "  claude-sonnet-5-5  ")
    assert load_settings().extraction_model == "claude-sonnet-5-5"


def test_log_level_is_uppercased(api_key, monkeypatch, database_url):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    assert load_settings().log_level == "DEBUG"


def test_invalid_log_level_raises(api_key, monkeypatch, database_url):
    monkeypatch.setenv("LOG_LEVEL", "VERBOSE")
    with pytest.raises(ConfigError, match="LOG_LEVEL"):
        load_settings()


def test_raw_dir_is_inside_data_dir(api_key, monkeypatch, database_url):
    monkeypatch.setenv("DATA_DIR", "/some/path")
    assert load_settings().raw_dir == Path("/some/path/raw")


def test_api_key_is_not_in_repr(api_key, database_url):
    assert "test-key" not in repr(load_settings())


def test_missing_database_url_raises_in_load_settings(api_key):
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        load_settings()


def test_database_url_is_read_into_settings(api_key, database_url):
    assert load_settings().database_url == "postgresql://u:p@localhost/db"


def test_database_url_is_not_in_repr(api_key, database_url):
    assert "u:p@localhost" not in repr(load_settings())


@pytest.mark.parametrize("scheme", ["postgresql", "postgres"])
def test_database_url_is_returned_unchanged_and_stripped(monkeypatch, scheme):
    url = f"{scheme}://u:p@127.0.0.1:5434/db"
    monkeypatch.setenv("DATABASE_URL", f"  {url}  ")
    assert load_database_url() == url


@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_or_blank_database_url_raises(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        load_database_url()


def test_wrong_scheme_database_url_raises_without_leaking_it(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "mysql://user:s3cret@host/db")
    with pytest.raises(ConfigError, match="DATABASE_URL") as exc:
        load_database_url()
    assert "s3cret" not in str(exc.value)
    assert "mysql://" not in str(exc.value)


def test_sqlalchemy_url_rejects_unexpected_scheme_without_leaking_it():
    with pytest.raises(ConfigError) as exc:
        sqlalchemy_url("mysql://user:s3cret@host/db")
    assert "s3cret" not in str(exc.value)


@pytest.mark.parametrize("scheme", ["postgresql", "postgres"])
def test_sqlalchemy_url_replaces_only_the_scheme(scheme):
    url = f"{scheme}://u:postgres://@h:5434/db"
    assert sqlalchemy_url(url) == "postgresql+psycopg://u:postgres://@h:5434/db"
