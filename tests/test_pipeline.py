import base64
import logging
import re
from dataclasses import replace
from types import SimpleNamespace

import httpx2
import psycopg
import pytest
from anthropic import (
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    PermissionDeniedError,
)

from invoice_pipeline import db
from invoice_pipeline.config import Settings
from invoice_pipeline.extraction import ExtractionError
from invoice_pipeline.pipeline import PIPELINE_VERSION, run
from invoice_pipeline.schema import ExtractionResult, Invoice


class StubStream:
    def __init__(self, message=None, error=None):
        self._message = message
        self._error = error

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        if self._error:
            raise self._error
        return self._message


class StubClient:
    """Fails for files whose content is a key in `errors`; counts calls."""

    def __init__(self, errors=None, result=None):
        self.errors = errors or {}
        self.result = result or ExtractionResult(invoices=[])
        self.calls = 0
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, **kwargs):
        self.calls += 1
        data = kwargs["messages"][0]["content"][0]["source"]["data"]
        error = self.errors.get(base64.b64decode(data))
        message = SimpleNamespace(
            stop_reason="end_turn",
            model="test-model",
            usage=SimpleNamespace(input_tokens=10, output_tokens=20),
            parsed_output=self.result,
        )
        return StubStream(message, error)


REQUEST = httpx2.Request("POST", "https://example.invalid/v1/messages")


def status_error(cls, status):
    return cls(
        "secret body", response=httpx2.Response(status, request=REQUEST), body=None
    )


@pytest.fixture
def settings(tmp_path):
    return Settings(
        anthropic_api_key="test-key",
        database_url="postgresql://u:p@localhost/db",
        data_dir=tmp_path,
        log_level="INFO",
        extraction_model="test-model",
    )


@pytest.fixture
def raw(settings):
    settings.raw_dir.mkdir()
    return settings.raw_dir


def file_rows(conn):
    return conn.execute(
        "SELECT file_name, status, error_type, error_detail, attempts "
        "FROM raw.files ORDER BY file_name"
    ).fetchall()


def fake_clock(monkeypatch, *ticks):
    values = iter(ticks)
    monkeypatch.setattr(
        "invoice_pipeline.pipeline.time",
        SimpleNamespace(perf_counter=lambda: next(values)),
    )


def secret_result():
    invoice = Invoice(
        currency="CAD",
        vendor_name="SECRET VENDOR",
        ship_to_address=None,
        invoice_number=None,
        invoice_date=None,
        order_date=None,
        page_numbers=[1, 2],
        page_count=None,
        line_items=[],
        subtotal=None,
        charges=[],
        total=None,
    )
    return ExtractionResult(invoices=[invoice])


def test_extracts_supported_files_into_db(settings, raw, db_conn):
    (raw / "a.pdf").write_bytes(b"a")
    (raw / "b.PNG").write_bytes(b"b")
    summary = run(settings, StubClient(), db_conn)
    assert summary.extracted == 2
    assert file_rows(db_conn) == [
        ("a.pdf", "extracted", None, None, 1),
        ("b.PNG", "extracted", None, None, 1),
    ]
    model, version, tokens_in, tokens_out, data = db_conn.execute(
        "SELECT model, pipeline_version, input_tokens, output_tokens, data "
        "FROM raw.extractions WHERE file_name = 'a.pdf'"
    ).fetchone()
    assert (model, version, tokens_in, tokens_out) == (
        "test-model",
        PIPELINE_VERSION,
        10,
        20,
    )
    assert data == {"invoices": []}


def test_skips_already_extracted_without_calling_client(settings, raw, db_conn):
    (raw / "a.pdf").write_bytes(b"a")
    client = StubClient()
    run(settings, client, db_conn)
    summary = run(settings, client, db_conn)
    assert client.calls == 1
    assert (summary.skipped, summary.extracted) == (1, 0)


