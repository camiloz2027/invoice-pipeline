from dataclasses import dataclass

import psycopg
from psycopg.types.json import Jsonb

from invoice_pipeline.extraction import Extraction


@dataclass(frozen=True)
class FileRecord:
    status: str
    attempts: int
    error_type: str | None


_UPSERT_FILE = """
    INSERT INTO raw.files (
        file_hash, file_name, status, error_type, error_detail,
        attempts, first_seen_at, last_attempt_at
    ) VALUES (%(hash)s, %(name)s, %(status)s, %(error_type)s, %(error_detail)s,
              %(attempts)s, now(), now())
    ON CONFLICT (file_hash) DO UPDATE SET
        file_name = EXCLUDED.file_name,
        status = EXCLUDED.status,
        error_type = EXCLUDED.error_type,
        error_detail = EXCLUDED.error_detail,
        attempts = raw.files.attempts + EXCLUDED.attempts,
        last_attempt_at = now()
"""

_INSERT_EXTRACTION = """
    INSERT INTO raw.extractions (
        file_hash, file_name, model, pipeline_version,
        input_tokens, output_tokens, extracted_at, data
    ) VALUES (%s, %s, %s, %s, %s, %s, now(), %s)
"""


def _upsert_file(
    conn: psycopg.Connection,
    file_hash: str,
    file_name: str,
    status: str,
    error_type: str | None,
    error_detail: str | None,
    attempts: int,
) -> None:
    conn.execute(
        _UPSERT_FILE,
        {
            "hash": file_hash,
            "name": file_name,
            "status": status,
            "error_type": error_type,
            "error_detail": error_detail,
            "attempts": attempts,
        },
    )


def get_file(conn: psycopg.Connection, file_hash: str) -> FileRecord | None:
    row = conn.execute(
        "SELECT status, attempts, error_type FROM raw.files WHERE file_hash = %s",
        (file_hash,),
    ).fetchone()
    return FileRecord(*row) if row else None


def record_extracted(
    conn: psycopg.Connection,
    file_hash: str,
    file_name: str,
    extraction: Extraction,
    pipeline_version: str,
) -> None:
    with conn.transaction():
        _upsert_file(conn, file_hash, file_name, "extracted", None, None, 1)
        conn.execute(
            _INSERT_EXTRACTION,
            (
                file_hash,
                file_name,
                extraction.model,
                pipeline_version,
                extraction.input_tokens,
                extraction.output_tokens,
                Jsonb(extraction.result.model_dump(mode="json")),
            ),
        )


def record_failed(
    conn: psycopg.Connection,
    file_hash: str,
    file_name: str,
    error_type: str,
    error_detail: str | None,
) -> None:
    with conn.transaction():
        _upsert_file(conn, file_hash, file_name, "failed", error_type, error_detail, 1)


def record_unsupported(
    conn: psycopg.Connection,
    file_hash: str,
    file_name: str,
    error_detail: str | None,
) -> None:
    with conn.transaction():
        _upsert_file(
            conn, file_hash, file_name, "unsupported", "unsupported", error_detail, 0
        )
