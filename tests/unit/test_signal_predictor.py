from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from ai.inference.predictor import SignalPredictor


class _FixedProbaModel:
    classes_ = np.array([0, 1, 2])

    def __init__(self, proba: list[float]) -> None:
        self._proba = np.array([proba], dtype=float)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return np.repeat(self._proba, len(X), axis=0)


def _feature_df() -> pd.DataFrame:
    t0 = datetime(2026, 2, 4, 14, 0)
    return pd.DataFrame(
        [
            {
                "open_time_utc": t0,
                "decision_time_utc": t0 + timedelta(minutes=15),
                "close": 2605.25,
                "spread_points": 18,
                "f1": 1.0,
                "f2": 2.0,
            }
        ]
    )


def test_p8_tc01_probability_alignment_and_thresholds():
    df = _feature_df()

    buy_bundle = {
        "model": _FixedProbaModel([0.20, 0.65, 0.15]),
        "feature_names": ["f1", "f2"],
        "model_version": "goldai_test_v1",
    }
    res_buy = SignalPredictor(buy_bundle, buy_threshold=0.50, sell_threshold=0.50).predict_latest(
        df
    )
    assert res_buy.final_signal == "BUY"
    total_prob = res_buy.buy_probability + res_buy.sell_probability + res_buy.hold_probability
    assert total_prob == pytest.approx(1.0)

    # Raising buy_threshold above 0.65 must fall back to HOLD
    res_hold = SignalPredictor(
        buy_bundle, buy_threshold=0.70, sell_threshold=0.50
    ).predict_latest(df)
    assert res_hold.final_signal == "HOLD"

    sell_bundle = {
        "model": _FixedProbaModel([0.10, 0.15, 0.75]),
        "feature_names": ["f1", "f2"],
        "model_version": "goldai_test_v1",
    }
    res_sell = SignalPredictor(
        sell_bundle, buy_threshold=0.50, sell_threshold=0.50
    ).predict_latest(df)
    assert res_sell.final_signal == "SELL"


def test_signal_predictor_rejects_missing_feature_columns():
    bundle = {"model": _FixedProbaModel([0.5, 0.3, 0.2]), "feature_names": ["f1", "missing_col"]}
    with pytest.raises(ValueError, match="Missing required feature columns"):
        SignalPredictor(bundle).predict_latest(_feature_df())

