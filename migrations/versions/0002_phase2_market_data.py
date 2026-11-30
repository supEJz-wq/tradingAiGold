"""Phase 2 market data tables

Revision ID: 0002_phase2_market_data
Revises: 0001_phase1_foundation
Create Date: 2026-11-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_phase2_market_data"
down_revision: str | None = "0001_phase1_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "Brokers",
        sa.Column("BrokerID", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("BrokerName", sa.NVARCHAR(length=150), nullable=False),
        sa.Column("ServerName", sa.NVARCHAR(length=150), nullable=False),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("BrokerID"),
        sa.UniqueConstraint("BrokerName", "ServerName", name="UQ_Brokers_Name_Server"),
    )
    op.create_table(
        "TradingSymbols",
        sa.Column("SymbolID", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("BrokerID", sa.Integer(), nullable=False),
        sa.Column("SymbolName", sa.NVARCHAR(length=50), nullable=False),
        sa.Column("ContractSize", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("TickSize", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("TickValue", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("PointSize", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("Digits", sa.Integer(), nullable=False),
        sa.Column("MinLot", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("MaxLot", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("LotStep", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("TradeMode", sa.Integer(), nullable=False),
        sa.Column("UpdatedAtUTC", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["BrokerID"], ["Brokers.BrokerID"]),
        sa.PrimaryKeyConstraint("SymbolID"),
        sa.UniqueConstraint("BrokerID", "SymbolName", name="UQ_TradingSymbols_Broker_Symbol"),
    )
    op.create_table(
        "MarketCandles",
        sa.Column("CandleID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("BrokerID", sa.Integer(), nullable=False),
        sa.Column("SymbolID", sa.Integer(), nullable=False),
        sa.Column("Timeframe", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("OpenTimeUTC", sa.DateTime(), nullable=False),
        sa.Column("OpenPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("HighPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("LowPrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("ClosePrice", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("TickVolume", sa.BigInteger(), nullable=False),
        sa.Column("SpreadPoints", sa.Integer(), nullable=False),
        sa.Column("RealVolume", sa.BigInteger(), nullable=False),
        sa.Column("ImportedAtUTC", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["BrokerID"], ["Brokers.BrokerID"]),
        sa.ForeignKeyConstraint(["SymbolID"], ["TradingSymbols.SymbolID"]),
        sa.PrimaryKeyConstraint("CandleID"),
        sa.UniqueConstraint(
            "BrokerID",
            "SymbolID",
            "Timeframe",
            "OpenTimeUTC",
            name="UQ_MarketCandles_Broker_Symbol_TF_Time",
        ),
    )
    op.create_index(
        "IX_MarketCandles_Symbol_TF_Time",
        "MarketCandles",
        ["SymbolID", "Timeframe", "OpenTimeUTC"],
        unique=False,
    )
    op.create_table(
        "MarketTicks",
        sa.Column("TickID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("BrokerID", sa.Integer(), nullable=False),
        sa.Column("SymbolID", sa.Integer(), nullable=False),
        sa.Column("TickTimeUTC", sa.DateTime(), nullable=False),
        sa.Column("Bid", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("Ask", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("Last", sa.Numeric(precision=18, scale=5), nullable=False),
        sa.Column("Volume", sa.BigInteger(), nullable=False),
        sa.Column("Flags", sa.Integer(), nullable=False),
        sa.Column("ImportedAtUTC", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["BrokerID"], ["Brokers.BrokerID"]),
        sa.ForeignKeyConstraint(["SymbolID"], ["TradingSymbols.SymbolID"]),
        sa.PrimaryKeyConstraint("TickID"),
    )
    op.create_index(
        "IX_MarketTicks_Symbol_Time",
        "MarketTicks",
        ["SymbolID", "TickTimeUTC"],
        unique=False,
    )
    op.create_table(
        "DataImports",
        sa.Column("ImportID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("BrokerID", sa.Integer(), nullable=False),
        sa.Column("SymbolID", sa.Integer(), nullable=False),
        sa.Column("Timeframe", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("RangeStartUTC", sa.DateTime(), nullable=False),
        sa.Column("RangeEndUTC", sa.DateTime(), nullable=False),
        sa.Column("Status", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("RowsFetched", sa.Integer(), nullable=False),
        sa.Column("RowsInserted", sa.Integer(), nullable=False),
        sa.Column("ErrorMessage", sa.Text(), nullable=True),
        sa.Column("StartedAtUTC", sa.DateTime(), nullable=False),
        sa.Column("CompletedAtUTC", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["BrokerID"], ["Brokers.BrokerID"]),
        sa.ForeignKeyConstraint(["SymbolID"], ["TradingSymbols.SymbolID"]),
        sa.PrimaryKeyConstraint("ImportID"),
    )
    op.create_index(
        "IX_DataImports_Symbol_TF_Started",
        "DataImports",
        ["SymbolID", "Timeframe", "StartedAtUTC"],
        unique=False,
    )
    op.create_table(
        "DataQualityIssues",
        sa.Column("IssueID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ImportID", sa.BigInteger(), nullable=True),
        sa.Column("BrokerID", sa.Integer(), nullable=False),
        sa.Column("SymbolID", sa.Integer(), nullable=False),
        sa.Column("Timeframe", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("IssueType", sa.NVARCHAR(length=50), nullable=False),
        sa.Column("Severity", sa.NVARCHAR(length=20), nullable=False),
        sa.Column("CandleTimeUTC", sa.DateTime(), nullable=True),
        sa.Column("Description", sa.Text(), nullable=False),
        sa.Column("DetectedAtUTC", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["BrokerID"], ["Brokers.BrokerID"]),
        sa.ForeignKeyConstraint(["ImportID"], ["DataImports.ImportID"]),
        sa.ForeignKeyConstraint(["SymbolID"], ["TradingSymbols.SymbolID"]),
        sa.PrimaryKeyConstraint("IssueID"),
    )
    op.create_index(
        "IX_DataQualityIssues_Symbol_TF_Time",
        "DataQualityIssues",
        ["SymbolID", "Timeframe", "CandleTimeUTC"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("IX_DataQualityIssues_Symbol_TF_Time", table_name="DataQualityIssues")
    op.drop_table("DataQualityIssues")
    op.drop_index("IX_DataImports_Symbol_TF_Started", table_name="DataImports")
    op.drop_table("DataImports")
    op.drop_index("IX_MarketTicks_Symbol_Time", table_name="MarketTicks")
    op.drop_table("MarketTicks")
    op.drop_index("IX_MarketCandles_Symbol_TF_Time", table_name="MarketCandles")
    op.drop_table("MarketCandles")
    op.drop_table("TradingSymbols")
    op.drop_table("Brokers")

