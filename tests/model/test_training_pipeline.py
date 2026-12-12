from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ai.features.pipeline import build_multi_timeframe_features
from ai.labeling.triple_barrier import label_triple_barrier
from ai.training.splits import chronological_split
from ai.training.trainer import train_and_evaluate


def _synthetic_candles(
    start: datetime, step: timedelta, count: int, freq_phase: float
) -> pd.DataFrame:
    rows = []
    for i in range(count):
        ts = start + step * i
        # Oscillating trend so BUY, SELL, and HOLD labels all occur naturally
        wave = 12.0 * np.sin(i / freq_phase) + 0.05 * i
        open_p = 2600.0 + wave
        close_p = open_p + 1.8 * np.cos(i / (freq_phase * 0.5))
        high_p = max(open_p, close_p) + 1.5
        low_p = min(open_p, close_p) - 1.5
        rows.append(
            {
                "open_time_utc": ts,
                "open": float(open_p),
                "high": float(high_p),
                "low": float(low_p),
                "close": float(close_p),
                "tick_volume": 100 + (i % 50),
                "spread_points": 15,
                "real_volume": 0,
            }
        )
    return pd.DataFrame(rows)


def _build_labeled_dataset() -> pd.DataFrame:
    start = datetime(2026, 1, 1, 0, 0)
    candles_by_tf = {
        "M15": _synthetic_candles(start, timedelta(minutes=15), 500, 10.0),
        "H1": _synthetic_candles(start, timedelta(hours=1), 150, 6.0),
        "H4": _synthetic_candles(start, timedelta(hours=4), 80, 4.0),
        "D1": _synthetic_candles(start, timedelta(days=1), 60, 3.0),
    }
    mtf_df = build_multi_timeframe_features(candles_by_tf)
    return label_triple_barrier(mtf_df, horizon_bars=12, tp_atr_mult=1.2, sl_atr_mult=1.0)


def test_chronological_split_enforces_embargo_gap():
    labeled = _build_labeled_dataset()
    splits = chronological_split(labeled, embargo_bars=12)
    assert splits.train_df["open_time_utc"].max() < splits.val_df["open_time_utc"].min()
    assert splits.val_df["open_time_utc"].max() < splits.test_df["open_time_utc"].min()
    # Verify exact row index embargo gap (>= 12 bars)
    train_idx = splits.train_df.index.to_numpy(dtype=int)
    val_idx = splits.val_df.index.to_numpy(dtype=int)
    test_idx = splits.test_df.index.to_numpy(dtype=int)
    assert int(val_idx.min()) - int(train_idx.max()) > 12
    assert int(test_idx.min()) - int(val_idx.max()) > 12


def test_all_three_models_and_scopes_train_and_evaluate():
    labeled = _build_labeled_dataset()
    for model_type in ("rule_based", "logistic_regression", "xgboost"):
        outcome = train_and_evaluate(
            labeled_df=labeled,
            model_type=model_type,
            feature_scope="MTF",
            embargo_bars=12,
        )
        assert "test" in outcome.metrics
        assert "validation" in outcome.metrics
        assert outcome.metrics["test"]["sample_count"] > 0
        assert 0.0 <= outcome.metrics["test"]["brier_multiclass"] <= 2.0

    m15_outcome = train_and_evaluate(
        labeled_df=labeled,
        model_type="xgboost",
        feature_scope="M15_ONLY",
        embargo_bars=12,
    )
    assert len(m15_outcome.feature_names) < len(outcome.feature_names)


def test_refit_on_all_ships_model_fit_on_full_dataset():
    labeled = _build_labeled_dataset()
    outcome = train_and_evaluate(
        labeled_df=labeled,
        model_type="xgboost",
        feature_scope="MTF",
        embargo_bars=12,
        refit_on_all=True,
    )
    assert outcome.refit_on_all is True
    assert outcome.metrics["refit_on_all"] is True
    assert outcome.metrics["refit_rows"] == len(labeled)
    # Split metrics still describe the pre-refit selection model.
    assert outcome.metrics["test"]["sample_count"] > 0
    # Shipped (refit) model must be usable for inference.
    row = labeled[outcome.feature_names].to_numpy(dtype=float)[:5]
    proba = outcome.model.predict_proba(row)
    assert proba.shape[0] == 5

