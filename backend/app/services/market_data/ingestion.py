import logging
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.market_data import (
    Broker,
    DataImport,
    DataQualityIssue,
    MarketCandle,
    TradingSymbol,
)
from app.services.market_data.validator import CandleValidator
from app.services.mt5.client import AccountSummary, MT5Client, SymbolSpec

logger = logging.getLogger(__name__)

CHUNK_DAYS_BY_TIMEFRAME: dict[str, int] = {
    "M15": 60,
    "H1": 180,
    "H4": 365,
    "D1": 1825,
}


class MarketDataIngestionService:
    """Orchestrates demo-verified MT5 candle collection, validation, and storage."""

    def __init__(
        self,
        db: Session,
        mt5_client: MT5Client | None = None,
        validator: CandleValidator | None = None,
    ) -> None:
        self.db = db
        self.mt5_client = mt5_client
        self.validator = validator or CandleValidator()

    def ensure_broker_and_symbol(
        self, account: AccountSummary, spec: SymbolSpec
    ) -> tuple[Broker, TradingSymbol]:
        broker = self.db.scalar(
            select(Broker).where(
                Broker.BrokerName == account.company,
                Broker.ServerName == account.server,
            )
        )
        if broker is None:
            broker = Broker(BrokerName=account.company, ServerName=account.server)
            self.db.add(broker)
            self.db.flush()

        symbol = self.db.scalar(
            select(TradingSymbol).where(
                TradingSymbol.BrokerID == broker.BrokerID,
                TradingSymbol.SymbolName == spec.symbol_name,
            )
        )
        if symbol is None:
            symbol = TradingSymbol(
                BrokerID=broker.BrokerID,
                SymbolName=spec.symbol_name,
                ContractSize=spec.contract_size,
                TickSize=spec.tick_size,
                TickValue=spec.tick_value,
                PointSize=spec.point_size,
                Digits=spec.digits,
                MinLot=spec.min_lot,
                MaxLot=spec.max_lot,
                LotStep=spec.lot_step,
                TradeMode=spec.trade_mode,
            )
            self.db.add(symbol)
            self.db.flush()
        else:
            symbol.ContractSize = spec.contract_size
            symbol.TickSize = spec.tick_size
            symbol.TickValue = spec.tick_value
            symbol.PointSize = spec.point_size
            symbol.Digits = spec.digits
            symbol.MinLot = spec.min_lot
            symbol.MaxLot = spec.max_lot
            symbol.LotStep = spec.lot_step
            symbol.TradeMode = spec.trade_mode

        self.db.commit()
        return broker, symbol

    def ingest_candles(
        self,
        broker_id: int,
        symbol_id: int,
        symbol_name: str,
        timeframe: str,
        start_utc: datetime,
        end_utc: datetime,
        raw_candles: list[dict] | None = None,
    ) -> DataImport:
        """Validate and idempotently persist candles for a timeframe/range."""
        import_job = DataImport(
            BrokerID=broker_id,
            SymbolID=symbol_id,
            Timeframe=timeframe,
            RangeStartUTC=start_utc,
            RangeEndUTC=end_utc,
            Status="RUNNING",
            RowsFetched=0,
            RowsInserted=0,
        )
        self.db.add(import_job)
        self.db.commit()

        try:
            if raw_candles is None:
                if self.mt5_client is None:
                    raise RuntimeError("MT5Client is required when raw_candles is not provided.")
                raw_candles = self._fetch_chunked(symbol_name, timeframe, start_utc, end_utc)

            import_job.RowsFetched = len(raw_candles)
            validation = self.validator.validate(raw_candles, timeframe)

            for issue in validation.issues:
                self.db.add(
                    DataQualityIssue(
                        ImportID=import_job.ImportID,
                        BrokerID=broker_id,
                        SymbolID=symbol_id,
                        Timeframe=timeframe,
                        IssueType=issue.issue_type,
                        Severity=issue.severity,
                        CandleTimeUTC=issue.candle_time_utc,
                        Description=issue.description,
                    )
                )

            inserted = 0
            if validation.valid_rows:
                candidate_times = [row["open_time_utc"] for row in validation.valid_rows]
                existing_times = set(
                    self.db.scalars(
                        select(MarketCandle.OpenTimeUTC).where(
                            MarketCandle.BrokerID == broker_id,
                            MarketCandle.SymbolID == symbol_id,
                            MarketCandle.Timeframe == timeframe,
                            MarketCandle.OpenTimeUTC >= min(candidate_times),
                            MarketCandle.OpenTimeUTC <= max(candidate_times),
                        )
                    ).all()
                )

                for row in validation.valid_rows:
                    if row["open_time_utc"] in existing_times:
                        continue
                    self.db.add(
                        MarketCandle(
                            BrokerID=broker_id,
                            SymbolID=symbol_id,
                            Timeframe=timeframe,
                            OpenTimeUTC=row["open_time_utc"],
                            OpenPrice=row["open"],
                            HighPrice=row["high"],
                            LowPrice=row["low"],
                            ClosePrice=row["close"],
                            TickVolume=row["tick_volume"],
                            SpreadPoints=row["spread_points"],
                            RealVolume=row["real_volume"],
                        )
                    )
                    inserted += 1

            import_job.RowsInserted = inserted
            import_job.Status = "COMPLETED"
            import_job.CompletedAtUTC = datetime.now(timezone.utc).replace(tzinfo=None)
            self.db.commit()
            return import_job
        except Exception as exc:
            self.db.rollback()
            import_job.Status = "FAILED"
            import_job.ErrorMessage = str(exc)
            import_job.CompletedAtUTC = datetime.now(timezone.utc).replace(tzinfo=None)
            self.db.add(import_job)
            self.db.commit()
            raise

    def sync_from_mt5(
        self,
        timeframes: Sequence[str],
        history_years: int | None = None,
        incremental: bool = True,
    ) -> list[DataImport]:
        """Connect to MT5 demo, resolve XAU/USD, and sync requested timeframes."""
        settings = get_settings()
        years = history_years or settings.mt5_history_years
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        default_start = now_utc - timedelta(days=365 * years)

        client = self.mt5_client or MT5Client()
        own_client = self.mt5_client is None
        if own_client:
            account = client.connect()
        else:
            account = client.verify_demo_account()

        try:
            spec = client.resolve_symbol(settings.mt5_symbol_hint)
            broker, symbol = self.ensure_broker_and_symbol(account, spec)
            self.mt5_client = client

            jobs: list[DataImport] = []
            for tf in timeframes:
                start_utc = default_start
                latest: datetime | None = None
                if incremental:
                    latest = self.db.scalar(
                        select(MarketCandle.OpenTimeUTC)
                        .where(
                            MarketCandle.BrokerID == broker.BrokerID,
                            MarketCandle.SymbolID == symbol.SymbolID,
                            MarketCandle.Timeframe == tf,
                        )
                        .order_by(MarketCandle.OpenTimeUTC.desc())
                        .limit(1)
                    )
                    if latest is not None:
                        start_utc = latest

                job = self.ingest_candles(
                    broker_id=broker.BrokerID,
                    symbol_id=symbol.SymbolID,
                    symbol_name=symbol.SymbolName,
                    timeframe=tf,
                    start_utc=start_utc,
                    end_utc=now_utc,
                )
                jobs.append(job)

                if incremental:
                    tail_job = self._sync_latest_tail(
                        client=client,
                        broker_id=broker.BrokerID,
                        symbol_id=symbol.SymbolID,
                        symbol_name=symbol.SymbolName,
                        timeframe=tf,
                        latest_stored=latest,
                    )
                    if tail_job is not None:
                        jobs.append(tail_job)
            return jobs
        finally:
            if own_client:
                client.shutdown()

    def _sync_latest_tail(
        self,
        client: MT5Client,
        broker_id: int,
        symbol_id: int,
        symbol_name: str,
        timeframe: str,
        latest_stored: datetime | None,
    ) -> DataImport | None:
        """Import bars newer than the last stored candle from the terminal buffer.

        ``copy_rates_range`` can lag behind the live bars held by the terminal, so
        the tail is read positionally instead. Returns ``None`` when nothing is new.
        """
        tail_rows = client.fetch_latest_rates(symbol_name, timeframe)
        if latest_stored is not None:
            tail_rows = [r for r in tail_rows if r["open_time_utc"] > latest_stored]
        if not tail_rows:
            return None

        return self.ingest_candles(
            broker_id=broker_id,
            symbol_id=symbol_id,
            symbol_name=symbol_name,
            timeframe=timeframe,
            start_utc=tail_rows[0]["open_time_utc"],
            end_utc=tail_rows[-1]["open_time_utc"],
            raw_candles=tail_rows,
        )

    def _fetch_chunked(
        self,
        symbol_name: str,
        timeframe: str,
        start_utc: datetime,
        end_utc: datetime,
    ) -> list[dict]:
        if self.mt5_client is None:
            raise RuntimeError("MT5Client is required for chunked rate fetching.")
        chunk_days = CHUNK_DAYS_BY_TIMEFRAME.get(timeframe, 90)
        cursor = start_utc
        collected: list[dict] = []
        while cursor < end_utc:
            chunk_end = min(cursor + timedelta(days=chunk_days), end_utc)
            rows = self.mt5_client.fetch_rates_range(symbol_name, timeframe, cursor, chunk_end)
            collected.extend(rows)
            cursor = chunk_end
        return collected
