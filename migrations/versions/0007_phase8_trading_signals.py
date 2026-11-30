"""Phase 8 trading signals table

Revision ID: 0007_phase8_trading_signals
Revises: 0006_phase6_risk_management
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_phase8_trading_signals"
down_revision: str | None = "0006_phase6_risk_management"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "TradingSignals",
        sa.Column("SignalID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("SymbolID", sa.Integer(), nullable=False),
        sa.Column("ModelID", sa.Integer(), nullable=False),
        sa.Column("ModelVersion", sa.NVARCHAR(length=100), nullable=False),
        sa.Column("DecisionTimeframe", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("CandleOpenTimeUTC", sa.DateTime(), nullable=False),
        sa.Column("PredictionTimeUTC", sa.DateTime(), nullable=False),
        sa.Column("ReferencePrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("SpreadPoints", sa.Integer(), nullable=False),
        sa.Column("BuyProbability", sa.Numeric(precision=8, scale=6), nullable=False),
        sa.Column("SellProbability", sa.Numeric(precision=8, scale=6), nullable=False),
        sa.Column("HoldProbability", sa.Numeric(precision=8, scale=6), nullable=False),
        sa.Column("FinalSignal", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("SignalStatus", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("RiskEligible", sa.Boolean(), nullable=False),
        sa.Column("EligibilityNote", sa.NVARCHAR(length=500), nullable=True),
        sa.ForeignKeyConstraint(["ModelID"], ["AIModels.ModelID"]),
        sa.ForeignKeyConstraint(["SymbolID"], ["TradingSymbols.SymbolID"]),
        sa.PrimaryKeyConstraint("SignalID"),
        sa.UniqueConstraint(
            "SymbolID",
            "ModelID",
            "DecisionTimeframe",
            "CandleOpenTimeUTC",
            name="UQ_TradingSignals_Symbol_Model_TF_Candle",
        ),
    )
    op.create_index(
        "IX_TradingSignals_Symbol_PredTime",
        "TradingSignals",
        ["SymbolID", "PredictionTimeUTC"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("IX_TradingSignals_Symbol_PredTime", table_name="TradingSignals")
    op.drop_table("TradingSignals")

