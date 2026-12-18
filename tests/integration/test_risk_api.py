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
        # Previously hidden engine knobs are exposed (live values may have
        # been operator-adjusted, so only presence/range is asserted here;
        # exact defaults are covered by the RiskConfig unit tests).
        assert 0.0 < cfg["max_entry_drift_atr"] <= 2.0
        assert 0.0 < cfg["max_spread_atr_ratio"] <= 1.0
        assert 0 <= cfg["cooldown_minutes"] <= 1440

        # Drift limit round-trips, and out-of-bounds values are rejected.
        drift_cfg = {**cfg, "max_entry_drift_atr": 0.75}
        drift_res = client.put("/api/v1/risk/config", json=drift_cfg)
        assert drift_res.status_code == 200
        assert drift_res.json()["max_entry_drift_atr"] == 0.75
        assert client.get("/api/v1/risk/config").json()["max_entry_drift_atr"] == 0.75
        bad_drift = {**cfg, "max_entry_drift_atr": 3.0}
        assert client.put("/api/v1/risk/config", json=bad_drift).status_code == 422

        # Concurrent-positions cap is operator-adjustable up to 10.
        pos_cfg = {**cfg, "max_concurrent_positions": 5}
        pos_res = client.put("/api/v1/risk/config", json=pos_cfg)
        assert pos_res.status_code == 200
        assert pos_res.json()["max_concurrent_positions"] == 5
        bad_pos = {**cfg, "max_concurrent_positions": 11}
        assert client.put("/api/v1/risk/config", json=bad_pos).status_code == 422

        # Reset-to-defaults restores the normal coded defaults.
        reset_res = client.post("/api/v1/risk/config/reset-defaults")
        assert reset_res.status_code == 200
        defaults = reset_res.json()
        assert defaults["max_entry_drift_atr"] == 0.35
        assert defaults["max_concurrent_positions"] == 1
        assert defaults["daily_loss_cutoff_pct"] == 0.01
        assert defaults["max_trades_per_day"] == 20
        assert defaults["cooldown_minutes"] == 240
        assert defaults["max_risk_per_trade_pct"] == 0.0025
        assert client.get("/api/v1/risk/config").json()["max_entry_drift_atr"] == 0.35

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
