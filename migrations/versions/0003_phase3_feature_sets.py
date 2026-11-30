"""Phase 3 feature sets table

Revision ID: 0003_phase3_feature_sets
Revises: 0002_phase2_market_data
Create Date: 2026-11-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_phase3_feature_sets"
down_revision: str | None = "0002_phase2_market_data"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "FeatureSets",
        sa.Column("FeatureSetID", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("Version", sa.NVARCHAR(length=50), nullable=False),
        sa.Column("Description", sa.NVARCHAR(length=500), nullable=True),
        sa.Column("FeatureListJSON", sa.Text(), nullable=False),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("FeatureSetID"),
        sa.UniqueConstraint("Version"),
    )


def downgrade() -> None:
    op.drop_table("FeatureSets")

