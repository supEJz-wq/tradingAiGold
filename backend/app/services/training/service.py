import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT_DIR
from app.models.ai import AIModel, TrainingSession
from app.services.analysis.service import TIMEFRAMES, AnalysisService

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ai.features.pipeline import build_multi_timeframe_features  # noqa: E402
from ai.labeling.triple_barrier import label_triple_barrier  # noqa: E402
from ai.registry.artifact_store import save_model_bundle  # noqa: E402
from ai.training.trainer import train_and_evaluate  # noqa: E402


class TrainingService:
    """Orchestrates non-blocking AI training sessions and manual model approval."""

    def __init__(self, db: Session, storage_root: Path | None = None) -> None:
        self.db = db
        self.storage_root = storage_root or (Path(ROOT_DIR) / "storage" / "models")

    def run_training_sync(
        self,
        symbol_id: int,
        model_type: str = "xgboost",
        feature_scope: str = "MTF",
        dataset_version: str = "xauusd_m15_v1",
        horizon_bars: int = 16,
        tp_atr_mult: float = 1.5,
        sl_atr_mult: float = 1.0,
        hyperparameters: dict[str, Any] | None = None,
    ) -> tuple[TrainingSession, AIModel]:
        """Execute training synchronously inside the caller's session (used by worker/tests)."""
        analysis = AnalysisService(db=self.db)
        feature_set = analysis.ensure_feature_set_registered()

        candles_by_tf = {
            tf: analysis.load_candles_df(symbol_id=symbol_id, timeframe=tf, limit=10000)
            for tf in TIMEFRAMES
        }
        mtf_df = build_multi_timeframe_features(candles_by_tf)
        if mtf_df.empty:
            raise ValueError(f"No M15 candles available for symbol_id={symbol_id}.")

        labeled_df = label_triple_barrier(
            mtf_df,
            horizon_bars=horizon_bars,
            tp_atr_mult=tp_atr_mult,
            sl_atr_mult=sl_atr_mult,
        )
        outcome = train_and_evaluate(
            labeled_df=labeled_df,
            model_type=model_type,
            feature_scope=feature_scope,
            embargo_bars=horizon_bars,
            hyperparameters=hyperparameters,
        )

        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        session_row = TrainingSession(
            SymbolID=symbol_id,
            FeatureSetID=feature_set.FeatureSetID,
            ModelType=model_type,
            FeatureScope=feature_scope,
            DatasetVersion=dataset_version,
            TrainStartUTC=outcome.train_start_utc,
            TrainEndUTC=outcome.train_end_utc,
            ValStartUTC=outcome.val_start_utc,
            ValEndUTC=outcome.val_end_utc,
            TestStartUTC=outcome.test_start_utc,
            TestEndUTC=outcome.test_end_utc,
            HyperparametersJSON=json.dumps(outcome.hyperparameters),
            MetricsJSON=json.dumps(outcome.metrics),
            Status="COMPLETED",
            StartedAtUTC=now_utc,
            CompletedAtUTC=now_utc,
        )
        self.db.add(session_row)
        self.db.flush()

        model_version = (
            f"goldai_{model_type}_{feature_scope.lower()}_"
            f"s{session_row.SessionID}_{now_utc.strftime('%Y%m%d%H%M%S')}"
        )
        artifact_path = save_model_bundle(
            storage_root=self.storage_root,
            model_version=model_version,
            bundle={
                "model": outcome.model,
                "feature_names": outcome.feature_names,
                "feature_set_version": outcome.feature_set_version,
                "model_type": model_type,
                "feature_scope": feature_scope,
                "model_version": model_version,
            },
        )

        # Never auto-activate newly trained models.
        model_row = AIModel(
            SessionID=session_row.SessionID,
            FeatureSetID=feature_set.FeatureSetID,
            ModelName=f"GoldAI {model_type} ({feature_scope})",
            ModelVersion=model_version,
            ModelType=model_type,
            FeatureScope=feature_scope,
            ArtifactPath=str(artifact_path),
            MetricsJSON=json.dumps(outcome.metrics),
            ApprovalStatus="PENDING_REVIEW",
            IsActive=False,
        )
        self.db.add(model_row)
        self.db.commit()
        return session_row, model_row

    def approve_model(self, model_id: int) -> AIModel:
        """Manually approve and activate a trained model (deactivating any prior active model)."""
        target = self.db.scalar(select(AIModel).where(AIModel.ModelID == model_id))
        if target is None:
            raise LookupError(f"AIModel {model_id} not found.")

        currently_active = self.db.scalars(
            select(AIModel).where(AIModel.IsActive == True)  # noqa: E712
        ).all()
        for active in currently_active:
            active.IsActive = False

        target.ApprovalStatus = "APPROVED"
        target.IsActive = True
        target.ApprovedAtUTC = datetime.now(timezone.utc).replace(tzinfo=None)
        self.db.commit()
        return target

    def reject_model(self, model_id: int) -> AIModel:
        """Reject a trained model and ensure it is inactive."""
        target = self.db.scalar(select(AIModel).where(AIModel.ModelID == model_id))
        if target is None:
            raise LookupError(f"AIModel {model_id} not found.")

        target.ApprovalStatus = "REJECTED"
        target.IsActive = False
        self.db.commit()
        return target
