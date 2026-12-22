import hashlib
import logging
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import psycopg
from anthropic import (
    Anthropic,
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    PermissionDeniedError,
)

from invoice_pipeline import db
from invoice_pipeline.config import Settings
from invoice_pipeline.extraction import SUPPORTED_TYPES, ExtractionError, extract_file

logger = logging.getLogger(__name__)

PIPELINE_VERSION = version("invoice-pipeline")
MAX_API_ATTEMPTS = 3
MAX_EXTRACTION_ATTEMPTS = 2


@dataclass
class RunSummary:
    extracted: int = 0
    skipped: int = 0
    unsupported: int = 0
    failed: int = 0


def _file_hash(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _attempts_exhausted(record: db.FileRecord) -> bool:
    is_api = record.error_type == "api_error"
    return record.attempts >= (MAX_API_ATTEMPTS if is_api else MAX_EXTRACTION_ATTEMPTS)


def _api_error_detail(e: APIError) -> str:
    if isinstance(e, APITimeoutError):
        return "timeout"
    if isinstance(e, APIConnectionError):
        return "connection"
    if isinstance(e, APIStatusError):
        return str(e.status_code)
    return "unknown"


def run(settings: Settings, client: Anthropic, conn: psycopg.Connection) -> RunSummary:
    """Extract every new invoice file in the raw folder into the raw schema."""
    if not settings.raw_dir.is_dir():
        raise FileNotFoundError(f"Raw folder not found: {settings.raw_dir}")

    summary = RunSummary()
    for path in sorted(settings.raw_dir.iterdir()):
        if path.is_dir() or path.name.startswith("."):
            continue
        file_hash = _file_hash(path)
        record = db.get_file(conn, file_hash)
        if record and record.status in ("extracted", "unsupported"):
            logger.info("Skipping %r: already processed", path.name)
            summary.skipped += 1
            continue
        if record and _attempts_exhausted(record):
            logger.warning(
                "Skipping %r: failed %d times, needs manual review",
                path.name,
                record.attempts,
            )
            summary.skipped += 1
            continue

        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_TYPES:
            logger.warning("Skipping %r: unsupported file type", path.name)
            db.record_unsupported(conn, file_hash, path.name, suffix[:16] or None)
            summary.unsupported += 1
            continue

        try:
            extraction = extract_file(path, client, settings.extraction_model)
        except ExtractionError as e:
            logger.error("Extraction failed: %s", e)
            db.record_failed(conn, file_hash, path.name, e.error_type, e.error_detail)
            summary.failed += 1
            continue
        except (AuthenticationError, PermissionDeniedError):
            raise
        except APIError as e:
            logger.error(
                "API error on %r: %s (status %s, request_id %s)",
                path.name,
                type(e).__name__,
                getattr(e, "status_code", None),
                getattr(e, "request_id", None),
            )
            db.record_failed(
                conn, file_hash, path.name, "api_error", _api_error_detail(e)
            )
            summary.failed += 1
            continue
        db.record_extracted(conn, file_hash, path.name, extraction, PIPELINE_VERSION)
        summary.extracted += 1

    logger.info(
        "Done: %d extracted, %d skipped, %d unsupported, %d failed",
        summary.extracted,
        summary.skipped,
        summary.unsupported,
        summary.failed,
    )
    return summary
