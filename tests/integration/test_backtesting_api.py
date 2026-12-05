import shutil
from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database.session import engine, get_db
from app.main import app
from app.services.market_data.ingestion import MarketDataIngestionService
from app.services.mt5.client import AccountSummary, SymbolSpec
from app.services.training.service import TrainingService


def _seed_candles(
    service: MarketDataIngestionService,
    broker_id: int,
    symbol_id: int,
    tf: str,
    start: datetime,
    step: timedelta,
    count: int,
):
    rows = []
    for i in range(count):
        ts = start + step * i
        wave = 10.0 * np.sin(i / 8.0) + 0.05 * i
        o = Decimal(str(round(2600.0 + wave, 2)))
        c = Decimal(str(round(float(o) + 1.5 * np.cos(i / 4.0), 2)))
        h = max(o, c) + Decimal("1.50")
        low_p = min(o, c) - Decimal("1.50")
        rows.append(
            {
                "open_time_utc": ts,
                "open": o,
                "high": h,
                "low": low_p,
                "close": c,
                "tick_volume": 120 + (i % 30),
                "spread_points": 15,
                "real_volume": 0,
            }
        )
    service.ingest_candles(
        broker_id=broker_id,
        symbol_id=symbol_id,
        symbol_name="XAUUSD",
        timeframe=tf,
        start_utc=start,
        end_utc=start + step * count,
        raw_candles=rows,
    )


def test_p5_tc06_backtesting_endpoints_end_to_end_on_goldai_db(tmp_path):
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    try:
        ingestion = MarketDataIngestionService(db=db)
        account = AccountSummary(
            login=666666,
            company="Backtest Test Broker",
            server="Backtest-Demo",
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
        _seed_candles(
            ingestion, broker.BrokerID, symbol.SymbolID, "M15", start, timedelta(minutes=15), 320
        )
        _seed_candles(
            ingestion, broker.BrokerID, symbol.SymbolID, "H1", start, timedelta(hours=1), 90
        )
        _seed_candles(
            ingestion, broker.BrokerID, symbol.SymbolID, "H4", start, timedelta(hours=4), 60
        )
        _seed_candles(
            ingestion, broker.BrokerID, symbol.SymbolID, "D1", start, timedelta(days=1), 60
        )

        # Train a model bundle to verify ModelBundleStrategy integration
        _, model_row = TrainingService(db=db, storage_root=tmp_path).run_training_sync(
            symbol_id=symbol.SymbolID,
            model_type="logistic_regression",
            feature_scope="MTF",
            horizon_bars=8,
        )

        # 1. Run rule-based backtest
        rb_res = client.post(
            "/api/v1/backtests/run",
            json={"symbol_id": symbol.SymbolID, "strategy_type": "rule_based"},
        )
        assert rb_res.status_code == 201, rb_res.text
        rb_data = rb_res.json()
        assert rb_data["limitations"]["execution_granularity"] == "M15_CANDLE_OHLC"
        assert len(rb_data["equity_curve"]) > 0

        # 2. Run model-backed backtest
        m_res = client.post(
            "/api/v1/backtests/run",
            json={
                "symbol_id": symbol.SymbolID,
                "strategy_type": "model",
                "model_id": model_row.ModelID,
                "buy_threshold": 0.35,
                "sell_threshold": 0.35,
            },
        )
        assert m_res.status_code == 201, m_res.text
        m_data = m_res.json()

        # 3. List runs, fetch detail & trades, compare runs, and run sensitivity
        list_res = client.get("/api/v1/backtests")
        assert list_res.status_code == 200
        assert len(list_res.json()) >= 2

        detail_res = client.get(f"/api/v1/backtests/{rb_data['run_id']}")
        assert detail_res.status_code == 200

        trades_res = client.get(f"/api/v1/backtests/{rb_data['run_id']}/trades")
        assert trades_res.status_code == 200
        assert len(trades_res.json()) == rb_data["metrics"]["trade_count"]

        cmp_res = client.get(
            f"/api/v1/backtests/compare?run_ids={rb_data['run_id']}&run_ids={m_data['run_id']}"
        )
        assert cmp_res.status_code == 200
        assert len(cmp_res.json()["runs"]) == 2

        sens_res = client.post(
            "/api/v1/backtests/sensitivity",
            json={
                "symbol_id": symbol.SymbolID,
                "strategy_type": "rule_based",
                "multipliers": [1.0, 1.5, 2.0],
            },
        )
        assert sens_res.status_code == 200
        assert len(sens_res.json()["scenarios"]) == 3
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
        shutil.rmtree(tmp_path, ignore_errors=True)
