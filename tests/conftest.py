import os
from pathlib import Path
from urllib.parse import urlparse

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values, find_dotenv

ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def _resolve_test_url() -> str:
    # An env var that is present (even empty) wins over .env
    if "TEST_DATABASE_URL" in os.environ:
        value = os.environ["TEST_DATABASE_URL"]
    else:
        value = dotenv_values(find_dotenv(usecwd=True)).get("TEST_DATABASE_URL")
    return (value or "").strip()


@pytest.fixture(scope="session")
def migrated_test_db_url() -> str:
    url = _resolve_test_url()
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    if not urlparse(url).path.endswith("_test"):
        pytest.fail(
            "TEST_DATABASE_URL must point to a database whose name ends in '_test'"
        )
    try:
        probe = psycopg.connect(url, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip(
            "test database not reachable or not created "
            "(is Docker running?)"
        )
    try:
        db_name = probe.execute("SELECT current_database()").fetchone()[0]
    finally:
        probe.close()
    if not db_name.endswith("_test"):
        pytest.fail(
            "TEST_DATABASE_URL must point to a database whose name ends in '_test'"
        )

    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["configure_logger"] = False
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", url)
        mp.setenv("PYTHON_DOTENV_DISABLED", "1")
        command.upgrade(cfg, "head")
    return url


@pytest.fixture
def db_conn(migrated_test_db_url):
    """Connection to the test DB; everything is rolled back after the test."""
    conn = psycopg.connect(migrated_test_db_url)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()
