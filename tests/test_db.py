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
    db.record_extracted(db_conn, HASH, "a.pdf", extraction, "0.2.0")

    assert db.get_file(db_conn, HASH) == db.FileRecord("extracted", 2, None)
    assert file_row(db_conn, "error_detail") is None
    rows = db_conn.execute(
        "SELECT model, pipeline_version, input_tokens, output_tokens, data "
        "FROM raw.extractions WHERE file_hash = %s",
        (HASH,),
    ).fetchall()
    assert len(rows) == 1
    model, version, tokens_in, tokens_out, data = rows[0]
    assert (model, version, tokens_in, tokens_out) == ("test-model", "0.2.0", 10, 20)
    assert data == extraction.result.model_dump(mode="json")
    assert data["invoices"][0]["total"] == "1.50"
    assert data["invoices"][0]["charges"][0]["amount"] == "1.50"


def test_record_extracted_on_new_hash_starts_at_one_attempt(db_conn):
    db.record_extracted(db_conn, HASH, "a.pdf", make_extraction(), "0.2.0")
    assert db.get_file(db_conn, HASH) == db.FileRecord("extracted", 1, None)


def test_first_seen_at_is_kept_and_file_name_is_updated_on_later_attempts(db_conn):
    db.record_failed(db_conn, HASH, "old.pdf", "api_error", None)
    db_conn.execute(
        "UPDATE raw.files SET first_seen_at = '2000-01-01', "
        "last_attempt_at = '2000-01-01' WHERE file_hash = %s",
        (HASH,),
    )
    db.record_extracted(db_conn, HASH, "new.pdf", make_extraction(), "0.2.0")

    assert file_row(db_conn, "first_seen_at").year == 2000
    assert file_row(db_conn, "last_attempt_at").year > 2000
    assert file_row(db_conn, "file_name") == "new.pdf"


def test_record_extracted_rolls_back_file_upsert_if_extraction_insert_fails(db_conn):
    db.record_failed(db_conn, HASH, "a.pdf", "api_error", "x")
    with pytest.raises(psycopg.errors.NotNullViolation):
        db.record_extracted(db_conn, HASH, "a.pdf", make_extraction(), None)

    assert db.get_file(db_conn, HASH) == db.FileRecord("failed", 1, "api_error")
    count = db_conn.execute("SELECT count(*) FROM raw.extractions").fetchone()[0]
    assert count == 0


def test_record_unsupported_sets_status_zero_attempts_and_detail(db_conn):
    db.record_unsupported(db_conn, HASH, "a.gif", "extension .gif")

    assert db.get_file(db_conn, HASH) == db.FileRecord("unsupported", 0, "unsupported")
    assert file_row(db_conn, "error_detail") == "extension .gif"
