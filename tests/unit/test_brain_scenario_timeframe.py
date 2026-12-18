"""Backtest-win scenario reconstruction: M15 timeframe fallback (symmetric).

Older harvested backtest nodes store no timeframe. Without the fallback a
backtest win can score at most 45 (direction 35 + session 10) and can
never reach the 50-point context-recall bar in EITHER direction, while
demo wins (full scenarios) score 60-100 — a structural BUY/SELL asymmetry
in BRAIN_ONLY mode. GoldAI backtests decide on M15 bars, so the fallback
is the system timeframe, applied identically to BUY and SELL nodes.
"""

from app.models.brain import BrainNode
from app.services.brain.service import _scenario_of_node, score_scenario_match


def _backtest_win(direction: str) -> BrainNode:
    return BrainNode(
        Title="Win trade · Backtest #33 · 2026-04-10 14:45 · +$35.09 · abc123",
        Kind="TRADE",
        Status="WIN",
        Direction="BOTH",
        SourceType="BACKTEST",
        SourceRef="backtest-33",
        RulesText=(
            f"Winning backtest trade from run #33: {direction} 4767.28 -> "
            "4779.05, net PnL $35.09 (2026-04-10T14:45:00 to 2026-04-10T15:30:00)."
        ),
        TagsJSON="[]",
    )


def test_backtest_scenario_timeframe_and_session_reconstructed():
    for direction in ("BUY", "SELL"):
        scenario = _scenario_of_node(_backtest_win(direction))
        assert scenario["direction"] == direction
        assert scenario["timeframe"] == "M15"
        assert scenario["session"] == "NewYork"  # 14:45 UTC


def test_backtest_win_reaches_context_bar_in_matching_session():
    current_buy = {
        "direction": "BUY",
        "timeframe": "M15",
        "session": "NewYork",
        "model_version": "some-other-model",
        "news": {"bias": "NEUTRAL", "mode": "QUIET", "aligned_pillars": 0},
    }
    stored_buy = _scenario_of_node(_backtest_win("BUY"))
    # direction 35 + session 10 + timeframe 5 = 50: exactly the recall bar.
    assert score_scenario_match(current_buy, stored_buy) == 50

    current_sell = {**current_buy, "direction": "SELL"}
    stored_sell = _scenario_of_node(_backtest_win("SELL"))
    assert score_scenario_match(current_sell, stored_sell) == 50
    # Opposite-direction wins remain excluded symmetrically.
    assert score_scenario_match(current_buy, stored_sell) is None
    assert score_scenario_match(current_sell, stored_buy) is None


def test_htf_trend_agreement_adds_symmetric_points():
    base = {
        "direction": "SELL",
        "timeframe": "M15",
        "session": "London",
        "model_version": "m1",
        "news": {},
    }
    stored = {**base, "htf": {"H1": -1, "H4": -1, "D1": -1}}
    no_htf = score_scenario_match(dict(base), stored)
    same_htf = score_scenario_match({**base, "htf": {"H1": -1, "H4": -1, "D1": -1}}, stored)
    opposite_htf = score_scenario_match({**base, "htf": {"H1": 1, "H4": 1, "D1": 1}}, stored)
    assert same_htf == no_htf + 9
    assert opposite_htf == no_htf
