"""Engine decider modes: AI_ONLY / BRAIN_ONLY / BOTH as one source of truth."""

import json
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models.brain import BrainLink, BrainNode
from app.models.signals import TradingSignal
from app.models.system import AppSetting, SystemLog
from app.services.brain.service import scenario_fingerprint
from app.services.execution.service import DemoExecutionService
from app.services.signals.service import SignalEngineService


def _db() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            AppSetting.__table__,
            SystemLog.__table__,
            BrainNode.__table__,
            BrainLink.__table__,
        ],
    )
    return Session(engine)


def _set_legacy(db: Session, value: str) -> None:
    row = db.get(AppSetting, "signals.use_second_brain")
    if row is None:
        db.add(
            AppSetting(
                SettingKey="signals.use_second_brain",
                SettingValue=value,
                Description="test toggle",
            )
        )
    else:
        row.SettingValue = value
    db.commit()


def _win_trade(db: Session, idx: int, direction: str, pnl: float) -> None:
    # Explicit IDs: BigInteger PKs are SQL Server identities and do not
    # autoincrement under SQLite.
    db.add(
        BrainNode(
            BrainNodeID=1000 + idx,
            Title=f"Win trade · Backtest · {direction} · +${pnl:.2f} · t{idx}",
            Kind="TRADE",
            Status="WIN",
            Direction="BOTH",
            SourceType="BACKTEST",
            SourceRef=f"backtest-win-{direction}-{idx}",
            RulesText=(
                f"Winning backtest trade: direction {direction} 2600.00 -> 2610.00, "
                f"net PnL ${pnl:.2f} (2026-01-10T09:30:00 to 2026-01-10T09:45:00)."
            ),
            TradeCount=1,
            WinRate=1.0,
        )
    )


def _signal(direction: str) -> TradingSignal:
    return TradingSignal(
        SignalID=77,
        SymbolID=1,
        ModelID=1,
        ModelVersion="model-v1",
        DecisionTimeframe="M15",
        CandleOpenTimeUTC=datetime(2026, 1, 10, 9, 30),
        PredictionTimeUTC=datetime(2026, 1, 10, 9, 45),
        ReferencePrice=Decimal("2600.00000"),
        SpreadPoints=20,
        BuyProbability=Decimal("0.650000"),
        SellProbability=Decimal("0.150000"),
        HoldProbability=Decimal("0.200000"),
        FinalSignal=direction,
        SignalStatus="GENERATED",
        RiskEligible=True,
        EligibilityNote="ELIGIBLE",
    )


def _base_scenario() -> dict:
    return {
        "direction": "SELL",  # brain-only probes overwrite this per direction
        "model_version": "model-v1",
        "timeframe": "M15",
        "session": "London",
        "news": {
            "bias": "NEUTRAL",
            "mode": "QUIET",
            "aligned_pillars": 0,
            "total_active_pillars": 0,
        },
    }


def test_engine_mode_defaults_and_legacy_fallback():
    db = _db()
    svc = SignalEngineService(db=db)
    assert svc.get_engine_mode() == "AI_ONLY"
    assert svc.is_second_brain_enabled() is False

    _set_legacy(db, "true")
    assert svc.get_engine_mode() == "BOTH"
    assert svc.is_second_brain_enabled() is True

    _set_legacy(db, "false")
    assert svc.get_engine_mode() == "AI_ONLY"
    db.close()


