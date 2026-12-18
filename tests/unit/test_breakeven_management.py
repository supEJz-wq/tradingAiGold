"""Breakeven management: +1R moves the stop to entry+buffer, once."""

from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models.demo_trading import DemoTrade
from app.models.market_data import TradingSymbol
from app.models.system import SystemLog
from app.services.execution.service import DemoExecutionService


class _FakeAdapter:
    def __init__(self, positions):
        self._positions = positions
        self.modify_calls = []

    def get_open_positions(self, symbol_name=None):
        return list(self._positions)

    def modify_position_sl_tp(self, position_ticket, stop_loss, take_profit):
        self.modify_calls.append((position_ticket, stop_loss, take_profit))
        return SimpleNamespace(success=True, retcode=10009, message="done")


def _db_with_trade(direction: str, current_price: float):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[DemoTrade.__table__, TradingSymbol.__table__, SystemLog.__table__],
    )
    db = Session(engine)
    opened = datetime(2026, 12, 14, 9, 30)
    if direction == "BUY":
        sl, tp = Decimal("2590.00000"), Decimal("2615.00000")
    else:
        sl, tp = Decimal("2610.00000"), Decimal("2585.00000")
    db.add(
        DemoTrade(
            DemoTradeID=555,
            SymbolID=103,
            SignalID=999,
            ModelVersion="be-test-model",
            IdempotencyKey="be-test-555",
            Direction=direction,
            RequestedLotSize=Decimal("0.1000"),
            FilledLotSize=Decimal("0.1000"),
            RequestedPrice=Decimal("2600.00000"),
            ExecutedPrice=Decimal("2600.00000"),
            StopLossPrice=sl,
            TakeProfitPrice=tp,
            ExecutionStatus="OPEN",
            ReconciliationStatus="RECONCILED",
            MT5PositionTicket=111,
            OpenedAtUTC=opened,
            ClosedAtUTC=opened + timedelta(hours=1),
        )
    )
    db.commit()
    adapter = _FakeAdapter(
        [SimpleNamespace(position_ticket=111, current_price=current_price, symbol_name="XAUUSD")]
    )
    svc = DemoExecutionService(db=db, adapter=adapter)
    svc._log_system = lambda *a, **k: None  # SystemLog PK is a SQL Server identity
    return db, svc, adapter


def test_buy_trade_moves_to_breakeven_at_1r_once():
    db, svc, adapter = _db_with_trade("BUY", current_price=2611.0)  # +1.1R
    result = svc.manage_open_positions()
    assert result == {"checked_trades": 1, "moved_to_breakeven": 1}
    # risk distance 10, buffer 5% = 0.5 -> SL 2600.50, TP unchanged.
    assert adapter.modify_calls == [(111, 2600.5, 2615.0)]
    row = db.get(DemoTrade, 555)
    assert float(row.StopLossPrice) == 2600.5

    again = svc.manage_open_positions()
    assert again["moved_to_breakeven"] == 0
    assert len(adapter.modify_calls) == 1
    db.close()


def test_sell_trade_moves_to_breakeven_at_1r():
    db, svc, adapter = _db_with_trade("SELL", current_price=2589.0)  # +1.1R
    result = svc.manage_open_positions()
    assert result["moved_to_breakeven"] == 1
    assert adapter.modify_calls == [(111, 2599.5, 2585.0)]
    db.close()


def test_below_1r_does_not_move_stop():
    db, svc, adapter = _db_with_trade("BUY", current_price=2605.0)  # +0.5R
    result = svc.manage_open_positions()
    assert result["moved_to_breakeven"] == 0
    assert adapter.modify_calls == []
    db.close()
