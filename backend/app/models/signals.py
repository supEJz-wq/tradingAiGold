from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    NVARCHAR,
    BigInteger,
    Boolean,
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


class TradingSignal(Base):
    """Stores generated M15 AI predictions, probabilities, and risk eligibility."""

    __tablename__ = "TradingSignals"
    __table_args__ = (
        UniqueConstraint(
            "SymbolID",
            "ModelID",
            "DecisionTimeframe",
            "CandleOpenTimeUTC",
            name="UQ_TradingSignals_Symbol_Model_TF_Candle",
        ),
        Index("IX_TradingSignals_Symbol_PredTime", "SymbolID", "PredictionTimeUTC"),
    )

    SignalID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    SymbolID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TradingSymbols.SymbolID"), nullable=False
    )
    ModelID: Mapped[int] = mapped_column(
        Integer, ForeignKey("AIModels.ModelID"), nullable=False
    )
    ModelVersion: Mapped[str] = mapped_column(NVARCHAR(100), nullable=False)
    DecisionTimeframe: Mapped[str] = mapped_column(
        NVARCHAR(10), nullable=False, default="M15"
    )
    CandleOpenTimeUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False
    )
    PredictionTimeUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
    ReferencePrice: Mapped[Decimal] = mapped_column(Numeric(18, 5), nullable=False)
    SpreadPoints: Mapped[int] = mapped_column(Integer, nullable=False)
    BuyProbability: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    SellProbability: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    HoldProbability: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    FinalSignal: Mapped[str] = mapped_column(NVARCHAR(10), nullable=False)
    SignalStatus: Mapped[str] = mapped_column(NVARCHAR(30), nullable=False)
    RiskEligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    EligibilityNote: Mapped[str | None] = mapped_column(NVARCHAR(500), nullable=True)
