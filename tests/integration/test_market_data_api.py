from datetime import datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database.session import engine
from app.main import app
from app.services.market_data.ingestion import MarketDataIngestionService
from app.services.mt5.client import AccountSummary, SymbolSpec

client = TestClient(app)


def test_read_only_market_data_endpoints_return_200():
    for path in (
        "/api/v1/market-data/status",
        "/api/v1/market-data/symbols",
        "/api/v1/market-data/imports",
        "/api/v1/market-data/quality-issues",
    ):
        response = client.get(path)
        assert response.status_code == 200, f"{path} failed: {response.text}"


def test_idempotent_candle_ingestion_on_goldai_db():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        service = MarketDataIngestionService(db=db)
        account = AccountSummary(
            login=999999,
            company="Pytest Synthetic Broker",
            server="Pytest-Demo",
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
        broker, symbol = service.ensure_broker_and_symbol(account, spec)

        candles = [
            {
                "open_time_utc": datetime(2026, 1, 5, 10, 0),
                "open": Decimal("2600.10"),
                "high": Decimal("2604.50"),
                "low": Decimal("2599.00"),
                "close": Decimal("2603.20"),
                "tick_volume": 150,
                "spread_points": 18,
                "real_volume": 0,
            },
            {
                "open_time_utc": datetime(2026, 1, 5, 10, 15),
                "open": Decimal("2603.20"),
                "high": Decimal("2606.00"),
                "low": Decimal("2602.00"),
                "close": Decimal("2605.10"),
                "tick_volume": 180,
                "spread_points": 16,
                "real_volume": 0,
            },
        ]

        job1 = service.ingest_candles(
            broker_id=broker.BrokerID,
            symbol_id=symbol.SymbolID,
            symbol_name=symbol.SymbolName,
            timeframe="M15",
            start_utc=datetime(2026, 1, 5, 10, 0),
            end_utc=datetime(2026, 1, 5, 10, 30),
            raw_candles=candles,
        )
        assert job1.Status == "COMPLETED"
        assert job1.RowsFetched == 2
        assert job1.RowsInserted == 2

        # Re-ingest same range: must be idempotent (0 inserted)
        job2 = service.ingest_candles(
            broker_id=broker.BrokerID,
            symbol_id=symbol.SymbolID,
            symbol_name=symbol.SymbolName,
            timeframe="M15",
            start_utc=datetime(2026, 1, 5, 10, 0),
            end_utc=datetime(2026, 1, 5, 10, 30),
            raw_candles=candles,
        )
        assert job2.Status == "COMPLETED"
        assert job2.RowsFetched == 2
        assert job2.RowsInserted == 0
    finally:
        db.close()
        transaction.rollback()
        connection.close()


def test_live_candle_stream_pushes_status_and_candle(monkeypatch):
    from app.api import market_data as market_data_api

    class FakeMT5Client:
        def connect(self):
            return AccountSummary(
                login=999999,
                company="Stream Test Broker",
                server="Stream-Demo",
                trade_mode=0,
                is_demo=True,
            )

        def resolve_symbol(self, hint):
            return SymbolSpec(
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

        def fetch_live_bars(self, symbol_name, timeframe, count=2):
            return [
                {
                    "open_time_utc": datetime(2026, 1, 5, 10, 15),
                    "open": 2600.0,
                    "high": 2604.5,
                    "low": 2599.0,
                    "close": 2603.2,
                    "tick_volume": 150,
                    "spread_points": 18,
                }
            ]

        def shutdown(self):
            return None

    monkeypatch.setattr(market_data_api, "MT5Client", FakeMT5Client)

    with client.websocket_connect(
        "/api/v1/market-data/stream?timeframe=M15&interval_seconds=1"
    ) as websocket:
        status_message = websocket.receive_json()
        assert status_message["type"] == "status"
        assert status_message["symbol"] == "XAUUSD"
        assert status_message["is_demo"] is True

        candle_message = websocket.receive_json()
        assert candle_message["type"] == "candle"
        assert candle_message["candle"]["close"] == 2603.2


def test_live_candle_stream_reconnects_after_dead_ipc(monkeypatch):
    """Empty bar polls (dead IPC after another caller's shutdown) trigger
    a reconnect instead of warning/empty-looping forever."""
    from app.api import market_data as market_data_api

    class FlakyMT5Client:
        connect_calls = 0
        fetch_calls = 0

        def connect(self):
            type(self).connect_calls += 1
            return AccountSummary(
                login=999999,
                company="Stream Test Broker",
                server="Stream-Demo",
                trade_mode=0,
                is_demo=True,
            )

        def resolve_symbol(self, hint):
            return SymbolSpec(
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

        def fetch_live_bars(self, symbol_name, timeframe, count=2):
            type(self).fetch_calls += 1
            if type(self).fetch_calls <= 2:
                return []  # dead IPC: copy_rates_from_pos returned None
            return [
                {
                    "open_time_utc": datetime(2026, 1, 5, 10, 15),
                    "open": 2600.0,
                    "high": 2604.5,
                    "low": 2599.0,
                    "close": 2603.2,
                    "tick_volume": 150,
                    "spread_points": 18,
                }
            ]

        def shutdown(self):
            return None

    monkeypatch.setattr(market_data_api, "MT5Client", FlakyMT5Client)

    with client.websocket_connect(
        "/api/v1/market-data/stream?timeframe=M15&interval_seconds=1"
    ) as websocket:
        status_message = websocket.receive_json()
        assert status_message["type"] == "status"
        candle_message = websocket.receive_json()
        assert candle_message["type"] == "candle"
        assert candle_message["candle"]["close"] == 2603.2
    assert FlakyMT5Client.connect_calls >= 2  # initial + reconnect


def test_patterns_endpoint_returns_detector_payload():
    for tf in ("M15", "H1", "H4"):
        response = client.get(
            f"/api/v1/market-data/patterns?symbol_id=103&timeframe={tf}&limit=600"
        )
        assert response.status_code == 200, (tf, response.text)
        assert response.json()["timeframe"] == tf
    response = client.get("/api/v1/market-data/patterns?symbol_id=103&timeframe=M15&limit=600")
    payload = response.json()
    assert payload["symbol_id"] == 103
    for key in (
        "order_blocks",
        "breakers",
        "fair_value_gaps",
        "sweeps",
        "structure_events",
        "ote_zone",
    ):
        assert key in payload
    for block in payload["order_blocks"]:
        assert block["direction"] in ("BUY", "SELL")
        assert block["zone_low"] < block["zone_high"]
