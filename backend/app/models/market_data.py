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
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Broker(Base):
    """Stores broker and MT5 server metadata."""

    __tablename__ = "Brokers"
    __table_args__ = (
        UniqueConstraint("BrokerName", "ServerName", name="UQ_Brokers_Name_Server"),
    )

    BrokerID: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    BrokerName: Mapped[str] = mapped_column(NVARCHAR(150), nullable=False)
    ServerName: Mapped[str] = mapped_column(NVARCHAR(150), nullable=False)
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )


class TradingSymbol(Base):
    """Stores broker-specific XAU/USD symbol specifications."""

    __tablename__ = "TradingSymbols"
    __table_args__ = (
        UniqueConstraint("BrokerID", "SymbolName", name="UQ_TradingSymbols_Broker_Symbol"),
    )

    SymbolID: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    BrokerID: Mapped[int] = mapped_column(
        Integer, ForeignKey("Brokers.BrokerID"), nullable=False
    )
    SymbolName: Mapped[str] = mapped_column(NVARCHAR(50), nullable=False)
    ContractSize: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    TickSize: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    TickValue: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    PointSize: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    Digits: Mapped[int] = mapped_column(Integer, nullable=False)
    MinLot: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    MaxLot: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    LotStep: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    TradeMode: Mapped[int] = mapped_column(Integer, nullable=False)
    UpdatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now, onupdate=utc_now
    )


class MarketCandle(Base):
    """Stores historical OHLCV market candles in UTC."""

    __tablename__ = "MarketCandles"
    __table_args__ = (
        UniqueConstraint(
            "BrokerID",
            "SymbolID",
            "Timeframe",
            "OpenTimeUTC",
            name="UQ_MarketCandles_Broker_Symbol_TF_Time",
        ),
        Index("IX_MarketCandles_Symbol_TF_Time", "SymbolID", "Timeframe", "OpenTimeUTC"),
    )

    CandleID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    BrokerID: Mapped[int] = mapped_column(
        Integer, ForeignKey("Brokers.BrokerID"), nullable=False
    )
    SymbolID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TradingSymbols.SymbolID"), nullable=False
    )
    Timeframe: Mapped[str] = mapped_column(NVARCHAR(10), nullable=False)
    OpenTimeUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    OpenPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    HighPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    LowPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    ClosePrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    TickVolume: Mapped[int] = mapped_column(BigInteger, nullable=False)
    SpreadPoints: Mapped[int] = mapped_column(Integer, nullable=False)
    RealVolume: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    ImportedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )


class MarketTick(Base):
    """Stores optional historical bid/ask ticks when available."""

    __tablename__ = "MarketTicks"
    __table_args__ = (
        Index("IX_MarketTicks_Symbol_Time", "SymbolID", "TickTimeUTC"),
    )

    TickID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    BrokerID: Mapped[int] = mapped_column(
        Integer, ForeignKey("Brokers.BrokerID"), nullable=False
    )
    SymbolID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TradingSymbols.SymbolID"), nullable=False
    )
    TickTimeUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    Bid: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    Ask: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    Last: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False, default=Decimal("0"))
    Volume: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    Flags: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ImportedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )


class DataImport(Base):
    """Stores market data import jobs, ranges, counts, and errors."""

    __tablename__ = "DataImports"
    __table_args__ = (
        Index("IX_DataImports_Symbol_TF_Started", "SymbolID", "Timeframe", "StartedAtUTC"),
    )

    ImportID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    BrokerID: Mapped[int] = mapped_column(
        Integer, ForeignKey("Brokers.BrokerID"), nullable=False
    )
    SymbolID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TradingSymbols.SymbolID"), nullable=False
    )
    Timeframe: Mapped[str] = mapped_column(NVARCHAR(10), nullable=False)
    RangeStartUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    RangeEndUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    Status: Mapped[str] = mapped_column(NVARCHAR(30), nullable=False)
    RowsFetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    RowsInserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ErrorMessage: Mapped[str | None] = mapped_column(Text, nullable=True)
    StartedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
    CompletedAtUTC: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )


class DataQualityIssue(Base):
    """Stores detected candle/tick data-quality issues."""

    __tablename__ = "DataQualityIssues"
    __table_args__ = (
        Index("IX_DataQualityIssues_Symbol_TF_Time", "SymbolID", "Timeframe", "CandleTimeUTC"),
    )

    IssueID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ImportID: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("DataImports.ImportID"), nullable=True
    )
    BrokerID: Mapped[int] = mapped_column(
        Integer, ForeignKey("Brokers.BrokerID"), nullable=False
    )
    SymbolID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TradingSymbols.SymbolID"), nullable=False
    )
    Timeframe: Mapped[str] = mapped_column(NVARCHAR(10), nullable=False)
    IssueType: Mapped[str] = mapped_column(NVARCHAR(50), nullable=False)
    Severity: Mapped[str] = mapped_column(NVARCHAR(20), nullable=False)
    CandleTimeUTC: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )
    Description: Mapped[str] = mapped_column(Text, nullable=False)
    DetectedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
