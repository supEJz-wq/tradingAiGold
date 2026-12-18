import shutil
from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.demo_trading import get_demo_adapter
from app.database.session import engine, get_db
from app.main import app
from app.models.signals import TradingSignal
from app.models.system import AppSetting, SystemLog
from app.services.execution.service import DemoExecutionService
from app.services.market_data.ingestion import MarketDataIngestionService
from app.services.mt5.client import AccountSummary, SymbolSpec
from app.services.risk.service import RiskService
from app.services.signals.monitor import SignalMonitor
from app.services.training.service import TrainingService
from trading.execution.models import (
    ClosedDealSummary,
    DemoAccountSnapshot,
    LiveQuote,
    OpenPosition,
    OrderExecutionResult,
)
from trading.execution.mt5_demo_adapter import (
    DemoAccountRequiredError,
    MT5DisconnectedError,
)


def _reset_runtime_trading_state(db: Session) -> None:
    """Isolate tests from live runtime state left in the shared GoldAI_DB."""
    for key in (
        "trading.auto_enabled",
        "demo.peak_equity",
        "demo.daily_starting_equity",
        "signals.use_second_brain",
        "signals.engine_mode",
        "demo.second_brain_learning_enabled",
    ):
        row = db.scalar(select(AppSetting).where(AppSetting.SettingKey == key))
        if row is not None:
            db.delete(row)
    # Deterministic decider: no engine_mode/legacy rows -> AI_ONLY fallback.
    # Confluence gate off: these tests cover execution mechanics, not entry
    # confluence (see tests/unit/test_confluence.py).
    gate = db.scalar(
        select(AppSetting).where(AppSetting.SettingKey == "signals.confluence_gate")
    )
    if gate is None:
        db.add(
            AppSetting(
                SettingKey="signals.confluence_gate",
                SettingValue="false",
                Description="test: bypass confluence gate",
            )
        )
    else:
        gate.SettingValue = "false"
    db.flush()


class _FakeDemoAdapter:
    def __init__(
        self,
        eval_now: datetime,
        disconnected: bool = False,
        live_account: bool = False,
    ) -> None:
        self.eval_now = eval_now
        self.disconnected = disconnected
        self.live_account = live_account
        self.submitted_orders = []
        self.positions = []
        self.closed_deals = {}

    def _check_session(self) -> None:
        if self.live_account:
            raise DemoAccountRequiredError(
                "LIVE ACCOUNT BLOCKED: non-demo MT5 account detected."
            )
        if self.disconnected:
            raise MT5DisconnectedError("Simulated MT5 disconnect")

    def get_demo_account_snapshot(self) -> DemoAccountSnapshot:
        self._check_session()
        return DemoAccountSnapshot(
            connected=True,
            is_demo=True,
            login=900001,
            server="FakeBroker-Demo",
            company="FakeBroker",
            balance=10000.0,
            equity=10000.0,
            margin_free=9500.0,
            currency="USD",
        )

    def get_live_quote(self, symbol_name: str) -> LiveQuote:
        self._check_session()
        return LiveQuote(
            symbol_name=symbol_name,
            bid=2600.00,
            ask=2600.20,
            spread_points=20,
            quote_time_utc=self.eval_now - timedelta(seconds=2),
        )

    def get_open_positions(self, symbol_name: str | None = None) -> list[OpenPosition]:
        self._check_session()
        return list(self.positions)

    def get_closed_deal_for_position(
        self, position_ticket: int, lookback_days: int = 14
    ) -> ClosedDealSummary | None:
        return self.closed_deals.get(position_ticket)

    def submit_market_order(self, req) -> OrderExecutionResult:
        self.submitted_orders.append(req)
        pos = OpenPosition(
            position_ticket=7001,
            symbol_name=req.symbol_name,
            direction=req.direction,
            volume=req.lot_size,
            open_price=2600.20,
            current_price=2601.00,
            sl=req.stop_loss_price,
            tp=req.take_profit_price,
            profit=4.0,
            opened_at_utc=self.eval_now,
            magic=90015,
        )
        self.positions.append(pos)
        return OrderExecutionResult(
            success=True,
            retcode=10009,
            message="Executed",
            order_ticket=5001,
            deal_ticket=6001,
            position_ticket=7001,
            executed_price=2600.20,
            filled_volume=req.lot_size,
        )

    def close_position(self, position_ticket: int) -> OrderExecutionResult:
        self.positions = [p for p in self.positions if p.position_ticket != position_ticket]
        return OrderExecutionResult(
            success=True,
            retcode=10009,
            message="Closed",
            order_ticket=5002,
            deal_ticket=6002,
            position_ticket=position_ticket,
            executed_price=2602.50,
            filled_volume=0.05,
        )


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


