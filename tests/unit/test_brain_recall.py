import json

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.base import Base
from app.models.brain import BrainLink, BrainNode
from app.services.brain.service import (
    BrainService,
    normalize_direction,
    scenario_fingerprint,
    score_scenario_match,
    session_of_utc,
)


def _scenario(**overrides):
    base = {
        "direction": "BUY",
        "model_version": "model-v1",
        "timeframe": "M15",
        "session": "London",
        "news": {
            "bias": "BUY",
            "score": 0.6,
            "confidence": 0.7,
            "mode": "HEADLINE_DRIVEN",
            "aligned_pillars": 3,
            "total_active_pillars": 4,
            "reasons": ["cooler CPI"],
        },
    }
    base.update(overrides)
    return base


def test_normalize_direction_and_session():
    assert normalize_direction("LONG") == "BUY"
    assert normalize_direction("sell") == "SELL"
    assert normalize_direction("BOTH") is None
    assert session_of_utc("2026-01-10T09:30:00") == "London"
    assert session_of_utc("2026-01-10T15:00:00") == "NewYork"
    assert session_of_utc("not-a-date") is None


def test_score_same_scenario_is_high_and_opposite_is_excluded():
    current = _scenario()
    assert score_scenario_match(current, _scenario()) == 100
    # Opposite direction can never be "the same scenario".
    assert score_scenario_match(current, _scenario(direction="SELL")) is None
    # Direction alone (35) stays below the recall threshold.
    direction_only = _scenario(model_version="other", session="Tokyo", timeframe="H1")
    direction_only["news"] = {"bias": "NEUTRAL", "mode": "QUIET", "aligned_pillars": 0}
    assert score_scenario_match(current, direction_only) == 35


def test_fingerprint_exact_core_and_indicator_bonus():
    current = _scenario(entry_price=2600.0)
    stored = _scenario(entry_price=2750.0)  # different price, same core
    assert scenario_fingerprint(current) == scenario_fingerprint(stored)
    stored["fingerprint"] = scenario_fingerprint(stored)
    current["fingerprint"] = scenario_fingerprint(current)
    # Exact core scenario wins outright even if everything else differs.
    stored["indicators"] = {"trend_dir": -1, "rsi_14": 20.0, "ema_21_50_diff_atr": -0.5}
    assert score_scenario_match(current, stored) == 100

    # Without fingerprint/indicators, direction-only scores 35; agreeing
    # indicators add trend 5 + RSI proximity 3 + EMA-diff sign 2 = 45.
    bare_stored = _scenario(model_version="other", session="Tokyo", timeframe="H1")
    bare_stored["news"] = {"bias": "NEUTRAL", "mode": "QUIET", "aligned_pillars": 0}
    assert score_scenario_match(current, bare_stored) == 35
    bare_stored["indicators"] = {
        "trend_dir": 1,
        "rsi_14": 55.0,
        "ema_21_50_diff_atr": 0.3,
    }
    current_ind = _scenario(
        indicators={"trend_dir": 1, "rsi_14": 60.0, "ema_21_50_diff_atr": 0.4}
    )
    assert score_scenario_match(current_ind, bare_stored) == 45


def test_execution_recheck_gates_on_toggle_and_confirmation():
    from datetime import datetime
    from decimal import Decimal

    from app.models.signals import TradingSignal
    from app.models.system import AppSetting, SystemLog
    from app.services.execution.service import DemoExecutionService
    from app.services.signals.service import SignalEngineService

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
    with Session(engine) as db:
        signal = TradingSignal(
            SignalID=99,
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
            FinalSignal="BUY",
            SignalStatus="GENERATED",
            RiskEligible=True,
            EligibilityNote="ELIGIBLE",
        )
        exec_svc = DemoExecutionService(db=db, adapter=object())  # type: ignore[arg-type]
        sig_svc = SignalEngineService(db=db)

        def _set_toggle(value: str) -> None:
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

        # Toggle ON but no WIN strategy supports BUY -> blocked.
        _set_toggle("true")
        assert sig_svc.is_second_brain_enabled() is True
        ok, msg, _ = exec_svc._recheck_second_brain(signal)
        assert ok is False
        assert "SECOND_BRAIN_NO_WIN_MATCH" in msg

        # A LONG WIN strategy exists -> confirmed (recall advisory only).
        db.add(
            BrainNode(
                BrainNodeID=10,
                Title="Proven BUY strategy",
                Kind="STRATEGY",
                Status="WIN",
                Direction="LONG",
                SourceType="BACKTEST",
                TradeCount=100,
                ExpectancyR=0.4,
                ProfitFactor=1.5,
                Strength=0.9,
            )
        )
        db.commit()
        ok, msg, _ = exec_svc._recheck_second_brain(signal)
        assert ok is True
        assert "SECOND_BRAIN_CONFIRMED" in msg

        # Toggle OFF -> recheck is a no-op pass, even with no WIN nodes.
        db.delete(db.get(BrainNode, 10))
        db.commit()
        _set_toggle("false")
        ok, msg, _ = exec_svc._recheck_second_brain(signal)
        assert ok is True
        assert "RECHECK_OFF" in msg


