from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models.demo_trading import DemoTrade
from app.schemas.demo_trading import (
    AutoTradingToggleRequest,
    ClosePositionRequest,
    ClosePositionResponse,
    DemoPerformanceReportResponse,
    DemoTradeResponse,
    DemoTradingStatusResponse,
    ExecuteSignalRequest,
    NewsModeRequest,
    OpenPositionResponse,
    ReconcileResponse,
    SecondBrainToggleRequest,
)
from app.services.execution.service import DemoExecutionService
from trading.execution.mt5_demo_adapter import (
    DemoAccountRequiredError,
    MT5DemoExecutionAdapter,
    MT5DisconnectedError,
)

router = APIRouter(prefix="/demo-trading", tags=["Demo Trading"])


def get_demo_adapter() -> MT5DemoExecutionAdapter:
    settings = get_settings()
    return MT5DemoExecutionAdapter(
        terminal_path=settings.mt5_terminal_path,
        broker_utc_offset_hours=settings.mt5_broker_utc_offset_hours,
    )


def _to_trade_response(row: DemoTrade) -> DemoTradeResponse:
    return DemoTradeResponse(
        demo_trade_id=row.DemoTradeID,
        symbol_id=row.SymbolID,
        signal_id=row.SignalID,
        model_version=row.ModelVersion,
        idempotency_key=row.IdempotencyKey,
        direction=row.Direction,
        requested_lot_size=float(row.RequestedLotSize),
        filled_lot_size=float(row.FilledLotSize) if row.FilledLotSize is not None else None,
        requested_price=float(row.RequestedPrice),
        executed_price=float(row.ExecutedPrice) if row.ExecutedPrice is not None else None,
        stop_loss_price=float(row.StopLossPrice),
        take_profit_price=float(row.TakeProfitPrice),
        close_price=float(row.ClosePrice) if row.ClosePrice is not None else None,
        realized_pnl=float(row.RealizedPnL) if row.RealizedPnL is not None else None,
        mt5_order_ticket=row.MT5OrderTicket,
        mt5_deal_ticket=row.MT5DealTicket,
        mt5_position_ticket=row.MT5PositionTicket,
        broker_retcode=row.BrokerRetcode,
        broker_message=row.BrokerMessage,
        execution_status=row.ExecutionStatus,
        reconciliation_status=row.ReconciliationStatus,
        opened_at_utc=row.OpenedAtUTC,
        closed_at_utc=row.ClosedAtUTC,
        created_at_utc=row.CreatedAtUTC,
    )


@router.get("/status", response_model=DemoTradingStatusResponse)
def get_demo_status(
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> DemoTradingStatusResponse:
    return DemoTradingStatusResponse(**DemoExecutionService(db=db, adapter=adapter).get_status())


@router.post("/auto-trading", response_model=DemoTradingStatusResponse)
def toggle_auto_trading(
    request: AutoTradingToggleRequest,
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> DemoTradingStatusResponse:
    service = DemoExecutionService(db=db, adapter=adapter)
    try:
        data = service.set_auto_trading(
            enabled=request.enabled,
            confirm_demo_only=request.confirm_demo_only,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return DemoTradingStatusResponse(**data)


@router.post("/second-brain", response_model=DemoTradingStatusResponse)
def toggle_second_brain_learning(
    request: SecondBrainToggleRequest,
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> DemoTradingStatusResponse:
    service = DemoExecutionService(db=db, adapter=adapter)
    data = service.set_second_brain_learning(enabled=request.enabled)
    return DemoTradingStatusResponse(**data)


@router.post("/news-mode", response_model=DemoTradingStatusResponse)
def set_news_trading_mode(
    request: NewsModeRequest,
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> DemoTradingStatusResponse:
    service = DemoExecutionService(db=db, adapter=adapter)
    try:
        data = service.set_news_trading_mode(mode=request.mode)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return DemoTradingStatusResponse(**data)


@router.post("/execute-signal", response_model=DemoTradeResponse)
def execute_signal(
    request: ExecuteSignalRequest,
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> DemoTradeResponse:
    service = DemoExecutionService(db=db, adapter=adapter)
    try:
        row = service.execute_signal(
            signal_id=request.signal_id,
            sl_atr_mult=request.sl_atr_mult,
            tp_atr_mult=request.tp_atr_mult,
            require_auto_enabled=request.require_auto_enabled,
            now_utc=request.now_utc,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DemoAccountRequiredError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except MT5DisconnectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _to_trade_response(row)


@router.get("/positions", response_model=list[OpenPositionResponse])
def list_open_positions(
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> list[OpenPositionResponse]:
    rows = DemoExecutionService(db=db, adapter=adapter).list_open_positions()
    return [OpenPositionResponse(**r) for r in rows]


@router.post("/positions/{position_ticket}/close", response_model=ClosePositionResponse)
def close_position(
    position_ticket: int,
    request: ClosePositionRequest,
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> ClosePositionResponse:
    service = DemoExecutionService(db=db, adapter=adapter)
    try:
        res = service.close_position(
            position_ticket=position_ticket,
            confirm_close=request.confirm_close,
            reason=request.reason,
        )
    except DemoAccountRequiredError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except (MT5DisconnectedError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    return ClosePositionResponse(**res)


@router.post("/reconcile", response_model=ReconcileResponse)
def reconcile_positions(
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> ReconcileResponse:
    service = DemoExecutionService(db=db, adapter=adapter)
    try:
        res = service.reconcile_positions()
    except DemoAccountRequiredError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except MT5DisconnectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    return ReconcileResponse(**res)


@router.get("/trades", response_model=list[DemoTradeResponse])
def list_demo_trades(
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> list[DemoTradeResponse]:
    rows = DemoExecutionService(db=db, adapter=adapter).list_trades(limit=limit)
    return [_to_trade_response(r) for r in rows]


@router.get("/report", response_model=DemoPerformanceReportResponse)
def get_demo_report(
    db: Session = Depends(get_db),
    adapter: MT5DemoExecutionAdapter = Depends(get_demo_adapter),
) -> DemoPerformanceReportResponse:
    report = DemoExecutionService(db=db, adapter=adapter).get_performance_report()
    return DemoPerformanceReportResponse(**report)

