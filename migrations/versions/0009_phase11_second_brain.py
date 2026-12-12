"""Phase 11 second brain graph tables

Revision ID: 0009_phase11_second_brain
Revises: 0008_phase9_demo_trades
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_phase11_second_brain"
down_revision: str | None = "0008_phase9_demo_trades"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "BrainNodes",
        sa.Column("BrainNodeID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("Title", sa.NVARCHAR(length=200), nullable=False),
        sa.Column("Kind", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("Status", sa.NVARCHAR(length=20), nullable=False),
        sa.Column("Direction", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("Timeframe", sa.NVARCHAR(length=20), nullable=True),
        sa.Column("Session", sa.NVARCHAR(length=50), nullable=True),
        sa.Column("RulesText", sa.Text(), nullable=True),
        sa.Column("TagsJSON", sa.Text(), nullable=False),
        sa.Column("SourceType", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("SourceRef", sa.NVARCHAR(length=200), nullable=True),
        sa.Column("TradeCount", sa.Integer(), nullable=True),
        sa.Column("WinRate", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("ExpectancyR", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("ProfitFactor", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("NetReturnR", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("Strength", sa.Float(), nullable=False),
        sa.Column("PosX", sa.Float(), nullable=True),
        sa.Column("PosY", sa.Float(), nullable=True),
        sa.Column("Notes", sa.Text(), nullable=True),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.Column("UpdatedAtUTC", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("BrainNodeID"),
        sa.UniqueConstraint("Title", name="UQ_BrainNodes_Title"),
    )
    op.create_index("IX_BrainNodes_Status_Kind", "BrainNodes", ["Status", "Kind"])
    op.create_table(
        "BrainLinks",
        sa.Column("BrainLinkID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("SourceNodeID", sa.BigInteger(), nullable=False),
        sa.Column("TargetNodeID", sa.BigInteger(), nullable=False),
        sa.Column("Relation", sa.NVARCHAR(length=40), nullable=False),
        sa.Column("Weight", sa.Float(), nullable=False),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["SourceNodeID"], ["BrainNodes.BrainNodeID"]),
        sa.ForeignKeyConstraint(["TargetNodeID"], ["BrainNodes.BrainNodeID"]),
        sa.PrimaryKeyConstraint("BrainLinkID"),
        sa.UniqueConstraint(
            "SourceNodeID", "TargetNodeID", "Relation", name="UQ_BrainLinks_S_T_R"
        ),
    )
    op.create_index("IX_BrainLinks_TargetNodeID", "BrainLinks", ["TargetNodeID"])


def downgrade() -> None:
    op.drop_index("IX_BrainLinks_TargetNodeID", table_name="BrainLinks")
    op.drop_table("BrainLinks")
    op.drop_index("IX_BrainNodes_Status_Kind", table_name="BrainNodes")
    op.drop_table("BrainNodes")
