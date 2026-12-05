import shutil
from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import engine, get_db
from app.main import app
from app.models.ai import TrainingSession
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


def test_training_service_does_not_auto_activate_and_manual_approval_works(tmp_path):
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    try:
        ingestion = MarketDataIngestionService(db=db)
        account = AccountSummary(
            login=777777,
            company="Training Test Broker",
            server="Train-Demo",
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

        training_svc = TrainingService(db=db, storage_root=tmp_path)
        session_row, model_row = training_svc.run_training_sync(
            symbol_id=symbol.SymbolID,
            model_type="logistic_regression",
            feature_scope="MTF",
            horizon_bars=8,
        )

        # Must NOT be auto-activated
        assert session_row.Status == "COMPLETED"
        assert session_row.CompletedAtUTC is not None
        assert model_row.ApprovalStatus == "PENDING_REVIEW"
        assert model_row.IsActive is False

        # Manual approval via API activates the model
        approve_res = client.post(f"/api/v1/models/{model_row.ModelID}/approve")
        assert approve_res.status_code == 200
        approved = approve_res.json()
        assert approved["approval_status"] == "APPROVED"
        assert approved["is_active"] is True

        # Read endpoints return session and model
        assert client.get("/api/v1/training/sessions").status_code == 200
        assert client.get("/api/v1/models").status_code == 200
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_training_session_is_marked_failed_with_error_message(tmp_path):
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")

    try:
        ingestion = MarketDataIngestionService(db=db)
        account = AccountSummary(
            login=888888,
            company="Training Failure Broker",
            server="Train-Demo",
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
        _, symbol = ingestion.ensure_broker_and_symbol(account, spec)

        with pytest.raises(ValueError, match="No M15 candles available"):
            TrainingService(db=db, storage_root=tmp_path).run_training_sync(
                symbol_id=symbol.SymbolID,
                model_type="logistic_regression",
                feature_scope="MTF",
                horizon_bars=8,
            )

        row = db.scalars(
            select(TrainingSession).order_by(TrainingSession.SessionID.desc())
        ).first()
        assert row is not None
        assert row.Status == "FAILED"
        assert row.ErrorMessage is not None
        assert "No M15 candles available" in row.ErrorMessage
        assert row.CompletedAtUTC is not None
    finally:
        db.close()
        transaction.rollback()
        connection.close()
        shutil.rmtree(tmp_path, ignore_errors=True)
