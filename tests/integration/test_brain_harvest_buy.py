"""A winning BUY demo trade harvests into the Second Brain like a SELL win.

Runs against GoldAI_DB inside a rolled-back transaction (same pattern as
test_brain_api): all live demo wins to date are SELLs, so this synthetic
closed BUY winner proves the demo-harvest path is direction-blind.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import engine
from app.models.brain import BrainNode
from app.models.demo_trading import DemoTrade
from app.models.signals import TradingSignal
from app.services.brain.service import BrainService, _scenario_of_node, score_scenario_match


def test_buy_demo_win_harvests_into_second_brain():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        signal = db.scalars(
            select(TradingSignal).order_by(TradingSignal.SignalID.desc())
        ).first()
        assert signal is not None

        opened = datetime(2026, 12, 14, 9, 30)  # London session
        trade = DemoTrade(
            SymbolID=signal.SymbolID,
            SignalID=signal.SignalID,
            ModelVersion="buy-harvest-test-model",
            IdempotencyKey=f"test-buy-harvest-{opened:%Y%m%d%H%M%S}-{signal.SignalID}",
            Direction="BUY",
            RequestedLotSize=Decimal("0.1000"),
            FilledLotSize=Decimal("0.1000"),
            RequestedPrice=Decimal("2600.00000"),
            ExecutedPrice=Decimal("2600.00000"),
            StopLossPrice=Decimal("2590.00000"),
            TakeProfitPrice=Decimal("2615.00000"),
            ClosePrice=Decimal("2615.00000"),
            RealizedPnL=Decimal("150.0000"),
            ExecutionStatus="CLOSED",
            ReconciliationStatus="RECONCILED",
            OpenedAtUTC=opened,
            ClosedAtUTC=opened + timedelta(minutes=45),
            BrokerMessage="Request executed (synthetic test trade)",
        )
        db.add(trade)
        db.flush()
        trade_id = trade.DemoTradeID

        result = BrainService(db=db).harvest_wins()
        assert result["winning_trades_created"] >= 1

        node = db.scalar(
            select(BrainNode).where(BrainNode.SourceRef == f"demo-trade-{trade_id}")
        )
        assert node is not None
        assert node.Kind == "TRADE"
        assert node.Status == "WIN"
        # R = 150 / (|2600-2590| * 0.1 * 100) = 1.5R, direction-blind math.
        assert float(node.ExpectancyR) == 1.5

        stored = _scenario_of_node(node)
        assert stored["direction"] == "BUY"
        assert stored["model_version"] == "buy-harvest-test-model"

        buy_probe = {
            "direction": "BUY",
            "model_version": "buy-harvest-test-model",
            "timeframe": stored.get("timeframe"),
            "session": stored.get("session"),
            "news": {},
        }
        sell_probe = {**buy_probe, "direction": "SELL"}
        assert score_scenario_match(buy_probe, stored) is not None
        assert score_scenario_match(buy_probe, stored) >= 35
        # Opposite direction can never recall this BUY win.
        assert score_scenario_match(sell_probe, stored) is None
    finally:
        db.close()
        transaction.rollback()
        connection.close()
