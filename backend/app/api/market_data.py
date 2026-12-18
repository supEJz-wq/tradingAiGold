import asyncio
import logging
from datetime import datetime

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.models.market_data import (
    DataImport,
    DataQualityIssue,
    MarketCandle,
    TradingSymbol,
)
from app.schemas.market_data import (
    CandleResponse,
    DataImportResponse,
    DataQualityIssueResponse,
    MT5StatusResponse,
    SyncRequest,
    TimeframeLiteral,
    TradingSymbolResponse,
)
from app.services.market_data.ingestion import MarketDataIngestionService
from app.services.mt5.client import (
    DemoAccountRequiredError,
    MT5Client,
    MT5ConnectionError,
    SymbolResolutionError,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/market-data", tags=["Market Data"])


@router.get("/status", response_model=MT5StatusResponse)
def get_mt5_status() -> MT5StatusResponse:
    """Check MT5 desktop terminal connectivity and verify demo account."""
    settings = get_settings()
    client = MT5Client()
    try:
        account = client.connect()
        symbol_name: str | None = None
        detail: str | None = None
        try:
            spec = client.resolve_symbol(settings.mt5_symbol_hint)
            symbol_name = spec.symbol_name
        except SymbolResolutionError as exc:
            detail = str(exc)

        return MT5StatusResponse(
            connected=True,
            is_demo=account.is_demo,
            broker_name=account.company,
            server_name=account.server,
            account_login=account.login,
            symbol_resolved=symbol_name,
            detail=detail,
        )
    except DemoAccountRequiredError as exc:
        logger.warning("MT5 non-demo account blocked: %s", exc)
        return MT5StatusResponse(connected=False, is_demo=False, detail=str(exc))
    except MT5ConnectionError as exc:
        logger.info("MT5 terminal unavailable: %s", exc)
        return MT5StatusResponse(connected=False, is_demo=False, detail=str(exc))
    finally:
        client.shutdown()


@router.websocket("/stream")
async def stream_live_candles(
    websocket: WebSocket,
    timeframe: TimeframeLiteral = "M15",
    interval_seconds: float = Query(2.0, ge=1.0, le=60.0),
) -> None:
    """Push the latest (forming) XAU/USD candle from the MT5 terminal buffer."""
    await websocket.accept()
    settings = get_settings()
    client = MT5Client()
    try:
        account = await asyncio.to_thread(client.connect)
        spec = await asyncio.to_thread(client.resolve_symbol, settings.mt5_symbol_hint)
        await websocket.send_json(
            {
                "type": "status",
                "connected": True,
                "is_demo": account.is_demo,
                "server": account.server,
                "symbol": spec.symbol_name,
                "timeframe": timeframe,
            }
        )
        failures = 0
        while True:
            try:
                bars = await asyncio.to_thread(
                    client.fetch_live_bars, spec.symbol_name, timeframe, 2
                )
            except Exception:
                bars = []
            if bars:
                failures = 0
                latest = dict(bars[-1])
                latest["open_time_utc"] = latest["open_time_utc"].isoformat()
                await websocket.send_json({"type": "candle", "candle": latest})
            else:
                # The MT5 python API is process-global: any other caller's
                # shutdown() (execution adapter / ingestion sync) kills this
                # stream's IPC session while _connected stays True, making
                # copy_rates_from_pos return None (-10004) every poll.
                # Detect the dead session and reconnect instead of warning
                # forever; reconnect attempts are throttled by the failure
                # counter (one attempt per 2 empty polls).
                failures += 1
                if failures >= 2:
                    failures = 0
                    try:
                        client.shutdown()
                        await asyncio.to_thread(client.connect)
                        spec = await asyncio.to_thread(
                            client.resolve_symbol, settings.mt5_symbol_hint
                        )
                        logger.info(
                            "Live candle stream reconnected to MT5 (symbol=%s)",
                            spec.symbol_name,
                        )
                    except (
                        MT5ConnectionError,
                        DemoAccountRequiredError,
                        SymbolResolutionError,
                    ) as exc:
                        logger.info("Live candle stream reconnect failed: %s", exc)
            await asyncio.sleep(interval_seconds)
    except (MT5ConnectionError, DemoAccountRequiredError, SymbolResolutionError) as exc:
        logger.info("Live candle stream unavailable: %s", exc)
        try:
            await websocket.send_json({"type": "error", "detail": str(exc)})
        except (WebSocketDisconnect, RuntimeError):
            pass
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        client.shutdown()


@router.get("/symbols", response_model=list[TradingSymbolResponse])
def list_symbols(db: Session = Depends(get_db)) -> list[TradingSymbolResponse]:
    rows = db.scalars(select(TradingSymbol).order_by(TradingSymbol.SymbolID.asc())).all()
    return [
        TradingSymbolResponse(
            symbol_id=row.SymbolID,
            broker_id=row.BrokerID,
            symbol_name=row.SymbolName,
            contract_size=row.ContractSize,
            tick_size=row.TickSize,
            tick_value=row.TickValue,
            point_size=row.PointSize,
            digits=row.Digits,
            min_lot=row.MinLot,
            max_lot=row.MaxLot,
            lot_step=row.LotStep,
            trade_mode=row.TradeMode,
            updated_at_utc=row.UpdatedAtUTC,
        )
        for row in rows
    ]


@router.get("/candles", response_model=list[CandleResponse])
def list_candles(
    symbol_id: int = Query(..., ge=1),
    timeframe: TimeframeLiteral = Query("M15"),
    start_utc: datetime | None = Query(None),
    end_utc: datetime | None = Query(None),
    limit: int = Query(500, ge=1, le=5000),
    db: Session = Depends(get_db),
) -> list[CandleResponse]:
    stmt = select(MarketCandle).where(
        MarketCandle.SymbolID == symbol_id,
        MarketCandle.Timeframe == timeframe,
    )
    if start_utc is not None:
        stmt = stmt.where(MarketCandle.OpenTimeUTC >= start_utc)
    if end_utc is not None:
        stmt = stmt.where(MarketCandle.OpenTimeUTC <= end_utc)

    stmt = stmt.order_by(MarketCandle.OpenTimeUTC.desc()).limit(limit)
    rows = list(reversed(db.scalars(stmt).all()))
    return [
        CandleResponse(
            open_time_utc=row.OpenTimeUTC,
            open=row.OpenPrice,
            high=row.HighPrice,
            low=row.LowPrice,
            close=row.ClosePrice,
            tick_volume=row.TickVolume,
            spread_points=row.SpreadPoints,
            real_volume=row.RealVolume,
        )
        for row in rows
    ]


@router.get("/patterns")
def get_patterns(
    symbol_id: int = Query(..., ge=1),
    timeframe: TimeframeLiteral = Query("M15"),
    limit: int = Query(600, ge=60, le=1500),
    db: Session = Depends(get_db),
) -> dict:
    """Detected chart patterns (order blocks, breakers, FVGs, sweeps,
    structure events, OTE zone) on stored candles, for chart overlays."""
    from app.services.analysis.service import AnalysisService
    from app.services.signals.patterns import detect_patterns

    df = AnalysisService(db=db).load_candles_df(
        symbol_id=symbol_id, timeframe=timeframe, limit=limit
    )
    detected = detect_patterns(df, max_bars=limit)
    return {"symbol_id": symbol_id, "timeframe": timeframe, **detected}


@router.get("/imports", response_model=list[DataImportResponse])
def list_imports(
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[DataImportResponse]:
    rows = db.scalars(
        select(DataImport).order_by(DataImport.StartedAtUTC.desc()).limit(limit)
    ).all()
    return [
        DataImportResponse(
            import_id=row.ImportID,
            symbol_id=row.SymbolID,
            timeframe=row.Timeframe,
            range_start_utc=row.RangeStartUTC,
            range_end_utc=row.RangeEndUTC,
            status=row.Status,
            rows_fetched=row.RowsFetched,
            rows_inserted=row.RowsInserted,
            error_message=row.ErrorMessage,
            started_at_utc=row.StartedAtUTC,
            completed_at_utc=row.CompletedAtUTC,
        )
        for row in rows
    ]


@router.get("/quality-issues", response_model=list[DataQualityIssueResponse])
def list_quality_issues(
    timeframe: TimeframeLiteral | None = Query(None),
    severity: str | None = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> list[DataQualityIssueResponse]:
    stmt = select(DataQualityIssue)
    if timeframe is not None:
        stmt = stmt.where(DataQualityIssue.Timeframe == timeframe)
    if severity is not None:
        stmt = stmt.where(DataQualityIssue.Severity == severity)
    stmt = stmt.order_by(DataQualityIssue.DetectedAtUTC.desc()).limit(limit)

    rows = db.scalars(stmt).all()
    return [
        DataQualityIssueResponse(
            issue_id=row.IssueID,
            import_id=row.ImportID,
            timeframe=row.Timeframe,
            issue_type=row.IssueType,
            severity=row.Severity,
            candle_time_utc=row.CandleTimeUTC,
            description=row.Description,
            detected_at_utc=row.DetectedAtUTC,
        )
        for row in rows
    ]


@router.post("/sync", response_model=list[DataImportResponse])
def trigger_mt5_sync(
    request: SyncRequest,
    db: Session = Depends(get_db),
) -> list[DataImportResponse]:
    """Synchronize historical/incremental candles from a verified MT5 demo account."""
    service = MarketDataIngestionService(db=db)
    try:
        jobs = service.sync_from_mt5(
            timeframes=request.timeframes,
            history_years=request.history_years,
            incremental=request.incremental,
        )
    except DemoAccountRequiredError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (MT5ConnectionError, SymbolResolutionError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    return [
        DataImportResponse(
            import_id=job.ImportID,
            symbol_id=job.SymbolID,
            timeframe=job.Timeframe,
            range_start_utc=job.RangeStartUTC,
            range_end_utc=job.RangeEndUTC,
            status=job.Status,
            rows_fetched=job.RowsFetched,
            rows_inserted=job.RowsInserted,
            error_message=job.ErrorMessage,
            started_at_utc=job.StartedAtUTC,
            completed_at_utc=job.CompletedAtUTC,
        )
        for job in jobs
    ]