def test_find_similar_wins_recalls_matching_past_win():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[BrainNode.__table__, BrainLink.__table__])
    with Session(engine) as db:
        matching = _scenario()
        db.add(
            BrainNode(
                BrainNodeID=1,
                Title="Win trade · Demo · 1 · +$40.00",
                Kind="TRADE",
                Status="WIN",
                Direction="BOTH",
                SourceType="FORWARD",
                SourceRef="demo-trade-1",
                TradeCount=1,
                WinRate=1.0,
                ExpectancyR=1.8,
                NetReturnR=1.8,
                Strength=0.8,
                RulesText="Winning demo trade #1 from model model-v1: direction BUY, PnL $40.",
                TagsJSON=json.dumps(["news-buy", "aligned", "cpi"]),
                Notes=json.dumps({"type": "scenario_memory", "scenario": matching}),
            )
        )
        # Legacy node: only news_memory notes (no scenario block) + rules text.
        db.add(
            BrainNode(
                BrainNodeID=2,
                Title="Win trade · Demo · 2 · +$25.00",
                Kind="TRADE",
                Status="WIN",
                Direction="BOTH",
                SourceType="FORWARD",
                SourceRef="demo-trade-2",
                TradeCount=1,
                WinRate=1.0,
                ExpectancyR=1.0,
                NetReturnR=1.0,
                Strength=0.7,
                RulesText="Winning demo trade #2 from model model-v1: direction BUY, PnL $25.",
                TagsJSON=json.dumps(["news-buy", "aligned"]),
                Notes=json.dumps(
                    {
                        "type": "news_memory",
                        "bias": "BUY",
                        "score": 0.5,
                        "confidence": 0.6,
                        "mode": "HEADLINE_DRIVEN",
                        "aligned_pillars": 3,
                        "total_active_pillars": 4,
                        "reasons": ["cooler CPI"],
                    }
                ),
            )
        )
        # Opposite-direction past win must never be recalled for a BUY setup.
        db.add(
            BrainNode(
                BrainNodeID=3,
                Title="Win trade · Demo · 3 · +$30.00",
                Kind="TRADE",
                Status="WIN",
                Direction="BOTH",
                SourceType="FORWARD",
                SourceRef="demo-trade-3",
                TradeCount=1,
                WinRate=1.0,
                ExpectancyR=2.0,
                NetReturnR=2.0,
                Strength=0.9,
                RulesText="Winning demo trade #3 from model model-v1: direction SELL, PnL $30.",
                TagsJSON=json.dumps(["news-sell"]),
                Notes=json.dumps(
                    {
                        "type": "scenario_memory",
                        "scenario": _scenario(
                            direction="SELL",
                            news={
                                "bias": "SELL",
                                "mode": "HEADLINE_DRIVEN",
                                "aligned_pillars": 3,
                            },
                        ),
                    }
                ),
            )
        )
        db.commit()

        result = BrainService(db=db).find_similar_wins(_scenario())
        assert result["found"] is True
        assert result["match_count"] == 2
        assert result["best_match"]["title"] == "Win trade · Demo · 1 · +$40.00"
        assert result["best_match"]["score"] == 100
        assert result["avg_expectancy_r"] == 1.4
        assert all(m["direction"] == "BUY" for m in result["matches"])

        sell_scenario = _scenario(
            direction="SELL",
            news={
                "bias": "SELL",
                "score": -0.5,
                "confidence": 0.6,
                "mode": "HEADLINE_DRIVEN",
                "aligned_pillars": 3,
                "total_active_pillars": 4,
                "reasons": ["hot CPI"],
            },
        )
        sell_result = BrainService(db=db).find_similar_wins(sell_scenario)
        assert sell_result["found"] is True
        assert sell_result["match_count"] == 1
        assert sell_result["best_match"]["direction"] == "SELL"
