import httpx2
import psycopg
import pytest
from anthropic import AuthenticationError, PermissionDeniedError

from invoice_pipeline import cli

URL = "postgresql://u:p@localhost/db"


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
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))


class FakeAnthropic:
    def __init__(self, api_key):
        self.api_key = api_key


class FakeConnection:
    exited = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.exited = True
        return False


@pytest.fixture
def connections():
    return []


@pytest.fixture
def connects(monkeypatch, connections):
    recorded = []

    def connect(*args, **kwargs):
        recorded.append((args, kwargs))
        conn = FakeConnection()
        connections.append(conn)
        return conn

    monkeypatch.setattr(cli.psycopg, "connect", connect)
    return recorded


@pytest.fixture
def calls(monkeypatch, connects):
    recorded = []
    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli, "run", lambda *args: recorded.append(args))
    return recorded


def test_main_runs_pipeline_with_settings_and_client(configured, calls, tmp_path):
    cli.main()
    [(settings, client, conn)] = calls
    assert isinstance(conn, FakeConnection)
    assert conn.exited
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


def test_file_not_found_exits_with_clean_error(configured, connects, monkeypatch):
    def fail(*args):
        raise FileNotFoundError("Raw folder not found: data/raw")

    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli, "run", fail)
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == "Error: Raw folder not found: data/raw"


def test_unexpected_error_propagates(configured, connects, monkeypatch):
    def fail(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli, "run", fail)
    with pytest.raises(RuntimeError, match="boom"):
        cli.main()


def test_connects_with_database_url_in_autocommit_and_passes_connection(
    configured, calls, connects, connections
):
    cli.main()
    assert connects == [((URL,), {"autocommit": True, "connect_timeout": 10})]
    assert calls[0][2] is connections[0]


def test_connection_failure_exits_with_clean_error_without_details(
    configured, monkeypatch
):
    ran = []

    def connect(*args, **kwargs):
        raise psycopg.OperationalError("secret-host unreachable, password p")

    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli.psycopg, "connect", connect)
    monkeypatch.setattr(cli, "run", lambda *args: ran.append(args))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == "Error: could not connect to the database"
    for secret in (URL, "u:p@", "secret-host", "password p"):
        assert secret not in exc.value.code
    assert ran == []


def test_database_error_during_run_exits_with_class_name_only(
    configured, connects, connections, monkeypatch
):
    def fail(*args):
        raise psycopg.errors.UndefinedTable("secret text")

    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli, "run", fail)
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == "Error: database error (UndefinedTable)"
    assert "secret text" not in exc.value.code
    assert connections[0].exited


@pytest.mark.parametrize(
    ("cls", "status", "message"),
    [
        (AuthenticationError, 401, "Error: Anthropic API key rejected (401)"),
        (PermissionDeniedError, 403, "Error: Anthropic API permission denied (403)"),
    ],
)
def test_anthropic_auth_errors_exit_with_clean_error(
    configured, connects, monkeypatch, cls, status, message
):
    request = httpx2.Request("POST", "https://example.invalid/v1/messages")

    def fail(*args):
        raise cls(
            "secret body",
            response=httpx2.Response(status, request=request),
            body=None,
        )

    monkeypatch.setattr(cli, "Anthropic", FakeAnthropic)
    monkeypatch.setattr(cli, "run", fail)
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == message
