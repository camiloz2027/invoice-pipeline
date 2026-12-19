"""add error detail and unsupported status

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-18 15:06:19.217475

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE raw.files ADD COLUMN error_detail text")
    op.execute("ALTER TABLE raw.files DROP CONSTRAINT files_status_check")
    op.execute(
        "ALTER TABLE raw.files ADD CONSTRAINT files_status_check "
        "CHECK (status IN ('extracted', 'failed', 'unsupported'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE raw.files DROP CONSTRAINT files_status_check")
    op.execute(
        "ALTER TABLE raw.files ADD CONSTRAINT files_status_check "
        "CHECK (status IN ('extracted', 'failed'))"
    )
    op.execute("ALTER TABLE raw.files DROP COLUMN error_detail")
