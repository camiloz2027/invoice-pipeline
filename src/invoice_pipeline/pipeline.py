import hashlib
import logging
import time
from dataclasses import asdict, dataclass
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
from invoice_pipeline.extraction import (
    SUPPORTED_TYPES,
    Extraction,
    ExtractionError,
    extract_file,
)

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


def _log_extracted(name: str, extraction: Extraction, duration: float) -> None:
    invoices = extraction.result.invoices
    logger.info(
        "Extracted %d invoice(s) from %r in %.1fs "
        "(pages: %s; model=%s; tokens in=%d out=%d)",
        len(invoices),
        name,
        duration,
        [invoice.page_numbers for invoice in invoices],
        extraction.model,
        extraction.input_tokens,
        extraction.output_tokens,
    )


def run(settings: Settings, client: Anthropic, conn: psycopg.Connection) -> RunSummary:
    """Extract every new invoice file in the raw folder into the raw schema."""
    run_started = time.perf_counter()
    run_id = db.start_run(conn, PIPELINE_VERSION)
    summary = RunSummary()
    try:
        _process_files(settings, client, conn, run_id, summary)
    except BaseException as e:
        _record_failed_run(conn, run_id, type(e).__name__, summary)
        raise

    logger.info(
        "Done in %.1fs: %d extracted, %d skipped, %d unsupported, %d failed",
        time.perf_counter() - run_started,
        summary.extracted,
        summary.skipped,
        summary.unsupported,
        summary.failed,
    )
    db.finish_run(conn, run_id, "success", None, **asdict(summary))
    return summary


def _record_failed_run(
    conn: psycopg.Connection, run_id: int, error_type: str, summary: RunSummary
) -> None:
    """Mark the run as failed without hiding the exception that aborted it."""
    try:
        db.finish_run(conn, run_id, "failed", error_type, **asdict(summary))
    except psycopg.Error as e:
        logger.warning("Could not record the failed run (%s)", type(e).__name__)


def _process_files(
    settings: Settings,
    client: Anthropic,
    conn: psycopg.Connection,
    run_id: int,
    summary: RunSummary,
) -> None:
    """Process the raw folder, updating summary in place."""
    if not settings.raw_dir.is_dir():
        raise FileNotFoundError(f"Raw folder not found: {settings.raw_dir}")

    for path in sorted(settings.raw_dir.iterdir()):
        if path.is_dir() or path.name.startswith("."):
            continue
        file_hash = _file_hash(path)
        record = db.get_file(conn, file_hash)
        if record and record.status in ("extracted", "unsupported"):
            logger.debug("Skipping %r: already processed", path.name)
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

        started = time.perf_counter()
        try:
            extraction = extract_file(path, client, settings.extraction_model)
        except ExtractionError as e:
            duration = time.perf_counter() - started
            logger.error("Extraction failed after %.1fs: %s", duration, e)
            db.record_failed(conn, file_hash, path.name, e.error_type, e.error_detail)
            summary.failed += 1
            continue
        except (AuthenticationError, PermissionDeniedError):
            raise
        except APIError as e:
            duration = time.perf_counter() - started
            logger.error(
                "API error on %r after %.1fs: %s (status %s, request_id %s)",
                path.name,
                duration,
                type(e).__name__,
                getattr(e, "status_code", None),
                getattr(e, "request_id", None),
            )
            db.record_failed(
                conn, file_hash, path.name, "api_error", _api_error_detail(e)
            )
            summary.failed += 1
            continue
        duration = time.perf_counter() - started
        db.record_extracted(
            conn,
            file_hash,
            path.name,
            extraction,
            PIPELINE_VERSION,
            run_id,
            duration,
        )
        _log_extracted(path.name, extraction, duration)
        summary.extracted += 1
