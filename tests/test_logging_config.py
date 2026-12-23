import logging
from contextlib import contextmanager

import httpx2
import pytest
from anthropic import Anthropic

from invoice_pipeline.logging_config import setup_logging

LIBRARY_LOGGERS = ("anthropic", "httpx2", "httpcore2")
SENT_CONTENT = "c2VjcmV0LWludm9pY2U="


@contextmanager
def configured_logging(level):
    """Run setup_logging on a clean root logger, then restore the global state."""
    root = logging.getLogger()
    handlers, root_level = root.handlers, root.level
    levels = {name: logging.getLogger(name).level for name in LIBRARY_LOGGERS}
    root.handlers = []  # basicConfig does nothing if pytest's handlers are there
    try:
        setup_logging(level)
        yield
    finally:
        root.handlers = handlers
        root.setLevel(root_level)
        for name, library_level in levels.items():
            logging.getLogger(name).setLevel(library_level)


def send_request():
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "test-model",
        "content": [],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json=body))
    client = Anthropic(
        api_key="test-key", http_client=httpx2.Client(transport=transport)
    )
    source = {"type": "base64", "media_type": "application/pdf", "data": SENT_CONTENT}
    client.messages.create(
        model="test-model",
        max_tokens=1,
        messages=[
            {"role": "user", "content": [{"type": "document", "source": source}]}
        ],
    )


def test_debug_level_does_not_log_request_content(capsys):
    with configured_logging("DEBUG"):
        send_request()
        logging.getLogger("invoice_pipeline.test").debug("own debug line")
    output = capsys.readouterr().err
    assert SENT_CONTENT not in output
    assert "own debug line" in output
    assert "HTTP Request" in output


@pytest.mark.parametrize(
    ("level", "expected"),
    [("DEBUG", logging.INFO), ("INFO", logging.INFO), (logging.WARNING, 30)],
)
def test_library_loggers_are_never_below_info(level, expected):
    with configured_logging(level):
        for name in (*LIBRARY_LOGGERS, "httpcore2.http11", "anthropic._base_client"):
            assert logging.getLogger(name).getEffectiveLevel() == expected


def test_warning_level_emits_no_library_info(capsys):
    with configured_logging("WARNING"):
        send_request()
        for name in LIBRARY_LOGGERS:
            logging.getLogger(name).info("library info line")
    assert capsys.readouterr().err == ""
