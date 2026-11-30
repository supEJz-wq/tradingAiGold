"""Phase 6 risk management events table

Revision ID: 0006_phase6_risk_management
Revises: 0005_phase5_backtesting
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_phase6_risk_management"
down_revision: str | None = "0005_phase5_backtesting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "RiskEvents",
        sa.Column("EventID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("EventType", sa.NVARCHAR(length=40), nullable=False),
        sa.Column("Severity", sa.NVARCHAR(length=20), nullable=False),
        sa.Column("RuleCode", sa.NVARCHAR(length=60), nullable=False),
        sa.Column("SymbolName", sa.NVARCHAR(length=50), nullable=True),
        sa.Column("IdempotencyKey", sa.NVARCHAR(length=120), nullable=True),
        sa.Column("DetailsJSON", sa.Text(), nullable=False),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("EventID"),
    )
    op.create_index("IX_RiskEvents_CreatedAtUTC", "RiskEvents", ["CreatedAtUTC"], unique=False)
    op.create_index(
        "IX_RiskEvents_IdempotencyKey", "RiskEvents", ["IdempotencyKey"], unique=False
    )


def downgrade() -> None:
    op.drop_index("IX_RiskEvents_IdempotencyKey", table_name="RiskEvents")
    op.drop_index("IX_RiskEvents_CreatedAtUTC", table_name="RiskEvents")
    op.drop_table("RiskEvents")

