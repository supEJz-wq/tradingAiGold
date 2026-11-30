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
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DemoTrade(Base):
    """Stores MT5 demo order/deal/position references, execution status, and reconciliation."""

    __tablename__ = "DemoTrades"
    __table_args__ = (
        UniqueConstraint("IdempotencyKey", name="UQ_DemoTrades_IdempotencyKey"),
        Index("IX_DemoTrades_PositionTicket", "MT5PositionTicket"),
        Index("IX_DemoTrades_CreatedAtUTC", "CreatedAtUTC"),
    )

    DemoTradeID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    SymbolID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TradingSymbols.SymbolID"), nullable=False
    )
    SignalID: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("TradingSignals.SignalID"), nullable=True
    )
    ModelVersion: Mapped[str | None] = mapped_column(NVARCHAR(100), nullable=True)
    IdempotencyKey: Mapped[str] = mapped_column(NVARCHAR(120), nullable=False)
    Direction: Mapped[str] = mapped_column(NVARCHAR(10), nullable=False)
    RequestedLotSize: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    FilledLotSize: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    RequestedPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    ExecutedPrice: Mapped[Decimal | None] = mapped_column(Numeric(18, 5), nullable=True)
    StopLossPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    TakeProfitPrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    ClosePrice: Mapped[Decimal | None] = mapped_column(Numeric(18, 5), nullable=True)
    RealizedPnL: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    MT5OrderTicket: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    MT5DealTicket: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    MT5PositionTicket: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    BrokerRetcode: Mapped[int | None] = mapped_column(Integer, nullable=True)
    BrokerMessage: Mapped[str | None] = mapped_column(NVARCHAR(500), nullable=True)
    ExecutionStatus: Mapped[str] = mapped_column(NVARCHAR(30), nullable=False)
    ReconciliationStatus: Mapped[str] = mapped_column(
        NVARCHAR(30), nullable=False, default="PENDING"
    )
    OpenedAtUTC: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )
    ClosedAtUTC: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
