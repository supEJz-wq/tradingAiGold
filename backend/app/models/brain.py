from datetime import datetime, timezone

from sqlalchemy import (
    NVARCHAR,
    BigInteger,
    DateTime,
    Float,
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


class BrainNode(Base):
    """A node in the Second Brain graph: strategy, technique, concept, or evidence source.

    Only strategies/techniques with proven positive evidence may carry
    ``Status='WIN'`` (enforced by ``BrainService``); everything else lives as
    a dim CANDIDATE until it earns its glow.
    """

    __tablename__ = "BrainNodes"
    __table_args__ = (
        UniqueConstraint("Title", name="UQ_BrainNodes_Title"),
        Index("IX_BrainNodes_Status_Kind", "Status", "Kind"),
    )

    BrainNodeID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    Title: Mapped[str] = mapped_column(NVARCHAR(200), nullable=False)
    Kind: Mapped[str] = mapped_column(NVARCHAR(30), nullable=False, default="TECHNIQUE")
    Status: Mapped[str] = mapped_column(NVARCHAR(20), nullable=False, default="CANDIDATE")
    Direction: Mapped[str] = mapped_column(NVARCHAR(10), nullable=False, default="BOTH")
    Timeframe: Mapped[str | None] = mapped_column(NVARCHAR(20), nullable=True)
    Session: Mapped[str | None] = mapped_column(NVARCHAR(50), nullable=True)
    RulesText: Mapped[str | None] = mapped_column(Text, nullable=True)
    TagsJSON: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    SourceType: Mapped[str] = mapped_column(NVARCHAR(30), nullable=False, default="MANUAL")
    SourceRef: Mapped[str | None] = mapped_column(NVARCHAR(200), nullable=True)
    TradeCount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    WinRate: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    ExpectancyR: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    ProfitFactor: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    NetReturnR: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    Strength: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    PosX: Mapped[float | None] = mapped_column(Float, nullable=True)
    PosY: Mapped[float | None] = mapped_column(Float, nullable=True)
    Notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
    UpdatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now, onupdate=utc_now
    )


class BrainLink(Base):
    """Synaptic edge between two brain nodes."""

    __tablename__ = "BrainLinks"
    __table_args__ = (
        UniqueConstraint(
            "SourceNodeID", "TargetNodeID", "Relation", name="UQ_BrainLinks_S_T_R"
        ),
        Index("IX_BrainLinks_TargetNodeID", "TargetNodeID"),
    )

    BrainLinkID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    SourceNodeID: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("BrainNodes.BrainNodeID"), nullable=False
    )
    TargetNodeID: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("BrainNodes.BrainNodeID"), nullable=False
    )
    Relation: Mapped[str] = mapped_column(NVARCHAR(40), nullable=False, default="LINKS_TO")
    Weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