def test_same_content_under_a_different_name_is_skipped(settings, raw, db_conn):
    (raw / "a.pdf").write_bytes(b"same")
    client = StubClient()
    run(settings, client, db_conn)
    (raw / "a.pdf").rename(raw / "renamed.pdf")
    summary = run(settings, client, db_conn)
    assert client.calls == 1
    assert summary.skipped == 1


def test_ignores_hidden_and_directories_records_unsupported(
    settings, raw, db_conn, caplog
):
    (raw / ".DS_Store").write_bytes(b"x")
    (raw / "subfolder_xyz").mkdir()
    (raw / "notes.TXT").write_text("hi")
    caplog.set_level(logging.INFO)
    summary = run(settings, StubClient(), db_conn)
    assert summary.unsupported == 1
    assert summary.extracted == 0
    assert file_rows(db_conn) == [
        ("notes.TXT", "unsupported", "unsupported", ".txt", 0)
    ]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "notes.TXT" in warnings[0].getMessage()
    assert ".DS_Store" not in caplog.text
    assert "subfolder_xyz" not in caplog.text


def test_unsupported_file_is_skipped_without_touching_its_row(settings, raw, db_conn):
    (raw / "notes.txt").write_text("hi")
    run(settings, StubClient(), db_conn)
    db_conn.execute("UPDATE raw.files SET last_attempt_at = '2000-01-01'")
    summary = run(settings, StubClient(), db_conn)
    assert (summary.skipped, summary.unsupported) == (1, 0)
    attempts, last = db_conn.execute(
        "SELECT attempts, last_attempt_at FROM raw.files"
    ).fetchone()
    assert (attempts, last.year) == (0, 2000)


def test_extraction_error_is_recorded_retried_then_needs_manual_review(
    settings, raw, db_conn, caplog
):
    (raw / "bad.pdf").write_bytes(b"bad")
    error = ExtractionError("bad.pdf: cut", "truncated", "max_tokens")
    client = StubClient(errors={b"bad": error})
    first = run(settings, client, db_conn)
    assert first.failed == 1
    assert file_rows(db_conn) == [("bad.pdf", "failed", "truncated", "max_tokens", 1)]
    run(settings, client, db_conn)
    assert client.calls == 2
    assert file_rows(db_conn)[0][4] == 2
    caplog.set_level(logging.WARNING)
    third = run(settings, client, db_conn)
    assert client.calls == 2
    assert third.skipped == 1
    assert "manual review" in caplog.text


def test_api_status_error_is_recorded_with_status_and_limit_is_three(
    settings, raw, db_conn, caplog
):
    (raw / "bad.pdf").write_bytes(b"bad")
    error = status_error(APIStatusError, 529)
    client = StubClient(errors={b"bad": error})
    for _ in range(3):
        run(settings, client, db_conn)
    assert file_rows(db_conn) == [("bad.pdf", "failed", "api_error", "529", 3)]
    summary = run(settings, client, db_conn)
    assert (client.calls, summary.skipped) == (3, 1)
    assert "secret body" not in caplog.text
    assert "APIStatusError" in caplog.text


@pytest.mark.parametrize(
    ("error", "detail"),
    [
        (APIConnectionError(request=REQUEST), "connection"),
        (APITimeoutError(request=REQUEST), "timeout"),
        (APIError("x", REQUEST, body=None), "unknown"),
    ],
)
def test_errors_without_status_code_are_recorded_with_detail(
    settings, raw, db_conn, error, detail
):
    (raw / "bad.pdf").write_bytes(b"bad")
    run(settings, StubClient(errors={b"bad": error}), db_conn)
    assert file_rows(db_conn) == [("bad.pdf", "failed", "api_error", detail, 1)]


@pytest.mark.parametrize(
    ("cls", "status"), [(AuthenticationError, 401), (PermissionDeniedError, 403)]
)
def test_auth_errors_abort_run_and_records_nothing(settings, raw, db_conn, cls, status):
    (raw / "bad.pdf").write_bytes(b"bad")
    client = StubClient(errors={b"bad": status_error(cls, status)})
    with pytest.raises(cls):
        run(settings, client, db_conn)
    assert file_rows(db_conn) == []


