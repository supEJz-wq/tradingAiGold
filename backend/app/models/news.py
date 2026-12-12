from datetime import datetime, timezone

from sqlalchemy import (
    NVARCHAR,
    BigInteger,
    DateTime,
    Float,
    Index,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class NewsEvent(Base):
    """Scheduled macroeconomic event (FOMC, CPI, NFP, etc.) stored without lookahead."""

    __tablename__ = "NewsEvents"
    __table_args__ = (
        UniqueConstraint("EventKey", name="UQ_NewsEvents_EventKey"),
        Index("IX_NewsEvents_EventTimeUTC", "EventTimeUTC"),
    )

    NewsEventID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    EventKey: Mapped[str] = mapped_column(NVARCHAR(64), nullable=False)
    EventTimeUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    Currency: Mapped[str] = mapped_column(NVARCHAR(10), nullable=False, default="USD")
    Title: Mapped[str] = mapped_column(NVARCHAR(250), nullable=False)
    Impact: Mapped[str] = mapped_column(NVARCHAR(16), nullable=False, default="MEDIUM")
    Forecast: Mapped[float | None] = mapped_column(Float, nullable=True)
    Previous: Mapped[float | None] = mapped_column(Float, nullable=True)
    Actual: Mapped[float | None] = mapped_column(Float, nullable=True)
    SurpriseScore: Mapped[float | None] = mapped_column(Float, nullable=True)
    Bias: Mapped[str] = mapped_column(NVARCHAR(16), nullable=False, default="NEUTRAL")
    Source: Mapped[str] = mapped_column(NVARCHAR(80), nullable=False, default="UNKNOWN")
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
    UpdatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now, onupdate=utc_now
    )


class NewsHeadline(Base):
    """Fetched news headline (RSS / GDELT / API) deduplicated by URLHash."""

    __tablename__ = "NewsHeadlines"
    __table_args__ = (
        UniqueConstraint("URLHash", name="UQ_NewsHeadlines_URLHash"),
        Index("IX_NewsHeadlines_PublishedAtUTC", "PublishedAtUTC"),
    )

    HeadlineID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    URLHash: Mapped[str] = mapped_column(NVARCHAR(64), nullable=False)
    PublishedAtUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    FetchedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
    Title: Mapped[str] = mapped_column(NVARCHAR(400), nullable=False)
    Summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    URL: Mapped[str] = mapped_column(NVARCHAR(1000), nullable=False)
    Source: Mapped[str] = mapped_column(NVARCHAR(80), nullable=False)
    RelevanceScore: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    SentimentScore: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    Bias: Mapped[str] = mapped_column(NVARCHAR(16), nullable=False, default="NEUTRAL")
    DecayHalfLifeMinutes: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    ScoredBy: Mapped[str] = mapped_column(NVARCHAR(20), nullable=False, default="UNSCORED")

