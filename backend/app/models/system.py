from datetime import datetime, timezone

from sqlalchemy import NVARCHAR, BigInteger, DateTime, Index, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AppSetting(Base):
    """Local application settings stored in GoldAI_DB."""

    __tablename__ = "AppSettings"

    SettingKey: Mapped[str] = mapped_column(NVARCHAR(100), primary_key=True)
    SettingValue: Mapped[str] = mapped_column(Text, nullable=False)
    Description: Mapped[str | None] = mapped_column(NVARCHAR(500), nullable=True)
    UpdatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class SystemLog(Base):
    """Application events and operational errors stored in GoldAI_DB."""

    __tablename__ = "SystemLogs"
    __table_args__ = (Index("IX_SystemLogs_CreatedAtUTC", "CreatedAtUTC"),)

    LogID: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    Level: Mapped[str] = mapped_column(NVARCHAR(20), nullable=False)
    Source: Mapped[str] = mapped_column(NVARCHAR(100), nullable=False)
    Message: Mapped[str] = mapped_column(Text, nullable=False)
    Details: Mapped[str | None] = mapped_column(Text, nullable=True)
    CreatedAtUTC: Mapped[datetime] = mapped_column(
        DateTime(timezone=False),
        nullable=False,
        default=utc_now,
    )
