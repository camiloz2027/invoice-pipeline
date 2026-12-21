import base64
import logging
from dataclasses import dataclass
from pathlib import Path

from anthropic import Anthropic
from pydantic import ValidationError

from invoice_pipeline.schema import ExtractionResult

logger = logging.getLogger(__name__)

MAX_TOKENS = 64_000

SYSTEM_PROMPT = """\
You extract data from invoices.
- The file may contain one or several invoices. Extract every invoice, in the order \
they first appear in the file.
- Never invent or infer data. If a value is not printed, use null \
(or "" for amounts, as the schema says).
- Copy values exactly as printed. Do not calculate or correct totals.
- Pages may be rotated or out of order, and an invoice may be missing pages.
"""


SUPPORTED_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


class ExtractionError(Exception):
    """Raised when the model does not return a complete extraction.

    error_type is a short category; error_detail is a safe short value
    (never invoice content).
    """

    def __init__(self, message: str, error_type: str, error_detail: str | None = None):
        super().__init__(message)
        self.error_type = error_type
        self.error_detail = error_detail


@dataclass(frozen=True)
class Extraction:
    result: ExtractionResult
    model: str
    input_tokens: int
    output_tokens: int


def _file_block(media_type: str, data: str) -> dict:
    kind = "document" if media_type == "application/pdf" else "image"
    return {
        "type": kind,
        "source": {"type": "base64", "media_type": media_type, "data": data},
    }


def extract_file(path: Path, client: Anthropic, model: str) -> Extraction:
    """Extract all invoices from a PDF or image file using Claude."""
    media_type = SUPPORTED_TYPES.get(path.suffix.lower())
    if media_type is None:
        raise ExtractionError(
            f"{path.name}: unsupported file type",
            "unsupported",
            path.suffix.lower()[:16] or None,
        )
    data = base64.standard_b64encode(path.read_bytes()).decode()
    try:
        with client.messages.stream(
            model=model,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": [
                        _file_block(media_type, data),
                        {"type": "text", "text": "Extract every invoice in this file."},
                    ],
                }
            ],
            output_format=ExtractionResult,
        ) as stream:
            response = stream.get_final_message()
    except ValidationError as e:
        if any(err["type"] == "json_invalid" for err in e.errors(include_input=False)):
            raise ExtractionError(
                f"{path.name}: output truncated or invalid JSON", "truncated"
            ) from None
        raise ExtractionError(
            f"{path.name}: output did not match schema", "schema_error"
        ) from None
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        message = f"{path.name}: extraction stopped ({response.stop_reason})"
        if response.stop_reason == "max_tokens":
            raise ExtractionError(message, "truncated")
        if response.stop_reason != "end_turn":
            raise ExtractionError(message, "stopped", response.stop_reason)
        raise ExtractionError(message, "schema_error")

    result = response.parsed_output
    logger.info(
        "Extracted %d invoice(s) from %r (pages: %s; model=%s; tokens in=%d out=%d)",
        len(result.invoices),
        path.name,
        [invoice.page_numbers for invoice in result.invoices],
        model,
        response.usage.input_tokens,
        response.usage.output_tokens,
    )
    return Extraction(
        result=result,
        model=response.model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