def test_set_engine_mode_syncs_legacy_key_and_status():
    db = _db()
    svc = SignalEngineService(db=db)
    svc._log_system_event = lambda *a, **k: None  # SystemLog PK is a SQL Server identity

    status = svc.set_engine_mode("BRAIN_ONLY")
    assert status["mode"] == "BRAIN_ONLY"
    assert status["enabled"] is True
    assert db.get(AppSetting, "signals.use_second_brain").SettingValue == "true"
    assert db.get(AppSetting, "signals.engine_mode").SettingValue == "BRAIN_ONLY"

    status = svc.set_engine_mode("AI_ONLY")
    assert status["mode"] == "AI_ONLY"
    assert status["enabled"] is False
    assert db.get(AppSetting, "signals.use_second_brain").SettingValue == "false"

    # Legacy toggle maps onto BOTH / AI_ONLY.
    assert svc.set_second_brain_enabled(True)["mode"] == "BOTH"
    assert svc.set_second_brain_enabled(False)["mode"] == "AI_ONLY"

    with pytest.raises(ValueError):
        svc.set_engine_mode("BRAIN_ONLY_OR_AI")
    db.close()


def test_brain_only_aggregate_edge_decides_direction():
    db = _db()
    for idx in range(10):
        _win_trade(db, idx, "BUY", 100.0)
        _win_trade(db, 100 + idx, "SELL", 50.0)
    db.commit()

    direction, note, details = SignalEngineService(db=db)._brain_only_decision(_base_scenario())
    assert direction == "BUY"
    assert "BRAIN_ONLY_AGG BUY" in note
    assert details["aggregate"]["BUY"] == {"n": 10, "avg": 100.0}
    assert details["aggregate"]["SELL"] == {"n": 10, "avg": 50.0}
    db.close()


def test_brain_only_ambiguous_below_min_edge_holds():
    db = _db()
    for idx in range(10):
        _win_trade(db, idx, "BUY", 53.0)
        _win_trade(db, 100 + idx, "SELL", 50.0)
    db.commit()

    direction, note, _ = SignalEngineService(db=db)._brain_only_decision(_base_scenario())
    assert direction is None
    assert "BRAIN_ONLY_AMBIGUOUS" in note
    db.close()


def test_brain_only_context_recall_takes_precedence():
    db = _db()
    stored = {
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
    stored["fingerprint"] = scenario_fingerprint(stored)
    db.add(
        BrainNode(
            BrainNodeID=9001,
            Title="Win trade · Demo · ctx-1 · +$40.00",
            Kind="TRADE",
            Status="WIN",
            Direction="BOTH",
            SourceType="FORWARD",
            SourceRef="demo-trade-ctx-1",
            RulesText="Winning demo trade: direction BUY.",
            Notes=json.dumps({"type": "scenario_memory", "scenario": stored}),
            TradeCount=1,
            ExpectancyR=1.8,
        )
    )
    db.commit()

    base = _base_scenario()
    base["news"] = {
        "bias": "BUY",
        "mode": "HEADLINE_DRIVEN",
        "aligned_pillars": 3,
        "total_active_pillars": 4,
    }
    direction, note, _ = SignalEngineService(db=db)._brain_only_decision(base)
    assert direction == "BUY"
    assert "BRAIN_ONLY_CTX BUY" in note
    db.close()


def test_execution_recheck_follows_brain_only_mode():
    db = _db()
    svc = SignalEngineService(db=db)
    svc._log_system_event = lambda *a, **k: None  # SystemLog PK is a SQL Server identity
    svc.set_engine_mode("BRAIN_ONLY")
    for idx in range(10):
        _win_trade(db, idx, "BUY", 100.0)
        _win_trade(db, 100 + idx, "SELL", 50.0)
    db.commit()

    exec_svc = DemoExecutionService(db=db, adapter=object())  # type: ignore[arg-type]
    ok_buy, msg_buy, _ = exec_svc._recheck_second_brain(_signal("BUY"))
    assert ok_buy is True
    assert "BRAIN_ONLY_RECHECK_OK" in msg_buy

    ok_sell, msg_sell, _ = exec_svc._recheck_second_brain(_signal("SELL"))
    assert ok_sell is False
    assert "BRAIN_ONLY_RECHECK_BLOCKED" in msg_sell

    svc.set_engine_mode("AI_ONLY")
    ok_off, msg_off, _ = exec_svc._recheck_second_brain(_signal("SELL"))
    assert ok_off is True
    assert "AI_ONLY" in msg_off
    db.close()