def test_failing_file_does_not_stop_the_others(settings, raw, db_conn):
    (raw / "a.pdf").write_bytes(b"a")
    (raw / "bad.pdf").write_bytes(b"bad")
    (raw / "c.pdf").write_bytes(b"c")
    client = StubClient(errors={b"bad": ExtractionError("bad.pdf: x", "schema_error")})
    summary = run(settings, client, db_conn)
    assert (summary.extracted, summary.failed) == (2, 1)
    assert [r[1] for r in file_rows(db_conn)] == ["extracted", "failed", "extracted"]


def test_unexpected_exception_propagates(settings, raw, db_conn):
    (raw / "bad.pdf").write_bytes(b"bad")
    client = StubClient(errors={b"bad": RuntimeError("boom")})
    with pytest.raises(RuntimeError, match="boom"):
        run(settings, client, db_conn)


def test_missing_raw_dir_raises(settings, db_conn):
    with pytest.raises(FileNotFoundError, match="raw"):
        run(settings, StubClient(), db_conn)


def test_summary_counters_and_line(settings, raw, db_conn, caplog):
    (raw / "done.pdf").write_bytes(b"d")
    (raw / "x.txt").write_text("x")
    run(settings, StubClient(), db_conn)
    (raw / "a.pdf").write_bytes(b"a")
    (raw / "bad.pdf").write_bytes(b"bad")
    (raw / "y.txt").write_text("y")
    caplog.set_level(logging.INFO)
    client = StubClient(errors={b"bad": ExtractionError("bad.pdf: x", "stopped")})
    summary = run(settings, client, db_conn)
    assert (summary.extracted, summary.skipped) == (1, 2)
    assert (summary.unsupported, summary.failed) == (1, 1)
    counters = "1 extracted, 2 skipped, 1 unsupported, 1 failed"
    assert re.search(rf"Done in \d+\.\ds: {counters}", caplog.text)


def run_rows(conn):
    return conn.execute(
        "SELECT status, error_type, extracted, skipped, unsupported, failed, "
        "finished_at IS NOT NULL FROM raw.pipeline_runs ORDER BY run_id"
    ).fetchall()


def last_run_id(conn):
    return conn.execute("SELECT max(run_id) FROM raw.pipeline_runs").fetchone()[0]


def test_successful_run_is_recorded_even_with_failed_files(settings, raw, db_conn):
    (raw / "a.pdf").write_bytes(b"a")
    (raw / "bad.pdf").write_bytes(b"bad")
    (raw / "x.txt").write_text("x")
    client = StubClient(errors={b"bad": ExtractionError("bad.pdf: x", "stopped")})
    run(settings, client, db_conn)
    run(settings, StubClient(errors=client.errors), db_conn)
    assert run_rows(db_conn) == [
        ("success", None, 1, 0, 1, 1, True),
        ("success", None, 0, 2, 0, 1, True),
    ]


def test_extraction_is_linked_to_its_run_with_duration(
    settings, raw, db_conn, monkeypatch
):
    (raw / "a.pdf").write_bytes(b"a")
    fake_clock(monkeypatch, 0.0, 10.0, 12.5, 20.0)
    run(settings, StubClient(), db_conn)
    row = db_conn.execute(
        "SELECT run_id, duration_seconds FROM raw.extractions"
    ).fetchone()
    assert row == (last_run_id(db_conn), 2.5)


@pytest.mark.parametrize(
    "error",
    [
        status_error(AuthenticationError, 401),
        RuntimeError("secret boom"),
        KeyboardInterrupt(),
    ],
    ids=lambda e: type(e).__name__,
)
def test_aborted_run_is_recorded_as_failed_with_partial_counters(
    settings, raw, db_conn, error
):
    (raw / "a.pdf").write_bytes(b"a")
    (raw / "bad.pdf").write_bytes(b"bad")
    with pytest.raises(type(error)) as caught:
        run(settings, StubClient(errors={b"bad": error}), db_conn)
    assert caught.value is error
    assert run_rows(db_conn) == [("failed", type(error).__name__, 1, 0, 0, 0, True)]


