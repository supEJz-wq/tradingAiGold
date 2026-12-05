import shutil
from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import select, true
from sqlalchemy.orm import Session

from app.database.session import engine, get_db
from app.main import app
from app.models.ai import AIModel
from app.models.system import SystemLog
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


def test_p8_tc02_to_tc05_signals_engine_end_to_end_on_goldai_db(tmp_path):
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    try:
        ingestion = MarketDataIngestionService(db=db)
        account = AccountSummary(
            login=555555,
            company="Signals Test Broker",
            server="Signals-Demo",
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

        # Isolate from any model already active in the shared GoldAI_DB.
        for active_model in db.scalars(
            select(AIModel).where(AIModel.IsActive == true())
        ).all():
            active_model.IsActive = False
        db.flush()

        # Wednesday open-market window ending 2026-02-04 ~07:45 UTC
        start = datetime(2026, 2, 1, 0, 0)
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

        # Train a pending model (not approved yet)
        _, model_row = TrainingService(db=db, storage_root=tmp_path).run_training_sync(
            symbol_id=symbol.SymbolID,
            model_type="logistic_regression",
            feature_scope="MTF",
            horizon_bars=8,
        )

        # P8-TC-02: Unapproved model must block signal evaluation & write SystemLogs ERROR
        blocked_res = client.post(
            "/api/v1/signals/evaluate",
            json={"symbol_id": symbol.SymbolID},
        )
        assert blocked_res.status_code == 400
        err_logs = db.scalars(
            select(SystemLog).where(SystemLog.Source == "SignalEngine", SystemLog.Level == "ERROR")
        ).all()
        assert len(err_logs) >= 1

        # Manually approve the model
        assert client.post(f"/api/v1/models/{model_row.ModelID}/approve").status_code == 200

        # Fresh evaluation time matching last M15 candle close (2026-02-04 08:00 UTC)
        fresh_now = start + timedelta(minutes=15 * 320 + 5)

        # P8-TC-03: Idempotent evaluation on same completed M15 candle
        ev1 = client.post(
            "/api/v1/signals/evaluate",
            json={
                "symbol_id": symbol.SymbolID,
                "buy_threshold": 0.30,
                "sell_threshold": 0.30,
                "now_utc": fresh_now.isoformat(),
            },
        )
        assert ev1.status_code == 200, ev1.text
        d1 = ev1.json()
        assert d1["created"] is True
        assert d1["signal"]["final_signal"] in ("BUY", "SELL", "HOLD")

        ev2 = client.post(
            "/api/v1/signals/evaluate",
            json={
                "symbol_id": symbol.SymbolID,
                "now_utc": fresh_now.isoformat(),
            },
        )
        assert ev2.status_code == 200
        d2 = ev2.json()
        assert d2["created"] is False
        assert d2["signal"]["signal_id"] == d1["signal"]["signal_id"]

        # P8-TC-04: Stale data or active Emergency Stop sets risk_eligible=False
        _, model2 = TrainingService(db=db, storage_root=tmp_path).run_training_sync(
            symbol_id=symbol.SymbolID,
            model_type="rule_based",
            feature_scope="MTF",
            horizon_bars=8,
        )
        assert client.post(f"/api/v1/models/{model2.ModelID}/approve").status_code == 200
        stale_now = fresh_now + timedelta(hours=3)
        ev_stale = client.post(
            "/api/v1/signals/evaluate",
            json={
                "symbol_id": symbol.SymbolID,
                "now_utc": stale_now.isoformat(),
            },
        )
        assert ev_stale.status_code == 200
        stale_sig = ev_stale.json()["signal"]
        assert stale_sig["risk_eligible"] is False
        assert "STALE_MARKET_DATA" in (stale_sig["eligibility_note"] or "")

        # P8-TC-05: Read, forward-report, and monitor status endpoints
        assert client.get(f"/api/v1/signals/latest?symbol_id={symbol.SymbolID}").status_code == 200
        list_res = client.get(f"/api/v1/signals?symbol_id={symbol.SymbolID}")
        assert list_res.status_code == 200
        assert len(list_res.json()) >= 2

        rep_res = client.get(f"/api/v1/signals/forward-report?symbol_id={symbol.SymbolID}")
        assert rep_res.status_code == 200
        assert rep_res.json()["total_signals"] >= 2

        mon_res = client.get("/api/v1/signals/monitor/status")
        assert mon_res.status_code == 200
        assert mon_res.json()["running"] is False
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
        shutil.rmtree(tmp_path, ignore_errors=True)
