import logging
import os
from dataclasses import dataclass

from anthropic import Anthropic, APIError

from invoice_pipeline.config import Settings
from invoice_pipeline.extraction import SUPPORTED_TYPES, ExtractionError, extract_file

logger = logging.getLogger(__name__)


@dataclass
class RunSummary:
    extracted: int = 0
    skipped: int = 0
    unsupported: int = 0
    failed: int = 0


def run(settings: Settings, client: Anthropic) -> RunSummary:
    """Extract every new invoice file in the raw folder to a JSON in the output."""
    if not settings.raw_dir.is_dir():
        raise FileNotFoundError(f"Raw folder not found: {settings.raw_dir}")
    settings.output_dir.mkdir(parents=True, exist_ok=True)

    summary = RunSummary()
    for path in sorted(settings.raw_dir.iterdir()):
        if path.is_dir() or path.name.startswith("."):
            continue
        if path.suffix.lower() not in SUPPORTED_TYPES:
            logger.warning("Skipping %r: unsupported file type", path.name)
            summary.unsupported += 1
            continue
        output_path = settings.output_dir / f"{path.name}.json"
        if output_path.exists():
            logger.info("Skipping %r: already extracted", path.name)
            summary.skipped += 1
            continue
        try:
            extraction = extract_file(path, client, settings.extraction_model)
        except ExtractionError as e:
            logger.error("Extraction failed: %s", e)
            summary.failed += 1
            continue
        except APIError as e:
            logger.error(
                "API error on %r: %s (status %s, request_id %s)",
                path.name,
                type(e).__name__,
                getattr(e, "status_code", None),
                getattr(e, "request_id", None),
            )
            summary.failed += 1
            continue
        tmp = output_path.with_name(output_path.name + ".tmp")
        tmp.write_text(extraction.result.model_dump_json(indent=2))
        os.replace(tmp, output_path)
        summary.extracted += 1

    logger.info(
        "Done: %d extracted, %d skipped, %d unsupported, %d failed",
        summary.extracted,
        summary.skipped,
        summary.unsupported,
        summary.failed,
    )
    return summary
