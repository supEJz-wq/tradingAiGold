import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database.session import engine, get_db
from app.main import app
from app.models.brain import BrainNode
from app.services.signals.service import SignalEngineService


def test_signals_second_brain_toggle_and_confirmation():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")

    try:
        res_on = client.post("/api/v1/signals/second-brain", json={"enabled": True})
        assert res_on.status_code == 200, res_on.text
        assert res_on.json()["enabled"] is True

        res_get = client.get("/api/v1/signals/second-brain")
        assert res_get.status_code == 200
        assert res_get.json()["enabled"] is True

        svc = SignalEngineService(db=db)
        # Ensure at least one WIN node exists for BUY confirmation.
        db.add(
            BrainNode(
                Title="Test Second Brain BUY Strategy",
                Kind="STRATEGY",
                Status="WIN",
                Direction="LONG",
                SourceType="BACKTEST",
                TradeCount=50,
                ExpectancyR=0.35,
                ProfitFactor=1.5,
                Strength=0.85,
            )
        )
        db.flush()

        ok_buy, msg_buy = svc._check_second_brain_confirmation("BUY")
        assert ok_buy is True
        assert "SECOND_BRAIN_CONFIRMED" in msg_buy

        # Scenario recall: a past BUY win in the same scenario is recalled
        # for a matching future BUY setup, but not for the opposite one.
        db.add(
            BrainNode(
                Title=f"Win trade · Demo · recall-{stamp} · +$40.00",
                Kind="TRADE",
                Status="WIN",
                Direction="BOTH",
                SourceType="FORWARD",
                SourceRef=f"demo-trade-recall-{stamp}",
                TradeCount=1,
                WinRate=1.0,
                ExpectancyR=1.8,
                NetReturnR=1.8,
                Strength=0.8,
                TagsJSON=json.dumps(["news-buy", "aligned"]),
                Notes=json.dumps(
                    {
                        "type": "scenario_memory",
                        "scenario": {
                            "direction": "BUY",
                            "model_version": "model-v1",
                            "timeframe": "M15",
                            "session": "London",
                            "news": {
                                "bias": "BUY",
                                "mode": "HEADLINE_DRIVEN",
                                "aligned_pillars": 3,
                                "total_active_pillars": 4,
                            },
                        },
                    }
                ),
            )
        )
        db.flush()
        assert svc.get_second_brain_status()["recall_trade_count"] >= 1

        recall = svc._recall_similar_wins(
            {
                "direction": "BUY",
                "model_version": "model-v1",
                "timeframe": "M15",
                "session": "London",
                "news": {
                    "bias": "BUY",
                    "mode": "HEADLINE_DRIVEN",
                    "aligned_pillars": 3,
                    "total_active_pillars": 4,
                },
            }
        )
        assert recall["found"] is True
        assert recall["best_match"]["score"] == 100

        opposite = svc._recall_similar_wins(
            {
                "direction": "SELL",
                "model_version": "model-v1",
                "timeframe": "M15",
                "session": "London",
                "news": {
                    "bias": "SELL",
                    "mode": "HEADLINE_DRIVEN",
                    "aligned_pillars": 3,
                    "total_active_pillars": 4,
                },
            }
        )
        assert all(m["direction"] != "BUY" for m in opposite["matches"])

        res_off = client.post("/api/v1/signals/second-brain", json={"enabled": False})
        assert res_off.status_code == 200
        assert res_off.json()["enabled"] is False
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()

