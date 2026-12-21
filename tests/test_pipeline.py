import base64
import logging
from types import SimpleNamespace

import pytest
from anthropic import APIConnectionError

from invoice_pipeline.config import Settings
from invoice_pipeline.extraction import ExtractionError
from invoice_pipeline.pipeline import run
from invoice_pipeline.schema import ExtractionResult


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

    def __init__(self, errors=None):
        self.errors = errors or {}
        self.calls = 0
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, **kwargs):
        self.calls += 1
        data = kwargs["messages"][0]["content"][0]["source"]["data"]
        error = self.errors.get(base64.b64decode(data))
        message = SimpleNamespace(
            stop_reason="end_turn",
            model="test-model",
            usage=SimpleNamespace(input_tokens=1, output_tokens=1),
            parsed_output=ExtractionResult(invoices=[]),
        )
        return StubStream(message, error)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        anthropic_api_key="test-key",
        data_dir=tmp_path,
        log_level="INFO",
        extraction_model="test-model",
    )


@pytest.fixture
def raw(settings):
    settings.raw_dir.mkdir()
    return settings.raw_dir


def test_extracts_supported_files(settings, raw):
    (raw / "a.pdf").write_bytes(b"a")
    (raw / "b.PNG").write_bytes(b"b")
    summary = run(settings, StubClient())
    assert summary.extracted == 2
    for name in ("a.pdf.json", "b.PNG.json"):
        text = (settings.output_dir / name).read_text()
        assert ExtractionResult.model_validate_json(text).invoices == []
    assert not list(settings.output_dir.glob("*.tmp"))


def test_skips_already_extracted_without_calling_client(settings, raw):
    (raw / "a.pdf").write_bytes(b"a")
    settings.output_dir.mkdir()
    (settings.output_dir / "a.pdf.json").write_text("{}")
    client = StubClient()
    summary = run(settings, client)
    assert summary.skipped == 1
    assert summary.extracted == 0
    assert client.calls == 0
    assert (settings.output_dir / "a.pdf.json").read_text() == "{}"


def test_ignores_hidden_and_directories_warns_on_unsupported(settings, raw, caplog):
    (raw / ".DS_Store").write_bytes(b"x")
    (raw / "subfolder_xyz").mkdir()
    (raw / "notes.txt").write_text("hi")
    caplog.set_level(logging.INFO)
    summary = run(settings, StubClient())
    assert summary.unsupported == 1
    assert summary.extracted == 0
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "notes.txt" in warnings[0].getMessage()
    assert ".DS_Store" not in caplog.text
    assert "subfolder_xyz" not in caplog.text


@pytest.mark.parametrize(
    "error",
    [
        ExtractionError("bad.pdf: extraction stopped (max_tokens)", "truncated"),
        APIConnectionError(request=None),
    ],
)
def test_failing_file_is_counted_and_others_continue(settings, raw, caplog, error):
    (raw / "a.pdf").write_bytes(b"a")
    (raw / "bad.pdf").write_bytes(b"bad")
    (raw / "c.pdf").write_bytes(b"c")
    client = StubClient(errors={b"bad": error})
    summary = run(settings, client)
    assert (summary.extracted, summary.failed) == (2, 1)
    assert not (settings.output_dir / "bad.pdf.json").exists()
    assert (settings.output_dir / "a.pdf.json").exists()
    assert (settings.output_dir / "c.pdf.json").exists()
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert any("bad.pdf" in r.getMessage() for r in errors)
    if isinstance(error, APIConnectionError):
        assert str(error) not in caplog.text
        assert "APIConnectionError" in caplog.text


def test_unexpected_exception_propagates(settings, raw):
    (raw / "bad.pdf").write_bytes(b"bad")
    client = StubClient(errors={b"bad": RuntimeError("boom")})
    with pytest.raises(RuntimeError, match="boom"):
        run(settings, client)


def test_creates_output_dir_when_missing(settings, raw):
    assert not settings.output_dir.exists()
    run(settings, StubClient())
    assert settings.output_dir.is_dir()


def test_missing_raw_dir_raises(settings):
    with pytest.raises(FileNotFoundError, match="raw"):
        run(settings, StubClient())


def test_summary_counters_and_line(settings, raw, caplog):
    (raw / "a.pdf").write_bytes(b"a")
    (raw / "done.pdf").write_bytes(b"d")
    (raw / "bad.pdf").write_bytes(b"bad")
    (raw / "x.txt").write_text("x")
    settings.output_dir.mkdir()
    (settings.output_dir / "done.pdf.json").write_text("{}")
    caplog.set_level(logging.INFO)
    client = StubClient(errors={b"bad": ExtractionError("bad.pdf: boom", "stopped")})
    summary = run(settings, client)
    assert (summary.extracted, summary.skipped) == (1, 1)
    assert (summary.unsupported, summary.failed) == (1, 1)
    assert "Done: 1 extracted, 1 skipped, 1 unsupported, 1 failed" in caplog.text
