"""Phase 5 backtesting runs and trades tables

Revision ID: 0005_phase5_backtesting
Revises: 0004_phase4_ai_training
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_phase5_backtesting"
down_revision: str | None = "0004_phase4_ai_training"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "BacktestRuns",
        sa.Column("RunID", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("SymbolID", sa.Integer(), nullable=False),
        sa.Column("ModelID", sa.Integer(), nullable=True),
        sa.Column("StrategyName", sa.NVARCHAR(length=100), nullable=False),
        sa.Column("DatasetVersion", sa.NVARCHAR(length=100), nullable=False),
        sa.Column("StartUTC", sa.DateTime(), nullable=False),
        sa.Column("EndUTC", sa.DateTime(), nullable=False),
        sa.Column("InitialBalance", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("FinalBalance", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("ConfigJSON", sa.Text(), nullable=False),
        sa.Column("MetricsJSON", sa.Text(), nullable=False),
        sa.Column("EquityCurveJSON", sa.Text(), nullable=False),
        sa.Column("Status", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["ModelID"], ["AIModels.ModelID"]),
        sa.ForeignKeyConstraint(["SymbolID"], ["TradingSymbols.SymbolID"]),
        sa.PrimaryKeyConstraint("RunID"),
    )
    op.create_index(
        "IX_BacktestRuns_Symbol_Created",
        "BacktestRuns",
        ["SymbolID", "CreatedAtUTC"],
        unique=False,
    )
    op.create_table(
        "BacktestTrades",
        sa.Column("TradeID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("RunID", sa.Integer(), nullable=False),
        sa.Column("Direction", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("SignalTimeUTC", sa.DateTime(), nullable=False),
        sa.Column("EntryTimeUTC", sa.DateTime(), nullable=False),
        sa.Column("ExitTimeUTC", sa.DateTime(), nullable=False),
        sa.Column("EntryPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("ExitPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("StopLossPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("TakeProfitPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("LotSize", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("SpreadCost", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("SlippageCost", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("CommissionCost", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("GrossPnL", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("NetPnL", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("ExitReason", sa.NVARCHAR(length=30), nullable=False),
        sa.ForeignKeyConstraint(["RunID"], ["BacktestRuns.RunID"]),
        sa.PrimaryKeyConstraint("TradeID"),
    )
    op.create_index(
        "IX_BacktestTrades_RunID_EntryTime",
        "BacktestTrades",
        ["RunID", "EntryTimeUTC"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("IX_BacktestTrades_RunID_EntryTime", table_name="BacktestTrades")
    op.drop_table("BacktestTrades")
    op.drop_index("IX_BacktestRuns_Symbol_Created", table_name="BacktestRuns")
    op.drop_table("BacktestRuns")

