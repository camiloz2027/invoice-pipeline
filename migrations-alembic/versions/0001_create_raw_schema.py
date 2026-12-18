"""create raw schema

Revision ID: 0001
Revises:
Create Date: 2026-12-18
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA raw")
    op.execute(
        """
        CREATE TABLE raw.files (
            file_hash text PRIMARY KEY,
            file_name text NOT NULL,
            status text NOT NULL CHECK (status IN ('extracted', 'failed')),
            error_type text NULL,
            attempts integer NOT NULL,
            first_seen_at timestamptz NOT NULL,
            last_attempt_at timestamptz NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE raw.extractions (
            extraction_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            file_hash text NOT NULL REFERENCES raw.files (file_hash),
            file_name text NOT NULL,
            model text NOT NULL,
            pipeline_version text NOT NULL,
            input_tokens integer NULL,
            output_tokens integer NULL,
            extracted_at timestamptz NOT NULL,
            data jsonb NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX extractions_file_hash_idx ON raw.extractions (file_hash)")


def downgrade() -> None:
    op.execute("DROP INDEX raw.extractions_file_hash_idx")
    op.execute("DROP TABLE raw.extractions")
    op.execute("DROP TABLE raw.files")
    op.execute("DROP SCHEMA raw")
