import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.backtesting import BacktestRun, BacktestTrade
from app.schemas.backtesting import (
    BacktestCompareResponse,
    BacktestRunDetailResponse,
    BacktestRunRequest,
    BacktestRunSummaryResponse,
    BacktestTradeResponse,
    CostSensitivityItem,
    CostSensitivityRequest,
    CostSensitivityResponse,
)
from app.services.backtesting.service import BacktestService

router = APIRouter(prefix="/backtests", tags=["Backtesting"])


def _to_summary(row: BacktestRun) -> BacktestRunSummaryResponse:
    return BacktestRunSummaryResponse(
        run_id=row.RunID,
        symbol_id=row.SymbolID,
        model_id=row.ModelID,
        strategy_name=row.StrategyName,
        dataset_version=row.DatasetVersion,
        start_utc=row.StartUTC,
        end_utc=row.EndUTC,
        initial_balance=float(row.InitialBalance),
        final_balance=float(row.FinalBalance),
        metrics=json.loads(row.MetricsJSON),
        status=row.Status,
        created_at_utc=row.CreatedAtUTC,
    )


def _to_detail(row: BacktestRun) -> BacktestRunDetailResponse:
    cfg = json.loads(row.ConfigJSON)
    limitations = cfg.pop("limitations", {})
    return BacktestRunDetailResponse(
        run_id=row.RunID,
        symbol_id=row.SymbolID,
        model_id=row.ModelID,
        strategy_name=row.StrategyName,
        dataset_version=row.DatasetVersion,
        start_utc=row.StartUTC,
        end_utc=row.EndUTC,
        initial_balance=float(row.InitialBalance),
        final_balance=float(row.FinalBalance),
        metrics=json.loads(row.MetricsJSON),
        status=row.Status,
        created_at_utc=row.CreatedAtUTC,
        config=cfg,
        limitations=limitations,
        equity_curve=json.loads(row.EquityCurveJSON),
    )


def _to_trade(row: BacktestTrade) -> BacktestTradeResponse:
    return BacktestTradeResponse(
        trade_id=row.TradeID,
        run_id=row.RunID,
        direction=row.Direction,
        signal_time_utc=row.SignalTimeUTC,
        entry_time_utc=row.EntryTimeUTC,
        exit_time_utc=row.ExitTimeUTC,
        entry_price=float(row.EntryPrice),
        exit_price=float(row.ExitPrice),
        stop_loss_price=float(row.StopLossPrice),
        take_profit_price=float(row.TakeProfitPrice),
        lot_size=float(row.LotSize),
        spread_cost=float(row.SpreadCost),
        slippage_cost=float(row.SlippageCost),
        commission_cost=float(row.CommissionCost),
        gross_pnl=float(row.GrossPnL),
        net_pnl=float(row.NetPnL),
        exit_reason=row.ExitReason,
    )


@router.post(
    "/run",
    response_model=BacktestRunDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_backtest(
    request: BacktestRunRequest,
    db: Session = Depends(get_db),
) -> BacktestRunDetailResponse:
    """Execute an isolated historical backtest and store its run and simulated trades."""
    service = BacktestService(db=db)
    try:
        run_row, _ = service.run_backtest(request)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_detail(run_row)


@router.get("", response_model=list[BacktestRunSummaryResponse])
def list_backtests(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[BacktestRunSummaryResponse]:
    rows = BacktestService(db=db).list_runs(limit=limit)
    return [_to_summary(r) for r in rows]


@router.get("/compare", response_model=BacktestCompareResponse)
def compare_backtests(
    run_ids: list[int] = Query(..., min_length=1),
    db: Session = Depends(get_db),
) -> BacktestCompareResponse:
    rows = BacktestService(db=db).compare_runs(run_ids=run_ids)
    return BacktestCompareResponse(runs=rows)


@router.post("/sensitivity", response_model=CostSensitivityResponse)
def run_sensitivity(
    request: CostSensitivityRequest,
    db: Session = Depends(get_db),
) -> CostSensitivityResponse:
    """Evaluate strategy sensitivity across spread and slippage cost multipliers."""
    service = BacktestService(db=db)
    try:
        result = service.run_sensitivity(request)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return CostSensitivityResponse(
        symbol_id=result["symbol_id"],
        strategy_name=result["strategy_name"],
        limitations=result["limitations"],
        scenarios=[CostSensitivityItem(**s) for s in result["scenarios"]],
    )


@router.get("/{run_id}", response_model=BacktestRunDetailResponse)
def get_backtest_detail(
    run_id: int,
    db: Session = Depends(get_db),
) -> BacktestRunDetailResponse:
    try:
        row = BacktestService(db=db).get_run(run_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_detail(row)


@router.get("/{run_id}/trades", response_model=list[BacktestTradeResponse])
def list_backtest_trades(
    run_id: int,
    limit: int = Query(1000, ge=1, le=5000),
    db: Session = Depends(get_db),
) -> list[BacktestTradeResponse]:
    try:
        rows = BacktestService(db=db).list_trades(run_id=run_id, limit=limit)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return [_to_trade(t) for t in rows]

