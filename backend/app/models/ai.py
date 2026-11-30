from datetime import datetime, timezone

from sqlalchemy import NVARCHAR, Boolean, DateTime, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class FeatureSet(Base):
    """Stores feature definitions and version metadata."""

    __tablename__ = "FeatureSets"

    FeatureSetID: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    Version: Mapped[str] = mapped_column(NVARCHAR(50), nullable=False, unique=True)
    Description: Mapped[str | None] = mapped_column(NVARCHAR(500), nullable=True)
    FeatureListJSON: Mapped[str] = mapped_column(Text, nullable=False)
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )


class TrainingSession(Base):
    """Stores AI training experiment metadata, splits, hyperparameters, and metrics."""

    __tablename__ = "TrainingSessions"
    __table_args__ = (
        Index("IX_TrainingSessions_Symbol_Started", "SymbolID", "StartedAtUTC"),
    )

    SessionID: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    SymbolID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TradingSymbols.SymbolID"), nullable=False
    )
    FeatureSetID: Mapped[int] = mapped_column(
        Integer, ForeignKey("FeatureSets.FeatureSetID"), nullable=False
    )
    ModelType: Mapped[str] = mapped_column(NVARCHAR(50), nullable=False)
    FeatureScope: Mapped[str] = mapped_column(NVARCHAR(20), nullable=False)
    DatasetVersion: Mapped[str] = mapped_column(NVARCHAR(100), nullable=False)
    TrainStartUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    TrainEndUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    ValStartUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    ValEndUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    TestStartUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    TestEndUTC: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    HyperparametersJSON: Mapped[str] = mapped_column(Text, nullable=False)
    MetricsJSON: Mapped[str | None] = mapped_column(Text, nullable=True)
    Status: Mapped[str] = mapped_column(NVARCHAR(30), nullable=False, default="RUNNING")
    ErrorMessage: Mapped[str | None] = mapped_column(Text, nullable=True)
    StartedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
    CompletedAtUTC: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )


class AIModel(Base):
    """Stores versioned trained models and manual approval status."""

    __tablename__ = "AIModels"

    ModelID: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    SessionID: Mapped[int] = mapped_column(
        Integer, ForeignKey("TrainingSessions.SessionID"), nullable=False
    )
    FeatureSetID: Mapped[int] = mapped_column(
        Integer, ForeignKey("FeatureSets.FeatureSetID"), nullable=False
    )
    ModelName: Mapped[str] = mapped_column(NVARCHAR(100), nullable=False)
    ModelVersion: Mapped[str] = mapped_column(NVARCHAR(100), nullable=False, unique=True)
    ModelType: Mapped[str] = mapped_column(NVARCHAR(50), nullable=False)
    FeatureScope: Mapped[str] = mapped_column(NVARCHAR(20), nullable=False)
    ArtifactPath: Mapped[str] = mapped_column(NVARCHAR(500), nullable=False)
    MetricsJSON: Mapped[str] = mapped_column(Text, nullable=False)
    ApprovalStatus: Mapped[str] = mapped_column(
        NVARCHAR(30), nullable=False, default="PENDING_REVIEW"
    )
    IsActive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ApprovedAtUTC: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), nullable=False, default=utc_now
    )
