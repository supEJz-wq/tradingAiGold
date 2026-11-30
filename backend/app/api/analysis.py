from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.analysis import (
    FeatureSnapshotResponse,
    MultiTimeframeSummaryResponse,
)
from app.services.analysis.service import AnalysisService

router = APIRouter(prefix="/analysis", tags=["Analysis"])


@router.get("/summary", response_model=MultiTimeframeSummaryResponse)
def get_multi_timeframe_summary(
    symbol_id: int = Query(..., ge=1),
    db: Session = Depends(get_db),
) -> MultiTimeframeSummaryResponse:
    """Return latest M15/H1/H4/D1 indicator and market-structure summary."""
    service = AnalysisService(db=db)
    return service.get_summary(symbol_id=symbol_id)


@router.get("/features", response_model=FeatureSnapshotResponse)
def get_multi_timeframe_features(
    symbol_id: int = Query(..., ge=1),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> FeatureSnapshotResponse:
    """Return synchronized, leak-free M15 + HTF feature snapshots."""
    service = AnalysisService(db=db)
    return service.get_feature_snapshots(symbol_id=symbol_id, limit=limit)

