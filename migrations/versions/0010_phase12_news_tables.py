"""Phase 12 news ingestion tables

Revision ID: 0010_phase12_news_tables
Revises: 0009_phase11_second_brain
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_phase12_news_tables"
down_revision: str | None = "0009_phase11_second_brain"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "NewsEvents",
        sa.Column("NewsEventID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("EventKey", sa.NVARCHAR(length=64), nullable=False),
        sa.Column("EventTimeUTC", sa.DateTime(), nullable=False),
        sa.Column("Currency", sa.NVARCHAR(length=10), nullable=False),
        sa.Column("Title", sa.NVARCHAR(length=250), nullable=False),
        sa.Column("Impact", sa.NVARCHAR(length=16), nullable=False),
        sa.Column("Forecast", sa.Float(), nullable=True),
        sa.Column("Previous", sa.Float(), nullable=True),
        sa.Column("Actual", sa.Float(), nullable=True),
        sa.Column("SurpriseScore", sa.Float(), nullable=True),
        sa.Column("Bias", sa.NVARCHAR(length=16), nullable=False),
        sa.Column("Source", sa.NVARCHAR(length=80), nullable=False),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.Column("UpdatedAtUTC", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("NewsEventID"),
        sa.UniqueConstraint("EventKey", name="UQ_NewsEvents_EventKey"),
    )
    op.create_index("IX_NewsEvents_EventTimeUTC", "NewsEvents", ["EventTimeUTC"])

    op.create_table(
        "NewsHeadlines",
        sa.Column("HeadlineID", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("URLHash", sa.NVARCHAR(length=64), nullable=False),
        sa.Column("PublishedAtUTC", sa.DateTime(), nullable=False),
        sa.Column("FetchedAtUTC", sa.DateTime(), nullable=False),
        sa.Column("Title", sa.NVARCHAR(length=400), nullable=False),
        sa.Column("Summary", sa.Text(), nullable=True),
        sa.Column("URL", sa.NVARCHAR(length=1000), nullable=False),
        sa.Column("Source", sa.NVARCHAR(length=80), nullable=False),
        sa.Column("RelevanceScore", sa.Float(), nullable=False),
        sa.Column("SentimentScore", sa.Float(), nullable=False),
        sa.Column("Bias", sa.NVARCHAR(length=16), nullable=False),
        sa.Column("DecayHalfLifeMinutes", sa.Integer(), nullable=False),
        sa.Column("ScoredBy", sa.NVARCHAR(length=20), nullable=False),
        sa.PrimaryKeyConstraint("HeadlineID"),
        sa.UniqueConstraint("URLHash", name="UQ_NewsHeadlines_URLHash"),
    )
    op.create_index("IX_NewsHeadlines_PublishedAtUTC", "NewsHeadlines", ["PublishedAtUTC"])


def downgrade() -> None:
    op.drop_index("IX_NewsHeadlines_PublishedAtUTC", table_name="NewsHeadlines")
    op.drop_table("NewsHeadlines")
    op.drop_index("IX_NewsEvents_EventTimeUTC", table_name="NewsEvents")
    op.drop_table("NewsEvents")

