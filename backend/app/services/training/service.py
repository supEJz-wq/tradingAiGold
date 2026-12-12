import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select, true
from sqlalchemy.orm import Session

from ai.features.pipeline import build_multi_timeframe_features
from ai.labeling.triple_barrier import label_triple_barrier
from ai.registry.artifact_store import save_model_bundle
from ai.training.trainer import train_and_evaluate
from app.core.config import ROOT_DIR
from app.models.ai import AIModel, TrainingSession
from app.services.analysis.service import TIMEFRAMES, AnalysisService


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
        max_candles: int = 200_000,
        refit_on_all: bool = False,
    ) -> tuple[TrainingSession, AIModel]:
        """Execute training synchronously inside the caller's session (used by worker/tests).

        A ``RUNNING`` session row is committed up front so the UI can show live
        progress, then updated to ``COMPLETED`` or ``FAILED`` (with the error
        message) when the work finishes.
        """
        analysis = AnalysisService(db=self.db)
        feature_set = analysis.ensure_feature_set_registered()

        started_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        session_row = TrainingSession(
            SymbolID=symbol_id,
            FeatureSetID=feature_set.FeatureSetID,
            ModelType=model_type,
            FeatureScope=feature_scope,
            DatasetVersion=dataset_version,
            # Split bounds are filled in when training completes; NOT NULL columns
            # need a temporary value while the session is RUNNING.
            TrainStartUTC=started_utc,
            TrainEndUTC=started_utc,
            ValStartUTC=started_utc,
            ValEndUTC=started_utc,
            TestStartUTC=started_utc,
            TestEndUTC=started_utc,
            HyperparametersJSON=json.dumps(hyperparameters or {}),
            MetricsJSON=None,
            Status="RUNNING",
            StartedAtUTC=started_utc,
            CompletedAtUTC=None,
        )
        self.db.add(session_row)
        # Commit so the RUNNING row is visible to the polling sessions endpoint.
        self.db.commit()
        session_id = session_row.SessionID

        try:
            candles_by_tf = {
                tf: analysis.load_candles_df(
                    symbol_id=symbol_id, timeframe=tf, limit=max_candles
                )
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
                refit_on_all=refit_on_all,
            )

            completed_utc = datetime.now(timezone.utc).replace(tzinfo=None)
            session_row.TrainStartUTC = outcome.train_start_utc
            session_row.TrainEndUTC = outcome.train_end_utc
            session_row.ValStartUTC = outcome.val_start_utc
            session_row.ValEndUTC = outcome.val_end_utc
            session_row.TestStartUTC = outcome.test_start_utc
            session_row.TestEndUTC = outcome.test_end_utc
            session_row.HyperparametersJSON = json.dumps(
                {**outcome.hyperparameters, "refit_on_all": outcome.refit_on_all}
            )
            session_row.MetricsJSON = json.dumps(outcome.metrics)
            session_row.Status = "COMPLETED"
            session_row.CompletedAtUTC = completed_utc

            model_version = (
                f"goldai_{model_type}_{feature_scope.lower()}_"
                f"s{session_id}_{completed_utc.strftime('%Y%m%d%H%M%S')}"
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
                    "buy_threshold": outcome.buy_threshold,
                    "sell_threshold": outcome.sell_threshold,
                    "prob_margin": outcome.prob_margin,
                    "calibrated": outcome.calibrated,
                },
            )

            # Never auto-activate newly trained models.
            model_row = AIModel(
                SessionID=session_id,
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
        except Exception as exc:
            self.db.rollback()
            failed_row = self.db.get(TrainingSession, session_id)
            if failed_row is not None:
                failed_row.Status = "FAILED"
                failed_row.ErrorMessage = str(exc)[:4000]
                failed_row.CompletedAtUTC = datetime.now(timezone.utc).replace(tzinfo=None)
                self.db.commit()
            raise

    def approve_model(self, model_id: int) -> AIModel:
        """Manually approve and activate a trained model (deactivating any prior active model)."""
        target = self.db.scalar(select(AIModel).where(AIModel.ModelID == model_id))
        if target is None:
            raise LookupError(f"AIModel {model_id} not found.")

        currently_active = self.db.scalars(
            select(AIModel).where(AIModel.IsActive == true())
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
