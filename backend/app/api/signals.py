from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.signals import TradingSignal
from app.schemas.signals import (
    ForwardTestingReportResponse,
    MonitorStartRequest,
    MonitorStatusResponse,
    SignalEngineModeRequest,
    SignalEvaluateRequest,
    SignalEvaluateResponse,
    SignalsSecondBrainStatusResponse,
    SignalsSecondBrainToggleRequest,
    TradingSignalResponse,
)
from app.services.signals.monitor import signal_monitor
from app.services.signals.service import SignalEngineService

router = APIRouter(prefix="/signals", tags=["Signals"])


def _to_response(row: TradingSignal) -> TradingSignalResponse:
    return TradingSignalResponse(
        signal_id=row.SignalID,
        symbol_id=row.SymbolID,
        model_id=row.ModelID,
        model_version=row.ModelVersion,
        decision_timeframe=row.DecisionTimeframe,
        candle_open_time_utc=row.CandleOpenTimeUTC,
        prediction_time_utc=row.PredictionTimeUTC,
        reference_price=float(row.ReferencePrice),
        spread_points=row.SpreadPoints,
        buy_probability=float(row.BuyProbability),
        sell_probability=float(row.SellProbability),
        hold_probability=float(row.HoldProbability),
        final_signal=row.FinalSignal,
        signal_status=row.SignalStatus,
        risk_eligible=row.RiskEligible,
        eligibility_note=row.EligibilityNote,
    )


@router.post("/evaluate", response_model=SignalEvaluateResponse)
def evaluate_latest_signal(
    request: SignalEvaluateRequest,
    db: Session = Depends(get_db),
) -> SignalEvaluateResponse:
    """Run signal-only M15 inference using the manually approved active AI model."""
    service = SignalEngineService(db=db)
    try:
        created, row = service.evaluate_latest(
            symbol_id=request.symbol_id,
            buy_threshold=request.buy_threshold,
            sell_threshold=request.sell_threshold,
            max_candle_age_minutes=request.max_candle_age_minutes,
            sync_from_mt5=request.sync_from_mt5,
            now_utc=request.now_utc,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return SignalEvaluateResponse(created=created, signal=_to_response(row))


@router.get("/latest", response_model=TradingSignalResponse | None)
def get_latest_signal(
    symbol_id: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> TradingSignalResponse | None:
    row = SignalEngineService(db=db).get_latest_signal(symbol_id=symbol_id)
    return _to_response(row) if row is not None else None


@router.get("/forward-report", response_model=ForwardTestingReportResponse)
def get_forward_report(
    symbol_id: int = Query(..., ge=1),
    max_candle_age_minutes: int = Query(30, ge=15, le=1440),
    db: Session = Depends(get_db),
) -> ForwardTestingReportResponse:
    report = SignalEngineService(db=db).get_forward_report(
        symbol_id=symbol_id,
        max_candle_age_minutes=max_candle_age_minutes,
    )
    return ForwardTestingReportResponse(**report)


@router.get("/monitor/status", response_model=MonitorStatusResponse)
def get_monitor_status() -> MonitorStatusResponse:
    return MonitorStatusResponse(**signal_monitor.status())


@router.post("/monitor/start", response_model=MonitorStatusResponse)
def start_monitor(request: MonitorStartRequest) -> MonitorStatusResponse:
    status_dict = signal_monitor.start(
        symbol_id=request.symbol_id,
        poll_interval_seconds=request.poll_interval_seconds,
        sync_from_mt5=request.sync_from_mt5,
        buy_threshold=request.buy_threshold,
        sell_threshold=request.sell_threshold,
    )
    return MonitorStatusResponse(**status_dict)


@router.post("/monitor/stop", response_model=MonitorStatusResponse)
def stop_monitor() -> MonitorStatusResponse:
    return MonitorStatusResponse(**signal_monitor.stop())


@router.get("/mode", response_model=SignalsSecondBrainStatusResponse)
def get_signal_engine_mode(
    db: Session = Depends(get_db),
) -> SignalsSecondBrainStatusResponse:
    """Current decider mode (AI_ONLY / BRAIN_ONLY / BOTH) + brain status."""
    return SignalsSecondBrainStatusResponse(**SignalEngineService(db=db).get_second_brain_status())


@router.post("/mode", response_model=SignalsSecondBrainStatusResponse)
def set_signal_engine_mode(
    request: SignalEngineModeRequest,
    db: Session = Depends(get_db),
) -> SignalsSecondBrainStatusResponse:
    """Set the decider mode used by signal generation and execution recheck."""
    try:
        return SignalsSecondBrainStatusResponse(
            **SignalEngineService(db=db).set_engine_mode(request.mode)
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/second-brain", response_model=SignalsSecondBrainStatusResponse)
def get_signals_second_brain_status(
    db: Session = Depends(get_db),
) -> SignalsSecondBrainStatusResponse:
    return SignalsSecondBrainStatusResponse(**SignalEngineService(db=db).get_second_brain_status())


@router.post("/second-brain", response_model=SignalsSecondBrainStatusResponse)
def set_signals_second_brain_status(
    request: SignalsSecondBrainToggleRequest,
    db: Session = Depends(get_db),
) -> SignalsSecondBrainStatusResponse:
    return SignalsSecondBrainStatusResponse(
        **SignalEngineService(db=db).set_second_brain_enabled(request.enabled)
    )


@router.get("", response_model=list[TradingSignalResponse])
def list_signals(
    symbol_id: int | None = Query(None, ge=1),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[TradingSignalResponse]:
    rows = SignalEngineService(db=db).list_signals(symbol_id=symbol_id, limit=limit)
    return [_to_response(r) for r in rows]

