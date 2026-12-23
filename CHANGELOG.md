# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] - 2026-12-23

### Added
- Each pipeline run is recorded in `raw.pipeline_runs` (status, error type, pipeline version, file counters), and each extraction stores its run and duration. Requires `uv run alembic upgrade head`.

### Changed
- Logs show how long each file and the whole run took.
- The per-file "Extracted" line is logged only after the extraction is saved to the database.
- "Already processed" skip messages moved from `INFO` to `DEBUG`.

### Fixed
- `LOG_LEVEL=DEBUG` no longer logs invoice content: third-party HTTP and Anthropic SDK loggers stay at `INFO` or above.

## [0.2.0] - 2026-12-21

### Added
- Docker Compose file (`compose.yaml`) to run a local PostgreSQL 18 database; credentials are read from `.env` (see `.env.example`).
- Alembic migrations with the `raw` schema (`raw.files`, `raw.extractions`).
- Extraction results loaded into PostgreSQL: each file is tracked by SHA-256 content hash in `raw.files` (status, attempts, error type/detail) and each extraction is stored as jsonb in `raw.extractions` (model, pipeline version, token usage).
- Failed files are retried on later runs up to a limit (3 for API errors, 2 for extraction errors), then left for manual review; unsupported files are recorded and skipped.
- Clean CLI errors for database connection errors (10 s timeout), runtime errors and rejected Anthropic API keys (401/403), without exposing connection details.

### Changed
- `DATABASE_URL` is now required; files are skipped by content hash instead of by name.
- Files extracted by 0.1.0 (JSON in `data/output/`) are extracted again on the first run; `data/output/` is no longer used and can be deleted.

### Removed
- JSON output in `data/output/` (and the related name-based skip).

## [0.1.0] - 2026-12-14

### Added
- Environment configuration loaded from `.env` (`ANTHROPIC_API_KEY`, `DATA_DIR`, `LOG_LEVEL`, `EXTRACTION_MODEL`, which defaults to `claude-haiku-5-5`) with validation; see `.env.example`.
- Invoice data schema (Pydantic) for invoices, line items and charges, compatible with Claude structured outputs.
- AI extraction of invoice data from PDF and image files (JPEG, PNG) with the Claude API (structured outputs, streaming; supports files with several invoices).
- Command-line entry point `invoice-pipeline`: extracts every new invoice in `data/raw/` to a JSON file in `data/output/`, skipping files already extracted.

[Unreleased]: https://github.com/camiloz2027/invoice-pipeline/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/camiloz2027/invoice-pipeline/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/camiloz2027/invoice-pipeline/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/camiloz2027/invoice-pipeline/releases/tag/v0.1.0
