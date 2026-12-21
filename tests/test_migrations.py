import psycopg
import pytest

INSERT_FILE = """
    INSERT INTO raw.files (
        file_hash, file_name, status, error_detail,
        attempts, first_seen_at, last_attempt_at
    ) VALUES ('h1', 'a.pdf', %s, 'detail', 1, now(), now())
"""


@pytest.mark.parametrize("table", ["raw.files", "raw.extractions"])
def test_raw_tables_exist_after_migrations(db_conn, table):
    row = db_conn.execute("SELECT to_regclass(%s)", (table,)).fetchone()
    assert row[0] is not None


@pytest.mark.parametrize("status", ["extracted", "failed", "unsupported"])
def test_files_accepts_valid_status(db_conn, status):
    db_conn.execute(INSERT_FILE, (status,))
    row = db_conn.execute(
        "SELECT status FROM raw.files WHERE file_hash = 'h1'"
    ).fetchone()
    assert row[0] == status


def test_files_rejects_invented_status(db_conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        db_conn.execute(INSERT_FILE, ("pending",))
