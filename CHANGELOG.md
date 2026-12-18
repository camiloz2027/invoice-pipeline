# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Docker Compose file (`compose.yaml`) to run a local PostgreSQL 18 database; credentials are read from `.env` (see `.env.example`).
- Alembic migrations with the `raw` schema (`raw.files`, `raw.extractions`).

## [0.1.0] - 2026-12-14

### Added
- Environment configuration loaded from `.env` (`ANTHROPIC_API_KEY`, `DATA_DIR`, `LOG_LEVEL`, `EXTRACTION_MODEL`, which defaults to `claude-haiku-5-5`) with validation; see `.env.example`.
- Invoice data schema (Pydantic) for invoices, line items and charges, compatible with Claude structured outputs.
- AI extraction of invoice data from PDF and image files (JPEG, PNG) with the Claude API (structured outputs, streaming; supports files with several invoices).
- Command-line entry point `invoice-pipeline`: extracts every new invoice in `data/raw/` to a JSON file in `data/output/`, skipping files already extracted.

[Unreleased]: https://github.com/camiloz2027/invoice-pipeline/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/camiloz2027/invoice-pipeline/releases/tag/v0.1.0
