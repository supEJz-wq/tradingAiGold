"""Phase 4 AI training sessions and models tables

Revision ID: 0004_phase4_ai_training
Revises: 0003_phase3_feature_sets
Create Date: 2026-11-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_phase4_ai_training"
down_revision: str | None = "0003_phase3_feature_sets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "TrainingSessions",
        sa.Column("SessionID", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("SymbolID", sa.Integer(), nullable=False),
        sa.Column("FeatureSetID", sa.Integer(), nullable=False),
        sa.Column("ModelType", sa.NVARCHAR(length=50), nullable=False),
        sa.Column("FeatureScope", sa.NVARCHAR(length=20), nullable=False),
        sa.Column("DatasetVersion", sa.NVARCHAR(length=100), nullable=False),
        sa.Column("TrainStartUTC", sa.DateTime(), nullable=False),
        sa.Column("TrainEndUTC", sa.DateTime(), nullable=False),
        sa.Column("ValStartUTC", sa.DateTime(), nullable=False),
        sa.Column("ValEndUTC", sa.DateTime(), nullable=False),
        sa.Column("TestStartUTC", sa.DateTime(), nullable=False),
        sa.Column("TestEndUTC", sa.DateTime(), nullable=False),
        sa.Column("HyperparametersJSON", sa.Text(), nullable=False),
        sa.Column("MetricsJSON", sa.Text(), nullable=True),
        sa.Column("Status", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("ErrorMessage", sa.Text(), nullable=True),
        sa.Column("StartedAtUTC", sa.DateTime(), nullable=False),
        sa.Column("CompletedAtUTC", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["FeatureSetID"], ["FeatureSets.FeatureSetID"]),
        sa.ForeignKeyConstraint(["SymbolID"], ["TradingSymbols.SymbolID"]),
        sa.PrimaryKeyConstraint("SessionID"),
    )
    op.create_index(
        "IX_TrainingSessions_Symbol_Started",
        "TrainingSessions",
        ["SymbolID", "StartedAtUTC"],
        unique=False,
    )
    op.create_table(
        "AIModels",
        sa.Column("ModelID", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("SessionID", sa.Integer(), nullable=False),
        sa.Column("FeatureSetID", sa.Integer(), nullable=False),
        sa.Column("ModelName", sa.NVARCHAR(length=100), nullable=False),
        sa.Column("ModelVersion", sa.NVARCHAR(length=100), nullable=False),
        sa.Column("ModelType", sa.NVARCHAR(length=50), nullable=False),
        sa.Column("FeatureScope", sa.NVARCHAR(length=20), nullable=False),
        sa.Column("ArtifactPath", sa.NVARCHAR(length=500), nullable=False),
        sa.Column("MetricsJSON", sa.Text(), nullable=False),
        sa.Column("ApprovalStatus", sa.NVARCHAR(length=30), nullable=False),
        sa.Column("IsActive", sa.Boolean(), nullable=False),
        sa.Column("ApprovedAtUTC", sa.DateTime(), nullable=True),
        sa.Column("CreatedAtUTC", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["FeatureSetID"], ["FeatureSets.FeatureSetID"]),
        sa.ForeignKeyConstraint(["SessionID"], ["TrainingSessions.SessionID"]),
        sa.PrimaryKeyConstraint("ModelID"),
        sa.UniqueConstraint("ModelVersion"),
    )


def downgrade() -> None:
    op.drop_table("AIModels")
    op.drop_index("IX_TrainingSessions_Symbol_Started", table_name="TrainingSessions")
    op.drop_table("TrainingSessions")

