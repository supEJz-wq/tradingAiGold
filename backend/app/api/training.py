import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, get_db
from app.models.ai import AIModel, TrainingSession
from app.schemas.training import (
    AIModelResponse,
    TrainingSessionResponse,
    TrainingStartRequest,
)
from app.services.training.service import TrainingService

logger = logging.getLogger(__name__)
router = APIRouter(tags=["AI Training & Models"])


def _to_session_response(row: TrainingSession) -> TrainingSessionResponse:
    return TrainingSessionResponse(
        session_id=row.SessionID,
        symbol_id=row.SymbolID,
        feature_set_id=row.FeatureSetID,
        model_type=row.ModelType,
        feature_scope=row.FeatureScope,
        dataset_version=row.DatasetVersion,
        status=row.Status,
        metrics=json.loads(row.MetricsJSON) if row.MetricsJSON else None,
        error_message=row.ErrorMessage,
        started_at_utc=row.StartedAtUTC,
        completed_at_utc=row.CompletedAtUTC,
    )


def _to_model_response(row: AIModel) -> AIModelResponse:
    return AIModelResponse(
        model_id=row.ModelID,
        session_id=row.SessionID,
        feature_set_id=row.FeatureSetID,
        model_name=row.ModelName,
        model_version=row.ModelVersion,
        model_type=row.ModelType,
        feature_scope=row.FeatureScope,
        artifact_path=row.ArtifactPath,
        metrics=json.loads(row.MetricsJSON),
        approval_status=row.ApprovalStatus,
        is_active=row.IsActive,
        approved_at_utc=row.ApprovedAtUTC,
        created_at_utc=row.CreatedAtUTC,
    )


def _background_train(req: TrainingStartRequest) -> None:
    db = SessionLocal()
    try:
        TrainingService(db=db).run_training_sync(
            symbol_id=req.symbol_id,
            model_type=req.model_type,
            feature_scope=req.feature_scope,
            dataset_version=req.dataset_version,
            horizon_bars=req.horizon_bars,
            tp_atr_mult=req.tp_atr_mult,
            sl_atr_mult=req.sl_atr_mult,
            hyperparameters=req.hyperparameters,
            refit_on_all=req.refit_on_all,
        )
    except Exception as exc:
        logger.exception("Background training failed: %s", exc)
    finally:
        db.close()


@router.post("/training/start", status_code=status.HTTP_202_ACCEPTED)
def start_training_job(
    request: TrainingStartRequest,
    background_tasks: BackgroundTasks,
) -> dict[str, str]:
    """Queue a non-blocking AI model training job."""
    background_tasks.add_task(_background_train, request)
    return {
        "status": "accepted",
        "message": (
            f"Queued {request.model_type} ({request.feature_scope}) training job "
            f"for symbol_id={request.symbol_id}."
        ),
    }


@router.get("/training/sessions", response_model=list[TrainingSessionResponse])
def list_training_sessions(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[TrainingSessionResponse]:
    rows = db.scalars(
        select(TrainingSession).order_by(TrainingSession.StartedAtUTC.desc()).limit(limit)
    ).all()
    return [_to_session_response(r) for r in rows]


@router.get("/models", response_model=list[AIModelResponse])
def list_models(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AIModelResponse]:
    rows = db.scalars(
        select(AIModel).order_by(AIModel.CreatedAtUTC.desc()).limit(limit)
    ).all()
    return [_to_model_response(r) for r in rows]


@router.post("/models/{model_id}/approve", response_model=AIModelResponse)
def approve_model(
    model_id: int,
    db: Session = Depends(get_db),
) -> AIModelResponse:
    """Manually approve and activate a trained model."""
    try:
        model = TrainingService(db=db).approve_model(model_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_model_response(model)


@router.post("/models/{model_id}/reject", response_model=AIModelResponse)
def reject_model(
    model_id: int,
    db: Session = Depends(get_db),
) -> AIModelResponse:
    """Manually reject a trained model."""
    try:
        model = TrainingService(db=db).reject_model(model_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_model_response(model)

