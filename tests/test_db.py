import psycopg
import pytest

from invoice_pipeline import db
from invoice_pipeline.extraction import Extraction
from invoice_pipeline.schema import Charge, ExtractionResult, Invoice

HASH = "h1"


def make_extraction():
    invoice = Invoice(
        currency="CAD",
        vendor_name="Acme",
        ship_to_address=None,
        invoice_number="1",
        invoice_date=None,
        order_date=None,
        page_numbers=[1],
        page_count=1,
        line_items=[],
        subtotal=None,
        charges=[Charge(type="tax", description=None, amount="1.50")],
        total="1.50",
    )
    return Extraction(
        result=ExtractionResult(invoices=[invoice]),
        model="test-model",
        input_tokens=10,
        output_tokens=20,
    )


def record_extracted(conn, file_name, extraction, version="0.2.0"):
    run_id = db.start_run(conn, "0.2.0")
    db.record_extracted(conn, HASH, file_name, extraction, version, run_id, 1.5)
    return run_id


def file_row(conn, column):
    return conn.execute(
        f"SELECT {column} FROM raw.files WHERE file_hash = %s", (HASH,)
    ).fetchone()[0]


def test_get_file_returns_none_for_unknown_hash(db_conn):
    assert db.get_file(db_conn, "unknown") is None


def test_record_failed_twice_increments_attempts_and_updates_error(db_conn):
    db.record_failed(db_conn, HASH, "a.pdf", "api_error", "first")
    first = db.get_file(db_conn, HASH)
    db.record_failed(db_conn, HASH, "a.pdf", "invalid_output", "second")
    second = db.get_file(db_conn, HASH)

    assert first == db.FileRecord("failed", 1, "api_error")
    assert second == db.FileRecord("failed", 2, "invalid_output")
    assert file_row(db_conn, "error_detail") == "second"


def test_record_extracted_after_failure_clears_errors_and_stores_extraction(db_conn):
    db.record_failed(db_conn, HASH, "a.pdf", "api_error", "boom")
    extraction = make_extraction()
    run_id = record_extracted(db_conn, "a.pdf", extraction)

    assert db.get_file(db_conn, HASH) == db.FileRecord("extracted", 2, None)
    assert file_row(db_conn, "error_detail") is None
    rows = db_conn.execute(
        "SELECT model, pipeline_version, input_tokens, output_tokens, data, "
        "run_id, duration_seconds FROM raw.extractions WHERE file_hash = %s",
        (HASH,),
    ).fetchall()
    assert len(rows) == 1
    model, version, tokens_in, tokens_out, data, stored_run, duration = rows[0]
    assert (stored_run, duration) == (run_id, 1.5)
    assert (model, version, tokens_in, tokens_out) == ("test-model", "0.2.0", 10, 20)
    assert data == extraction.result.model_dump(mode="json")
    assert data["invoices"][0]["total"] == "1.50"
    assert data["invoices"][0]["charges"][0]["amount"] == "1.50"


def test_record_extracted_on_new_hash_starts_at_one_attempt(db_conn):
    record_extracted(db_conn, "a.pdf", make_extraction())
    assert db.get_file(db_conn, HASH) == db.FileRecord("extracted", 1, None)


def test_first_seen_at_is_kept_and_file_name_is_updated_on_later_attempts(db_conn):
    db.record_failed(db_conn, HASH, "old.pdf", "api_error", None)
    db_conn.execute(
        "UPDATE raw.files SET first_seen_at = '2000-01-01', "
        "last_attempt_at = '2000-01-01' WHERE file_hash = %s",
        (HASH,),
    )
    record_extracted(db_conn, "new.pdf", make_extraction())

    assert file_row(db_conn, "first_seen_at").year == 2000
    assert file_row(db_conn, "last_attempt_at").year > 2000
    assert file_row(db_conn, "file_name") == "new.pdf"


def test_record_extracted_rolls_back_file_upsert_if_extraction_insert_fails(db_conn):
    db.record_failed(db_conn, HASH, "a.pdf", "api_error", "x")
    with pytest.raises(psycopg.errors.NotNullViolation):
        record_extracted(db_conn, "a.pdf", make_extraction(), None)

    assert db.get_file(db_conn, HASH) == db.FileRecord("failed", 1, "api_error")
    count = db_conn.execute("SELECT count(*) FROM raw.extractions").fetchone()[0]
    assert count == 0


def test_record_unsupported_sets_status_zero_attempts_and_detail(db_conn):
    db.record_unsupported(db_conn, HASH, "a.gif", "extension .gif")

    assert db.get_file(db_conn, HASH) == db.FileRecord("unsupported", 0, "unsupported")
    assert file_row(db_conn, "error_detail") == "extension .gif"


def run_row(conn, run_id):
    return conn.execute(
        "SELECT status, error_type, pipeline_version, extracted, skipped, "
        "unsupported, failed, finished_at IS NULL FROM raw.pipeline_runs "
        "WHERE run_id = %s",
        (run_id,),
    ).fetchone()


def test_start_run_creates_a_running_row_with_zero_counters(db_conn):
    run_id = db.start_run(db_conn, "0.2.0")
    assert run_row(db_conn, run_id) == ("running", None, "0.2.0", 0, 0, 0, 0, True)


def test_finish_run_sets_status_error_type_and_counters(db_conn):
    run_id = db.start_run(db_conn, "0.2.0")
    db.finish_run(
        db_conn,
        run_id,
        "failed",
        "RuntimeError",
        extracted=1,
        skipped=2,
        unsupported=3,
        failed=4,
    )
    assert run_row(db_conn, run_id) == (
        "failed",
        "RuntimeError",
        "0.2.0",
        1,
        2,
        3,
        4,
        False,
    )
