from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database.session import engine, get_db
from app.main import app


def _validation_payload(key: str, record_key: bool = True) -> dict:
    now = datetime(2026, 2, 4, 14, 0, 10)
    return {
        "proposal": {
            "symbol_name": "XAUUSD",
            "direction": "BUY",
            "entry_price": 2600.0,
            "stop_loss_price": 2595.0,
            "take_profit_price": 2607.5,
            "idempotency_key": key,
            "signal_time_utc": now.isoformat(),
            "model_version": "goldai_xgboost_mtf_v1",
            "model_approved": True,
            "model_active": True,
            "signal_eligible": True,
        },
        "account": {
            "is_demo": True,
            "equity": 10000.0,
            "balance": 10000.0,
            "peak_equity": 10000.0,
            "daily_starting_equity": 10000.0,
            "open_positions_count": 0,
            "emergency_stop_active": False,
        },
        "market": {
            "mt5_connected": True,
            "quote_timestamp_utc": (now - timedelta(seconds=5)).isoformat(),
            "now_utc": now.isoformat(),
            "spread_points": 20,
        },
        "record_accepted_key": record_key,
    }


def test_p6_tc10_risk_api_config_validation_emergency_stop_and_audit_on_goldai_db():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    try:
        # 1. Config GET & unsafe live-trading PUT rejected (422)
        cfg_res = client.get("/api/v1/risk/config")
        assert cfg_res.status_code == 200
        cfg = cfg_res.json()
        assert cfg["max_risk_per_trade_pct"] == 0.0025
        assert cfg["live_trading_enabled"] is False

        bad_cfg = {**cfg, "live_trading_enabled": True}
        assert client.put("/api/v1/risk/config", json=bad_cfg).status_code == 422

        # 2. Valid trade approved & recorded; immediate duplicate rejected
        val1 = client.post("/api/v1/risk/validate", json=_validation_payload("key-p6-1", True))
        assert val1.status_code == 200
        assert val1.json()["approved"] is True
        assert val1.json()["approved_lot_size"] == 0.05

        val2 = client.post("/api/v1/risk/validate", json=_validation_payload("key-p6-1", True))
        assert val2.status_code == 200
        assert val2.json()["approved"] is False
        assert val2.json()["violations"][0]["rule_code"] == "DUPLICATE_ORDER"

        # 3. Trigger Emergency Stop -> blocks even fresh valid proposal
        stop_res = client.post(
            "/api/v1/risk/emergency-stop",
            json={"reason": "Abnormal broker spread spike"},
        )
        assert stop_res.status_code == 200
        assert stop_res.json()["active"] is True
        assert stop_res.json()["auto_trading_enabled"] is False

        val3 = client.post("/api/v1/risk/validate", json=_validation_payload("key-p6-2", True))
        assert val3.status_code == 200
        assert val3.json()["approved"] is False
        assert "EMERGENCY_STOP_ACTIVE" in {v["rule_code"] for v in val3.json()["violations"]}

        # 4. Reset Emergency Stop requires explicit manual confirmation
        bad_reset = client.post(
            "/api/v1/risk/emergency-stop/reset",
            json={"confirm_manual_reactivation": False},
        )
        assert bad_reset.status_code == 400

        ok_reset = client.post(
            "/api/v1/risk/emergency-stop/reset",
            json={"confirm_manual_reactivation": True, "note": "Verified safe"},
        )
        assert ok_reset.status_code == 200
        assert ok_reset.json()["active"] is False
        assert ok_reset.json()["auto_trading_enabled"] is False

        # 5. Audit events recorded in RiskEvents
        events_res = client.get("/api/v1/risk/events?limit=20")
        assert events_res.status_code == 200
        event_types = {e["event_type"] for e in events_res.json()}
        assert "TRADE_REJECTED" in event_types
        assert "EMERGENCY_STOP_TRIGGERED" in event_types
        assert "EMERGENCY_STOP_RESET" in event_types
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
