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

        res_off = client.post("/api/v1/signals/second-brain", json={"enabled": False})
        assert res_off.status_code == 200
        assert res_off.json()["enabled"] is False
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()

