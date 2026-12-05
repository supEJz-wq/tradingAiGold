from datetime import datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database.session import engine, get_db
from app.main import app
from app.services.market_data.ingestion import MarketDataIngestionService
from app.services.mt5.client import AccountSummary, SymbolSpec


def _seed_tf_candles(
    service: MarketDataIngestionService,
    broker_id: int,
    symbol_id: int,
    symbol_name: str,
    tf: str,
    start: datetime,
    step: timedelta,
    count: int,
):
    rows = []
    for i in range(count):
        ts = start + step * i
        base = Decimal("2600.00") + Decimal(str(i * 0.25))
        rows.append(
            {
                "open_time_utc": ts,
                "open": base,
                "high": base + Decimal("1.50"),
                "low": base - Decimal("1.00"),
                "close": base + Decimal("0.50"),
                "tick_volume": 120 + i,
                "spread_points": 15,
                "real_volume": 0,
            }
        )
    service.ingest_candles(
        broker_id=broker_id,
        symbol_id=symbol_id,
        symbol_name=symbol_name,
        timeframe=tf,
        start_utc=start,
        end_utc=start + step * count,
        raw_candles=rows,
    )


def test_analysis_endpoints_return_synchronized_summary_and_features():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    try:
        ingestion = MarketDataIngestionService(db=db)
        account = AccountSummary(
            login=888888,
            company="Analysis Test Broker",
            server="Analysis-Demo",
            trade_mode=0,
            is_demo=True,
        )
        spec = SymbolSpec(
            symbol_name="XAUUSD",
            contract_size=Decimal(100),
            tick_size=Decimal("0.01"),
            tick_value=Decimal(1),
            point_size=Decimal("0.01"),
            digits=2,
            min_lot=Decimal("0.01"),
            max_lot=Decimal(100),
            lot_step=Decimal("0.01"),
            trade_mode=4,
        )
        broker, symbol = ingestion.ensure_broker_and_symbol(account, spec)

        start = datetime(2026, 1, 1, 0, 0)
        _seed_tf_candles(
            ingestion,
            broker.BrokerID,
            symbol.SymbolID,
            "XAUUSD",
            "M15",
            start,
            timedelta(minutes=15),
            100,
        )
        _seed_tf_candles(
            ingestion,
            broker.BrokerID,
            symbol.SymbolID,
            "XAUUSD",
            "H1",
            start,
            timedelta(hours=1),
            60,
        )
        _seed_tf_candles(
            ingestion,
            broker.BrokerID,
            symbol.SymbolID,
            "XAUUSD",
            "H4",
            start,
            timedelta(hours=4),
            60,
        )
        _seed_tf_candles(
            ingestion,
            broker.BrokerID,
            symbol.SymbolID,
            "XAUUSD",
            "D1",
            start,
            timedelta(days=1),
            60,
        )

        summary_res = client.get(f"/api/v1/analysis/summary?symbol_id={symbol.SymbolID}")
        assert summary_res.status_code == 200
        summary = summary_res.json()
        assert summary["symbol_id"] == symbol.SymbolID
        assert len(summary["timeframes"]) == 4
        assert summary["mtf_trend_alignment"] is not None

        feat_res = client.get(f"/api/v1/analysis/features?symbol_id={symbol.SymbolID}&limit=10")
        assert feat_res.status_code == 200
        feat = feat_res.json()
        assert feat["count"] == 10
        assert "h1_rsi_14" in feat["rows"][-1]
        assert "d1_trend_dir" in feat["rows"][-1]
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
