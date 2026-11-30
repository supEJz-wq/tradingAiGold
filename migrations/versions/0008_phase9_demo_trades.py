"""Phase 9 demo trades table

Revision ID: 0008_phase9_demo_trades
Revises: 0007_phase8_trading_signals
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_phase9_demo_trades"
down_revision: str | None = "0007_phase8_trading_signals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "DemoTrades",
        sa.Column("DemoTradeID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("SymbolID", sa.Integer(), nullable=False),
        sa.Column("SignalID", sa.BigInteger(), nullable=True),
        sa.Column("ModelVersion", sa.NVARCHAR(length=100), nullable=True),
        sa.Column("IdempotencyKey", sa.NVARCHAR(length=120), nullable=False),
        sa.Column("Direction", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("RequestedLotSize", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("FilledLotSize", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("RequestedPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("ExecutedPrice", sa.Numeric(precision=18, scale=5), nullable=True),
        sa.Column("StopLossPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("TakeProfitPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("ClosePrice", sa.Numeric(precision=18, scale=5), nullable=True),
        sa.Column("RealizedPnL", sa.Numeric(precision=18, scale=4), nullable=True),
        sa.Column("MT5OrderTicket", sa.BigInteger(), nullable=True),
        sa.Column("MT5DealTicket", sa.BigInteger(), nullable=True),
        sa.Column("MT5PositionTicket", sa.BigInteger(), nullable=True),
        sa.Column("BrokerRetcode", sa.Integer(), nullable=True),
        sa.Column("BrokerMessage", sa.NVARCHAR(length=500), nullable=True),
        sa.Column("ExecutionStatus", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("ReconciliationStatus", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("OpenedAtUTC", sa.DateTime(), nullable=True),
        sa.Column("ClosedAtUTC", sa.DateTime(), nullable=True),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["SignalID"], ["TradingSignals.SignalID"]),
        sa.ForeignKeyConstraint(["SymbolID"], ["TradingSymbols.SymbolID"]),
        sa.PrimaryKeyConstraint("DemoTradeID"),
        sa.UniqueConstraint("IdempotencyKey", name="UQ_DemoTrades_IdempotencyKey"),
    )
    op.create_index(
        "IX_DemoTrades_PositionTicket",
        "DemoTrades",
        ["MT5PositionTicket"],
        unique=False,
    )
    op.create_index(
        "IX_DemoTrades_CreatedAtUTC",
        "DemoTrades",
        ["CreatedAtUTC"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("IX_DemoTrades_CreatedAtUTC", table_name="DemoTrades")
    op.drop_index("IX_DemoTrades_PositionTicket", table_name="DemoTrades")
    op.drop_table("DemoTrades")

