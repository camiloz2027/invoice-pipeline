import base64
import logging
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from invoice_pipeline.extraction import (
    MAX_TOKENS,
    SYSTEM_PROMPT,
    ExtractionError,
    extract_file,
)
from invoice_pipeline.schema import ExtractionResult, Invoice

SECRET = "SECRET VENDOR"
PDF_BYTES = b"%PDF-1.4 fake"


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
    """Imitates client.messages.stream(**kwargs) and records the kwargs."""

    def __init__(self, message=None, error=None):
        self.kwargs = None
        self._stream = StubStream(message, error)
        self.messages = SimpleNamespace(stream=self._stream_factory)

    def _stream_factory(self, **kwargs):
        self.kwargs = kwargs
        return self._stream


def make_message(parsed_output, stop_reason="end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason,
        model="answering-model",
        usage=SimpleNamespace(input_tokens=10, output_tokens=20),
        parsed_output=parsed_output,
    )


def validation_error(raw_json):
    with pytest.raises(ValidationError) as info:
        ExtractionResult.model_validate_json(raw_json)
    return info.value


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / "invoice.pdf"
    path.write_bytes(PDF_BYTES)
    return path


@pytest.fixture
def empty_result():
    return ExtractionResult(invoices=[])


def test_success_returns_result_and_sends_expected_request(pdf, empty_result):
    client = StubClient(make_message(empty_result))
    extraction = extract_file(pdf, client, "test-model")
    assert extraction.result is empty_result
    assert extraction.model == "answering-model"
    assert (extraction.input_tokens, extraction.output_tokens) == (10, 20)
    kwargs = client.kwargs
    assert kwargs["model"] == "test-model"
    assert kwargs["max_tokens"] == MAX_TOKENS == 64_000
    assert kwargs["system"] == SYSTEM_PROMPT
    assert kwargs["output_format"] is ExtractionResult
    blocks = kwargs["messages"][0]["content"]
    document = next(b for b in blocks if b["type"] == "document")
    assert document["source"]["type"] == "base64"
    assert document["source"]["media_type"] == "application/pdf"
    assert base64.b64decode(document["source"]["data"]) == PDF_BYTES


@pytest.mark.parametrize(
    ("name", "media_type"),
    [
        ("scan.png", "image/png"),
        ("scan.jpg", "image/jpeg"),
        ("SCAN.JPEG", "image/jpeg"),
    ],
)
def test_image_is_sent_as_image_block(tmp_path, empty_result, name, media_type):
    path = tmp_path / name
    path.write_bytes(b"fake image")
    client = StubClient(make_message(empty_result))
    extract_file(path, client, "m")
    blocks = client.kwargs["messages"][0]["content"]
    assert not any(b["type"] == "document" for b in blocks)
    image = next(b for b in blocks if b["type"] == "image")
    assert image["source"]["type"] == "base64"
    assert image["source"]["media_type"] == media_type
    assert base64.b64decode(image["source"]["data"]) == b"fake image"


def test_unsupported_extension_raises_without_calling_api(tmp_path, empty_result):
    path = tmp_path / "notes.TXT"
    path.write_text("hello")
    client = StubClient(make_message(empty_result))
    with pytest.raises(ExtractionError, match="unsupported file type") as info:
        extract_file(path, client, "m")
    assert info.value.error_type == "unsupported"
    assert info.value.error_detail == ".txt"
    assert client.kwargs is None


@pytest.mark.parametrize(
    ("name", "detail"),
    [("README", None), ("notes." + "x" * 30, "." + "x" * 15)],
)
def test_unsupported_extension_detail_is_none_or_truncated(
    tmp_path, empty_result, name, detail
):
    path = tmp_path / name
    path.write_text("hello")
    client = StubClient(make_message(empty_result))
    with pytest.raises(ExtractionError) as info:
        extract_file(path, client, "m")
    assert info.value.error_type == "unsupported"
    assert info.value.error_detail == detail
    assert client.kwargs is None


def test_truncated_json_raises_truncated_error(pdf):
    error = validation_error('{"invoices": [{"vendor_name": "' + SECRET)
    with pytest.raises(ExtractionError, match="truncated") as info:
        extract_file(pdf, StubClient(error=error), "m")
    assert info.value.error_type == "truncated"
    assert info.value.error_detail is None
    assert SECRET not in str(info.value)
    assert info.value.__cause__ is None
    assert info.value.__suppress_context__ is True


def test_schema_mismatch_raises_without_leaking(pdf):
    error = validation_error('{"invoices": "' + SECRET + '"}')
    with pytest.raises(ExtractionError, match="did not match schema") as info:
        extract_file(pdf, StubClient(error=error), "m")
    assert info.value.error_type == "schema_error"
    assert info.value.error_detail is None
    assert SECRET not in str(info.value)
    assert info.value.__cause__ is None
    assert info.value.__suppress_context__ is True


@pytest.mark.parametrize(
    ("stop_reason", "error_type", "error_detail"),
    [
        ("refusal", "stopped", "refusal"),
        ("max_tokens", "truncated", None),
        ("pause_turn", "stopped", "pause_turn"),
    ],
)
def test_unexpected_stop_reason_raises(
    pdf, empty_result, stop_reason, error_type, error_detail
):
    client = StubClient(make_message(empty_result, stop_reason))
    with pytest.raises(ExtractionError, match=stop_reason) as info:
        extract_file(pdf, client, "m")
    assert info.value.error_type == error_type
    assert info.value.error_detail == error_detail


def test_missing_parsed_output_raises(pdf):
    with pytest.raises(ExtractionError, match="extraction stopped") as info:
        extract_file(pdf, StubClient(make_message(None)), "m")
    assert info.value.error_type == "schema_error"
    assert info.value.error_detail is None


def make_secret_result():
    invoice = Invoice(
        currency="CAD",
        vendor_name=SECRET,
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


def test_info_log_has_file_name_and_tokens(pdf, caplog):
    caplog.set_level(logging.INFO)
    client = StubClient(make_message(make_secret_result()))
    extract_file(pdf, client, "test-model")
    assert "invoice.pdf" in caplog.text
    assert "in=10 out=20" in caplog.text
    assert "SECRET" not in caplog.text
