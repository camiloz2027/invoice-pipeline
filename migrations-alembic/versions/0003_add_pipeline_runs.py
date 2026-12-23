"""add pipeline runs

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE raw.pipeline_runs (
            run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            started_at timestamptz NOT NULL,
            finished_at timestamptz NULL,
            status text NOT NULL CHECK (status IN ('running', 'success', 'failed')),
            error_type text NULL,
            pipeline_version text NOT NULL,
            extracted integer NOT NULL DEFAULT 0,
            skipped integer NOT NULL DEFAULT 0,
            unsupported integer NOT NULL DEFAULT 0,
            failed integer NOT NULL DEFAULT 0
        )
        """
    )
    op.execute(
        "ALTER TABLE raw.extractions "
        "ADD COLUMN run_id bigint NULL REFERENCES raw.pipeline_runs (run_id), "
        "ADD COLUMN duration_seconds double precision NULL"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE raw.extractions DROP COLUMN duration_seconds, DROP COLUMN run_id"
    )
    op.execute("DROP TABLE raw.pipeline_runs")