def test_missing_raw_dir_is_recorded_as_failed_run(settings, db_conn):
    with pytest.raises(FileNotFoundError):
        run(settings, StubClient(), db_conn)
    assert run_rows(db_conn) == [("failed", "FileNotFoundError", 0, 0, 0, 0, True)]


def test_db_failure_while_recording_does_not_hide_original_error(
    settings, raw, db_conn, monkeypatch, caplog
):
    def broken_finish_run(*args, **kwargs):
        raise psycopg.OperationalError("secret db detail")

    monkeypatch.setattr(db, "finish_run", broken_finish_run)
    (raw / "bad.pdf").write_bytes(b"bad")
    client = StubClient(errors={b"bad": RuntimeError("boom")})
    with pytest.raises(RuntimeError, match="boom"):
        run(settings, client, db_conn)
    assert "Could not record the failed run (OperationalError)" in caplog.text
    assert "secret db detail" not in caplog.text
    assert run_rows(db_conn)[0][0] == "running"


def test_extracted_log_has_name_duration_and_tokens_without_content(
    settings, raw, db_conn, monkeypatch, caplog
):
    (raw / "a.pdf").write_bytes(b"a")
    fake_clock(monkeypatch, 0.0, 10.0, 51.8, 95.2)
    caplog.set_level(logging.INFO)
    requested = replace(settings, extraction_model="requested-model")
    run(requested, StubClient(result=secret_result()), db_conn)
    assert (
        "Extracted 1 invoice(s) from 'a.pdf' in 41.8s "
        "(pages: [[1, 2]]; model=test-model; tokens in=10 out=20)"
    ) in caplog.messages
    assert "Done in 95.2s: 1 extracted" in caplog.text
    assert "SECRET" not in caplog.text


def test_no_extracted_log_if_recording_fails(
    settings, raw, db_conn, monkeypatch, caplog
):
    def broken_record_extracted(*args, **kwargs):
        raise psycopg.OperationalError("db down")

    monkeypatch.setattr(db, "record_extracted", broken_record_extracted)
    (raw / "a.pdf").write_bytes(b"a")
    caplog.set_level(logging.INFO)
    with pytest.raises(psycopg.OperationalError):
        run(settings, StubClient(), db_conn)
    assert "Extracted" not in caplog.text


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            ExtractionError("bad.pdf: cut", "truncated"),
            "Extraction failed after 12.3s: bad.pdf: cut",
        ),
        (
            status_error(APIStatusError, 529),
            "API error on 'bad.pdf' after 12.3s: APIStatusError "
            "(status 529, request_id None)",
        ),
    ],
    ids=["extraction", "api"],
)
def test_failure_log_has_duration_of_extraction_only(
    settings, raw, db_conn, monkeypatch, caplog, error, expected
):
    (raw / "bad.pdf").write_bytes(b"bad")
    fake_clock(monkeypatch, 0.0, 10.0, 22.3, 30.0)
    record_failed = db.record_failed

    def record_after_clock_read(*args):
        assert expected in caplog.messages
        record_failed(*args)

    monkeypatch.setattr(db, "record_failed", record_after_clock_read)
    run(settings, StubClient(errors={b"bad": error}), db_conn)
    assert expected in caplog.messages


@pytest.mark.parametrize(("level", "shown"), [("INFO", False), ("DEBUG", True)])
def test_already_processed_is_logged_only_at_debug(
    settings, raw, db_conn, caplog, level, shown
):
    (raw / "a.pdf").write_bytes(b"a")
    run(settings, StubClient(), db_conn)
    caplog.set_level(level)
    run(settings, StubClient(), db_conn)
    assert ("already processed" in caplog.text) is shown
