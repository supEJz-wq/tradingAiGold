from datetime import datetime, timezone

from sqlalchemy import NVARCHAR, BigInteger, DateTime, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RiskEvent(Base):
    """Stores rejected trades, triggered risk limits, and emergency stop events."""

    __tablename__ = "RiskEvents"
    __table_args__ = (
        Index("IX_RiskEvents_CreatedAtUTC", "CreatedAtUTC"),
        Index("IX_RiskEvents_IdempotencyKey", "IdempotencyKey"),
    )

    EventID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    EventType: Mapped[str] = mapped_column(NVARCHAR(40), nullable=False)
    Severity: Mapped[str] = mapped_column(NVARCHAR(20), nullable=False)
    RuleCode: Mapped[str] = mapped_column(NVARCHAR(60), nullable=False)
    SymbolName: Mapped[str | None] = mapped_column(NVARCHAR(50), nullable=True)
    IdempotencyKey: Mapped[str | None] = mapped_column(NVARCHAR(120), nullable=True)
    DetailsJSON: Mapped[str] = mapped_column(Text, nullable=False)
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
