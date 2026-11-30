"""Phase 1 foundation system tables (AppSettings, SystemLogs)

Revision ID: 0001_phase1_foundation
Revises:
Create Date: 2026-11-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_phase1_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "AppSettings",
        sa.Column("SettingKey", sa.NVARCHAR(length=100), nullable=False),
        sa.Column("SettingValue", sa.Text(), nullable=False),
        sa.Column("Description", sa.NVARCHAR(length=500), nullable=True),
        sa.Column("UpdatedAtUTC", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("SettingKey"),
    )
    op.create_table(
        "SystemLogs",
        sa.Column("LogID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("Level", sa.NVARCHAR(length=20), nullable=False),
        sa.Column("Source", sa.NVARCHAR(length=100), nullable=False),
        sa.Column("Message", sa.Text(), nullable=False),
        sa.Column("Details", sa.Text(), nullable=True),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("LogID"),
    )
    op.create_index("IX_SystemLogs_CreatedAtUTC", "SystemLogs", ["CreatedAtUTC"], unique=False)


def downgrade() -> None:
    op.drop_index("IX_SystemLogs_CreatedAtUTC", table_name="SystemLogs")
    op.drop_table("SystemLogs")
    op.drop_table("AppSettings")
