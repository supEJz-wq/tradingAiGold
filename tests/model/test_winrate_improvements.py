"""Tests for execution-matched labels, calibration, thresholds, features, gates."""

from dataclasses import replace
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from ai.features.indicators import add_technical_indicators
from ai.inference.predictor import SignalPredictor
from ai.labeling.triple_barrier import LABEL_HOLD, label_triple_barrier
from ai.training.calibration import (
    IsotonicCalibratedModel,
    fit_isotonic_calibration,
    sweep_thresholds,
    uniqueness_weights,
)
from ai.training.trainer import threshold_predictions
from trading.risk.engine import RiskEngine
from trading.risk.models import (
    AccountRiskState,
    MarketRiskState,
    RiskConfig,
    TradeProposal,
)


def _bars(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def test_timeout_exit_uses_actual_close_r_not_minus_one():
    base = datetime(2026, 1, 1, 0, 0)

    def bar(i, o, h, lo, c):
        return {
            "open_time_utc": base + timedelta(minutes=15 * i),
            "open": o,
            "high": h,
            "low": lo,
            "close": c,
            "atr_14": 10.0,
            "spread_points": 0,
        }

    # Signal bar 0 closes 2600; entry next open 2600. Price drifts up to
    # 2608 by horizon close (+0.8R before costs) without hitting TP/SL.
    rows = [
        bar(0, 2599.0, 2601.0, 2598.0, 2600.0),
        bar(1, 2600.0, 2604.0, 2599.0, 2603.0),
        bar(2, 2603.0, 2608.0, 2602.0, 2608.0),
        bar(3, 2608.0, 2609.0, 2607.0, 2608.0),
    ]
    labeled = label_triple_barrier(
        _bars(rows), horizon_bars=2, tp_atr_mult=1.5, sl_atr_mult=1.0
    )
    row0 = labeled.iloc[0]
    assert row0["label"] == LABEL_HOLD
    # timeout R = (2608 - 2600)/10 - cost_r > 0, definitely not -1R
    assert row0["long_r"] > 0.5
    assert row0["long_r"] < 1.0


def test_next_open_entry_ignores_gap_before_entry():
    base = datetime(2026, 1, 1, 0, 0)

    def bar(i, o, h, lo, c):
        return {
            "open_time_utc": base + timedelta(minutes=15 * i),
            "open": o,
            "high": h,
            "low": lo,
            "close": c,
            "atr_14": 10.0,
            "spread_points": 0,
        }

    # Huge gap up between close[0]=2600 and open[1]=2620: legacy close-entry
    # would already be at TP; next-open entry starts fresh at 2620.
    rows = [
        bar(0, 2599.0, 2601.0, 2598.0, 2600.0),
        bar(1, 2620.0, 2622.0, 2619.0, 2620.0),
        bar(2, 2620.0, 2621.0, 2619.0, 2620.0),
        bar(3, 2620.0, 2620.0, 2620.0, 2620.0),
    ]
    labeled = label_triple_barrier(
        _bars(rows), horizon_bars=2, tp_atr_mult=1.5, sl_atr_mult=1.0
    )
    assert labeled.iloc[0]["label"] == LABEL_HOLD
    # short timeout R ~ 0 - costs (entry 2620, close 2620)
    assert labeled.iloc[0]["short_r"] > -0.5


def test_uniqueness_weights_downweight_overlaps_and_balance_classes():
    y = np.array([0] * 80 + [1] * 10 + [2] * 10)
    w = uniqueness_weights(n=len(y), horizon_bars=16, y=y, balanced_classes=True)
    assert len(w) == 100
    assert w.mean() == pytest.approx(1.0, rel=1e-6)
    # Rare BUY/SELL classes carry higher average weight than HOLD.
    assert w[y == 1].mean() > w[y == 0].mean()
    assert w[y == 2].mean() > w[y == 0].mean()


class _ScoreModel:
    classes_ = np.array([0, 1, 2])

    def predict_proba(self, X):
        X = np.asarray(X, dtype=float)
        p_buy = 1.0 / (1.0 + np.exp(-(X[:, 0] - 0.5) * 4.0)) * 0.6
        p_sell = 0.6 - p_buy
        p_hold = 1.0 - p_buy - p_sell
        return np.column_stack([p_hold, p_buy, p_sell])


def test_isotonic_calibration_probabilities_sum_to_one():
    rng = np.random.default_rng(7)
    X = rng.normal(size=(300, 2))
    score = X[:, 0] * 2.0 + X[:, 1]
    y = np.where(score > 0.8, 1, np.where(score < -0.8, 2, 0))
    calibrated = fit_isotonic_calibration(_ScoreModel(), X, y, min_class_samples=10)
    assert isinstance(calibrated, IsotonicCalibratedModel)
    proba = calibrated.predict_proba(X[:10])
    assert proba.shape == (10, 3)
    assert np.allclose(proba.sum(axis=1), 1.0)


def test_threshold_sweep_and_margin_rule():
    rng = np.random.default_rng(3)
    n = 400
    p_buy_true = rng.uniform(0.05, 0.9, size=n)
    p_sell = rng.uniform(0.05, 0.3, size=n)
    p_hold = np.clip(1.0 - p_buy_true - p_sell, 0.01, None)
    proba = np.column_stack([p_hold, p_buy_true, p_sell])
    proba = proba / proba.sum(axis=1, keepdims=True)
    # High P(BUY) rows win in R terms by construction.
    long_r = np.where(p_buy_true > 0.65, 1.5, -1.0)
    df = pd.DataFrame({"long_r": long_r, "short_r": np.full(n, -1.0)})
    buy_thr, sell_thr, margin, details = sweep_thresholds(proba, df, min_trades=20)
    assert buy_thr >= 0.55
    assert details["directions"]["BUY"]["trade_count"] >= 20

    pred = threshold_predictions(proba, buy_thr, sell_thr, prob_margin=margin)
    assert set(np.unique(pred)).issubset({0, 1, 2})
    # A huge margin must suppress every trade.
    pred_none = threshold_predictions(proba, 0.35, 0.35, prob_margin=0.99)
    assert (pred_none == 0).all()


def test_threshold_sweep_disables_negative_lcb_direction():
    # BUY rows win (+1.5R); SELL rows always lose (-1R). The sweep must
    # keep BUY but disable SELL instead of shipping its least-bad loser.
    n_half = 200
    proba = np.array(
        [[0.1, 0.8, 0.1]] * n_half + [[0.1, 0.1, 0.8]] * n_half, dtype=float
    )
    df = pd.DataFrame(
        {
            "long_r": [1.5] * n_half + [-1.0] * n_half,
            "short_r": [-1.0] * (2 * n_half),
        }
    )
    buy_thr, sell_thr, _margin, details = sweep_thresholds(proba, df, min_trades=20)
    assert buy_thr < 0.99
    assert details["directions"]["BUY"]["disabled"] is False
    assert sell_thr == 0.99
    assert details["directions"]["SELL"]["disabled"] is True
    assert details["directions"]["SELL"]["threshold"] == 0.99
    assert details["directions"]["SELL"]["expectancy_r"] == -1.0
    # A disabled direction never fires.
    pred = threshold_predictions(proba, buy_thr, sell_thr, prob_margin=0.0)
    assert not (pred == 2).any()


def test_predictor_uses_bundle_thresholds_and_margin():
    class _Fixed:
        classes_ = np.array([0, 1, 2])

        def predict_proba(self, X):
            return np.tile(np.array([[0.30, 0.55, 0.15]]), (len(X), 1))

    bundle = {
        "model": _Fixed(),
        "feature_names": ["f1"],
        "model_version": "v-test",
        "buy_threshold": 0.50,
        "sell_threshold": 0.50,
        "prob_margin": 0.30,  # 0.55 - 0.30 = 0.25 < 0.30 -> HOLD
    }
    df = pd.DataFrame(
        [
            {
                "open_time_utc": datetime(2026, 2, 4, 14, 0),
                "close": 2600.0,
                "spread_points": 15,
                "f1": 1.0,
            }
        ]
    )
    assert SignalPredictor(bundle).predict_latest(df).final_signal == "HOLD"
    bundle["prob_margin"] = 0.10
    assert SignalPredictor(bundle).predict_latest(df).final_signal == "BUY"
    # Explicit argument still overrides the bundle.
    assert (
        SignalPredictor(bundle, buy_threshold=0.90).predict_latest(df).final_signal
        == "HOLD"
    )


def test_v2_indicator_columns_present_and_finite():
    base = datetime(2026, 1, 5, 0, 0)
    rows = []
    price = 2600.0
    for i in range(160):
        o, c = price, price + (1.5 if i % 3 else -0.8)
        rows.append(
            {
                "open_time_utc": base + timedelta(minutes=15 * i),
                "open": o,
                "high": max(o, c) + 0.7,
                "low": min(o, c) - 0.6,
                "close": c,
                "tick_volume": 100 + i,
                "spread_points": 15,
                "real_volume": 0,
            }
        )
        price = c
    out = add_technical_indicators(pd.DataFrame(rows))
    for col in (
        "momentum_5_atr",
        "momentum_14_atr",
        "adx_14",
        "bollinger_pct_b",
        "atr_rel_range_100",
        "vwap96_dist_atr",
        "spread_atr_ratio",
    ):
        assert col in out.columns
        tail = out[col].iloc[-20:]
        assert np.isfinite(tail.to_numpy(dtype=float)).all()


def _proposal() -> TradeProposal:
    now = datetime(2026, 2, 4, 14, 0)
    return TradeProposal(
        symbol_name="XAUUSD",
        direction="BUY",
        entry_price=2600.0,
        stop_loss_price=2595.0,
        take_profit_price=2607.5,
        idempotency_key="k-1",
        signal_time_utc=now,
        model_approved=True,
        model_active=True,
        signal_eligible=True,
        reference_price=2600.0,
        atr_value=5.0,
    )


def _account(**kw) -> AccountRiskState:
    base = AccountRiskState(
        is_demo=True,
        equity=10000.0,
        balance=10000.0,
        peak_equity=10000.0,
        daily_starting_equity=10000.0,
    )
    return replace(base, **kw) if kw else base


def _market(**kw) -> MarketRiskState:
    now = datetime(2026, 2, 4, 14, 0, 10)
    base = MarketRiskState(
        mt5_connected=True,
        quote_timestamp_utc=now - timedelta(seconds=5),
        now_utc=now,
        spread_points=20,
        atr_value=5.0,
    )
    return replace(base, **kw) if kw else base


def test_risk_entry_drift_spread_atr_and_cooldown_gates():
    engine = RiskEngine()

    drifted = replace(_proposal(), entry_price=2603.0)  # 0.6 x ATR drift
    codes = {v.rule_code for v in engine.validate_trade(drifted, _account(), _market()).violations}
    assert "ENTRY_DRIFT_TOO_HIGH" in codes

    wide = _market(spread_points=200)  # 200*0.01/5 = 0.4 x ATR
    codes = {v.rule_code for v in engine.validate_trade(_proposal(), _account(), wide).violations}
    assert "SPREAD_TOO_HIGH_IN_ATR_TERMS" in codes

    recent = _account(last_trade_at_utc=datetime(2026, 2, 4, 13, 0))
    codes = {v.rule_code for v in engine.validate_trade(_proposal(), recent, _market()).violations}
    assert "COOLDOWN_ACTIVE" in codes

    # Clean proposal still approves.
    decision = engine.validate_trade(_proposal(), _account(), _market())
    assert decision.approved is True


def test_search_and_ablation_utilities_smoke():
    from ai.evaluation.ablation import permutation_ablation
    from ai.training.search import run_hyperparameter_search
    from ai.training.trainer import build_estimator, fit_estimator, get_feature_columns
    from tests.model.test_training_pipeline import _build_labeled_dataset

    labeled = _build_labeled_dataset()
    feature_names = get_feature_columns("M15_ONLY")

    result = run_hyperparameter_search(
        labeled,
        feature_names,
        n_iter=2,
        seed=1,
        n_splits=2,
        embargo_bars=12,
    )
    assert result["n_iter"] == 2
    assert len(result["history"]) == 2

    model = build_estimator("xgboost", feature_names, {})
    X = labeled[feature_names].to_numpy(dtype=float)[:200]
    y = labeled["label"].to_numpy(dtype=int)[:200]
    fit_estimator(model, X, y, "xgboost", 12)
    ablation = permutation_ablation(model, X, y, feature_names, n_repeats=1)
    assert len(ablation) == len(feature_names)
    assert ablation[0]["logloss_increase_mean"] >= ablation[-1]["logloss_increase_mean"]


def test_risk_config_validates_new_gate_bounds():
    with pytest.raises(ValueError, match="max_entry_drift_atr"):
        RiskConfig(max_entry_drift_atr=0.0)
    with pytest.raises(ValueError, match="cooldown_minutes"):
        RiskConfig(cooldown_minutes=-1)
