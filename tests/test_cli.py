import pytest

from invoice_pipeline import cli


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


@pytest.fixture(autouse=True)
def log_levels(monkeypatch):
    """Record setup_logging calls so tests never touch the real root logger."""
    recorded = []
    monkeypatch.setattr(cli, "setup_logging", recorded.append)
    return recorded


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))


class FakeAnthropic:
    def __init__(self, api_key):
        self.api_key = api_key


@pytest.fixture
def calls(monkeypatch):
    recorded = []
    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli, "run", lambda *args: recorded.append(args))
    return recorded


def test_main_runs_pipeline_with_settings_and_client(configured, calls, tmp_path):
    cli.main()
    [(settings, client)] = calls
    assert isinstance(client, FakeAnthropic)
    assert client.api_key == "test-key"
    assert settings.data_dir == tmp_path
    assert settings.extraction_model == "claude-haiku-5-5"


def test_main_passes_log_level_to_setup_logging(
    configured, calls, log_levels, monkeypatch
):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    cli.main()
    assert log_levels == ["DEBUG"]


def test_invalid_log_level_exits_with_clean_error(
    configured, calls, log_levels, monkeypatch
):
    monkeypatch.setenv("LOG_LEVEL", "loud")
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert str(exc.value.code).startswith("Error:")
    assert "LOG_LEVEL" in str(exc.value.code)
    assert calls == []
    assert log_levels == []


def test_missing_api_key_exits_with_clean_error(calls):
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert str(exc.value.code).startswith("Error:")
    assert "ANTHROPIC_API_KEY" in str(exc.value.code)
    assert calls == []


def test_file_not_found_exits_with_clean_error(configured, monkeypatch):
    def fail(*args):
        raise FileNotFoundError("Raw folder not found: data/raw")

    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli, "run", fail)
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == "Error: Raw folder not found: data/raw"


def test_unexpected_error_propagates(configured, monkeypatch):
    def fail(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli, "run", fail)
    with pytest.raises(RuntimeError, match="boom"):
        cli.main()