def test_p9_tc04_to_tc07_demo_trading_execution_reconcile_close_and_recovery(tmp_path):
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    _reset_runtime_trading_state(db)
    eval_now = datetime(2026, 2, 4, 8, 5, 0)
    fake_adapter = _FakeDemoAdapter(eval_now=eval_now)

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_demo_adapter] = lambda: fake_adapter
    client = TestClient(app)

    try:
        ingestion = MarketDataIngestionService(db=db)
        account = AccountSummary(
            login=900001,
            company="FakeBroker",
            server="FakeBroker-Demo",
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

        _, model_row = TrainingService(db=db, storage_root=tmp_path).run_training_sync(
            symbol_id=symbol.SymbolID,
            model_type="logistic_regression",
            feature_scope="MTF",
            horizon_bars=8,
        )
        assert client.post(f"/api/v1/models/{model_row.ModelID}/approve").status_code == 200

        # Seed an eligible BUY signal referencing the approved model
        sig = TradingSignal(
            SymbolID=symbol.SymbolID,
            ModelID=model_row.ModelID,
            ModelVersion=model_row.ModelVersion,
            DecisionTimeframe="M15",
            CandleOpenTimeUTC=datetime(2026, 2, 4, 7, 45),
            PredictionTimeUTC=eval_now,
            ReferencePrice=Decimal("2600.20000"),
            SpreadPoints=20,
            BuyProbability=Decimal("0.650000"),
            SellProbability=Decimal("0.150000"),
            HoldProbability=Decimal("0.200000"),
            FinalSignal="BUY",
            SignalStatus="GENERATED",
            RiskEligible=True,
            EligibilityNote="ELIGIBLE",
        )
        db.add(sig)
        db.commit()

        # P9-TC-04: Manual activation & Emergency Stop interlock
        assert (
            client.post(
                "/api/v1/demo-trading/auto-trading",
                json={"enabled": True, "confirm_demo_only": False},
            ).status_code
            == 400
        )
        ok_enable = client.post(
            "/api/v1/demo-trading/auto-trading",
            json={"enabled": True, "confirm_demo_only": True},
        )
        assert ok_enable.status_code == 200
        assert ok_enable.json()["auto_trading_enabled"] is True

        assert (
            client.post(
                "/api/v1/risk/emergency-stop", json={"reason": "Interlock test"}
            ).status_code
            == 200
        )
        blocked_enable = client.post(
            "/api/v1/demo-trading/auto-trading",
            json={"enabled": True, "confirm_demo_only": True},
        )
        assert blocked_enable.status_code == 409

        assert (
            client.post(
                "/api/v1/risk/emergency-stop/reset",
                json={"confirm_manual_reactivation": True},
            ).status_code
            == 200
        )

        # P9-TC-05: Execute eligible signal -> mocked MT5 demo -> block duplicate
        exec1 = client.post(
            "/api/v1/demo-trading/execute-signal",
            json={"signal_id": sig.SignalID, "now_utc": eval_now.isoformat()},
        )
        assert exec1.status_code == 200, exec1.text
        t1 = exec1.json()
        assert t1["execution_status"] == "OPEN"
        assert t1["mt5_position_ticket"] == 7001
        assert len(fake_adapter.submitted_orders) == 1

        exec2 = client.post(
            "/api/v1/demo-trading/execute-signal",
            json={"signal_id": sig.SignalID, "now_utc": eval_now.isoformat()},
        )
        assert exec2.status_code == 400
        assert len(fake_adapter.submitted_orders) == 1

        # P9-TC-06: Reconcile open position & explicit confirmation-gated close
        rec = client.post("/api/v1/demo-trading/reconcile")
        assert rec.status_code == 200
        assert rec.json()["reconciled_open"] == 1

        assert (
            client.post(
                "/api/v1/demo-trading/positions/7001/close",
                json={"confirm_close": False},
            ).status_code
            == 400
        )
        fake_adapter.closed_deals[7001] = ClosedDealSummary(
            position_ticket=7001,
            deal_ticket=6002,
            close_price=2602.50,
            realized_pnl=11.50,
            closed_at_utc=eval_now + timedelta(minutes=10),
        )
        ok_close = client.post(
            "/api/v1/demo-trading/positions/7001/close",
            json={"confirm_close": True, "reason": "QA explicit close"},
        )
        assert ok_close.status_code == 200
        assert ok_close.json()["closed"] is True

        trades_res = client.get("/api/v1/demo-trading/trades")
        assert trades_res.status_code == 200
        closed_trade = next(
            t for t in trades_res.json() if t["mt5_position_ticket"] == 7001
        )
        assert closed_trade["execution_status"] == "CLOSED"
        assert closed_trade["realized_pnl"] == 11.50

        # P9-TC-07: Disconnection recovery logs ERROR and records FAILED_DISCONNECTED
        sig2 = TradingSignal(
            SymbolID=symbol.SymbolID,
            ModelID=model_row.ModelID,
            ModelVersion=model_row.ModelVersion,
            DecisionTimeframe="M15",
            CandleOpenTimeUTC=datetime(2026, 2, 4, 8, 0),
            PredictionTimeUTC=eval_now + timedelta(minutes=15),
            ReferencePrice=Decimal("2601.00000"),
            SpreadPoints=20,
            BuyProbability=Decimal("0.620000"),
            SellProbability=Decimal("0.180000"),
            HoldProbability=Decimal("0.200000"),
            FinalSignal="BUY",
            SignalStatus="GENERATED",
            RiskEligible=True,
            EligibilityNote="ELIGIBLE",
        )
        db.add(sig2)
        db.commit()

        fake_adapter.disconnected = True
        exec_disc = client.post(
            "/api/v1/demo-trading/execute-signal",
            json={"signal_id": sig2.SignalID, "now_utc": eval_now.isoformat()},
        )
        assert exec_disc.status_code == 200
        assert exec_disc.json()["execution_status"] == "FAILED_DISCONNECTED"

        err_logs = db.scalars(
            select(SystemLog).where(
                SystemLog.Source == "DemoExecution", SystemLog.Level == "ERROR"
            )
        ).all()
        assert len(err_logs) >= 1

        rep = client.get("/api/v1/demo-trading/report")
        assert rep.status_code == 200
        assert rep.json()["failed_execution_count"] >= 1
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_p9_tc09_and_tc10_monitor_auto_execution_and_live_account_auto_halt(tmp_path):
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    _reset_runtime_trading_state(db)
    start = datetime(2026, 2, 1, 0, 0)
    # 320 M15 bars -> last bar opens at start + 319*15m, closes at start + 320*15m (Wed 08:00 UTC)
    fresh_now = start + timedelta(minutes=15 * 320 + 2)
    fake_adapter = _FakeDemoAdapter(eval_now=fresh_now)

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_demo_adapter] = lambda: fake_adapter
    client = TestClient(app)

    try:
        ingestion = MarketDataIngestionService(db=db)
        account = AccountSummary(
            login=900001,
            company="FakeBroker",
            server="FakeBroker-Demo",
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

        _, model1 = TrainingService(db=db, storage_root=tmp_path).run_training_sync(
            symbol_id=symbol.SymbolID,
            model_type="logistic_regression",
            feature_scope="MTF",
            horizon_bars=8,
        )
        assert client.post(f"/api/v1/models/{model1.ModelID}/approve").status_code == 200

        # Confluence gate disabled by _reset_runtime_trading_state above.
        monitor = SignalMonitor()
        monitor._symbol_id = symbol.SymbolID
        monitor._buy_threshold = 0.01
        monitor._sell_threshold = 0.01

        # P9-TC-09 (Part 1): Auto-trading OFF by default -> signal-only, zero orders
        res_off = monitor.run_cycle(db=db, adapter=fake_adapter, now_utc=fresh_now)
        assert res_off["signal_created"] is True
        assert res_off["auto_trade_id"] is None
        assert len(fake_adapter.submitted_orders) == 0

        # P9-TC-09 (Part 2): Enable auto-trading manually -> new M15 bar executes through RiskEngine
        DemoExecutionService(db=db, adapter=fake_adapter).set_auto_trading(
            enabled=True, confirm_demo_only=True
        )
        next_bar_open = start + timedelta(minutes=15 * 320)
        next_now = next_bar_open + timedelta(minutes=17)
        fake_adapter.eval_now = next_now
        _seed_candles(
            ingestion,
            broker.BrokerID,
            symbol.SymbolID,
            "M15",
            next_bar_open,
            timedelta(minutes=15),
            1,
        )

        res_on = monitor.run_cycle(db=db, adapter=fake_adapter, now_utc=next_now)
        assert res_on["signal_created"] is True
        assert res_on["auto_trade_id"] is not None
        assert len(fake_adapter.submitted_orders) == 1
        assert monitor.status()["auto_executions_attempted"] == 1

        # Repeating run_cycle on the same candle must not duplicate order
        res_repeat = monitor.run_cycle(db=db, adapter=fake_adapter, now_utc=next_now)
        assert res_repeat["signal_created"] is False
        assert res_repeat["auto_trade_id"] is None
        assert len(fake_adapter.submitted_orders) == 1

        # P9-TC-10: Non-demo account during auto-trading cycle auto-triggers Emergency Stop
        fake_adapter.live_account = True
        live_bar_open = start + timedelta(minutes=15 * 321)
        live_now = live_bar_open + timedelta(minutes=17)
        fake_adapter.eval_now = live_now
        _seed_candles(
            ingestion,
            broker.BrokerID,
            symbol.SymbolID,
            "M15",
            live_bar_open,
            timedelta(minutes=15),
            1,
        )
        res_live = monitor.run_cycle(db=db, adapter=fake_adapter, now_utc=live_now)
        assert res_live["auto_trade_id"] is None
        assert len(fake_adapter.submitted_orders) == 1

        stop_after = RiskService(db=db).get_emergency_stop_status()
        assert stop_after["active"] is True
        assert stop_after["auto_trading_enabled"] is False
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
        shutil.rmtree(tmp_path, ignore_errors=True)
