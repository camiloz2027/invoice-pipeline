# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Environment configuration loaded from `.env` (`ANTHROPIC_API_KEY`, `DATA_DIR`, `LOG_LEVEL`) with validation; see `.env.example`.
- Invoice data schema (Pydantic) for invoices, line items and charges, compatible with Claude structured outputs.
- AI extraction of invoice data from PDF files with the Claude API (structured outputs, streaming; supports files with several invoices).
