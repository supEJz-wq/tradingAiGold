from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ModelTypeLiteral = Literal["rule_based", "logistic_regression", "xgboost"]
FeatureScopeLiteral = Literal["M15_ONLY", "MTF"]


class TrainingStartRequest(BaseModel):
    symbol_id: int = Field(..., ge=1)
    model_type: ModelTypeLiteral = "xgboost"
    feature_scope: FeatureScopeLiteral = "MTF"
    dataset_version: str = Field(default="xauusd_m15_v1", min_length=1, max_length=100)
    horizon_bars: int = Field(default=16, ge=4, le=96)
    tp_atr_mult: float = Field(default=1.5, gt=0.2, le=5.0)
    sl_atr_mult: float = Field(default=1.0, gt=0.2, le=5.0)
    hyperparameters: dict[str, Any] = Field(default_factory=dict)
    refit_on_all: bool = False


class TrainingSessionResponse(BaseModel):
    session_id: int
    symbol_id: int
    feature_set_id: int
    model_type: str
    feature_scope: str
    dataset_version: str
    status: str
    metrics: dict[str, Any] | None = None
    error_message: str | None = None
    started_at_utc: datetime
    completed_at_utc: datetime | None = None


class AIModelResponse(BaseModel):
    model_id: int
    session_id: int
    feature_set_id: int
    model_name: str
    model_version: str
    model_type: str
    feature_scope: str
    artifact_path: str
    metrics: dict[str, Any]
    approval_status: str
    is_active: bool
    approved_at_utc: datetime | None = None
    created_at_utc: datetime

