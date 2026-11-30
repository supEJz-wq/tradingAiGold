from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    NVARCHAR,
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class BacktestRun(Base):
    """Stores historical backtest run configurations, metrics, and equity curves."""

    __tablename__ = "BacktestRuns"
    __table_args__ = (
        Index("IX_BacktestRuns_Symbol_Created", "SymbolID", "CreatedAtUTC"),
    )

    RunID: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    SymbolID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TradingSymbols.SymbolID"), nullable=False
    )
    ModelID: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("AIModels.ModelID"), nullable=True
    )
    StrategyName: Mapped[str] = mapped_column(NVARCHAR(100), nullable=False)
    DatasetVersion: Mapped[str] = mapped_column(NVARCHAR(100), nullable=False)
    StartUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    EndUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    InitialBalance: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    FinalBalance: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    ConfigJSON: Mapped[str] = mapped_column(Text, nullable=False)
    MetricsJSON: Mapped[str] = mapped_column(Text, nullable=False)
    EquityCurveJSON: Mapped[str] = mapped_column(Text, nullable=False)
    Status: Mapped[str] = mapped_column(NVARCHAR(30), nullable=False, default="COMPLETED")
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )


class BacktestTrade(Base):
    """Stores simulated trades executed during a backtest run."""

    __tablename__ = "BacktestTrades"
    __table_args__ = (
        Index("IX_BacktestTrades_RunID_EntryTime", "RunID", "EntryTimeUTC"),
    )

    TradeID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    RunID: Mapped[int] = mapped_column(
        Integer, ForeignKey("BacktestRuns.RunID"), nullable=False
    )
    Direction: Mapped[str] = mapped_column(NVARCHAR(10), nullable=False)
    SignalTimeUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    EntryTimeUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    ExitTimeUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    EntryPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    ExitPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    StopLossPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    TakeProfitPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    LotSize: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    SpreadCost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    SlippageCost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    CommissionCost: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    GrossPnL: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    NetPnL: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    ExitReason: Mapped[str] = mapped_column(NVARCHAR(30), nullable=False)
