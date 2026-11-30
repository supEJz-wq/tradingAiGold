from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ai.features.pipeline import FEATURE_COLUMNS, build_multi_timeframe_features


def _make_tf_series(
    start: datetime,
    step: timedelta,
    count: int,
    base_price: float = 2600.0,
    slope: float = 0.5,
) -> pd.DataFrame:
    rows = []
    for i in range(count):
        ts = start + step * i
        open_p = base_price + slope * i
        close_p = open_p + (0.4 if i % 2 == 0 else -0.2)
        rows.append(
            {
                "open_time_utc": ts,
                "open": open_p,
                "high": max(open_p, close_p) + 1.0,
                "low": min(open_p, close_p) - 1.0,
                "close": close_p,
                "tick_volume": 100 + i,
                "spread_points": 15,
                "real_volume": 0,
            }
        )
    return pd.DataFrame(rows)


def _build_full_dataset(start: datetime) -> dict[str, pd.DataFrame]:
    return {
        "M15": _make_tf_series(start, timedelta(minutes=15), 400, 2600.0, 0.2),
        "H1": _make_tf_series(start, timedelta(hours=1), 120, 2600.0, 0.8),
        "H4": _make_tf_series(start, timedelta(hours=4), 80, 2600.0, 2.0),
        "D1": _make_tf_series(start, timedelta(days=1), 60, 2600.0, 5.0),
    }


def test_higher_timeframe_candle_not_visible_before_close():
    start = datetime(2026, 1, 1, 0, 0)
    data = _build_full_dataset(start)

    # Corrupt the H1 candle opening at 2026-01-04 10:00 (which closes at 11:00 UTC).
    target_h1_open = datetime(2026, 1, 4, 10, 0)
    mask_h1 = data["H1"]["open_time_utc"] == target_h1_open
    assert mask_h1.any()

    baseline = build_multi_timeframe_features(data)

    perturbed = {k: v.copy() for k, v in data.items()}
    perturbed["H1"].loc[mask_h1, ["open", "high", "low", "close"]] = 9999.0
    after = build_multi_timeframe_features(perturbed)

    # At M15 open_time_utc = 10:15 (decision_time_utc = 10:30 < 11:00), H1 10:00 must NOT leak!
    before_close = baseline["open_time_utc"] <= datetime(2026, 1, 4, 10, 30)
    pd.testing.assert_frame_equal(
        baseline.loc[before_close, FEATURE_COLUMNS].reset_index(drop=True),
        after.loc[before_close, FEATURE_COLUMNS].reset_index(drop=True),
    )


def test_perturbing_future_candles_never_changes_past_features():
    start = datetime(2026, 1, 1, 0, 0)
    data = _build_full_dataset(start)
    cutoff = datetime(2026, 1, 4, 12, 0)

    baseline = build_multi_timeframe_features(data)

    perturbed = {k: v.copy() for k, v in data.items()}
    for tf, df in perturbed.items():
        future_mask = df["open_time_utc"] > cutoff
        perturbed[tf].loc[future_mask, "open"] = 8888.0
        perturbed[tf].loc[future_mask, "high"] = 9999.0
        perturbed[tf].loc[future_mask, "low"] = 7777.0
        perturbed[tf].loc[future_mask, "close"] = 9000.0
        perturbed[tf].loc[future_mask, "tick_volume"] = 999999

    after = build_multi_timeframe_features(perturbed)

    # All M15 rows whose decision_time_utc <= cutoff must be bit-for-bit identical
    safe_mask = baseline["decision_time_utc"] <= cutoff
    assert safe_mask.any()
    for col in FEATURE_COLUMNS:
        np.testing.assert_array_equal(
            baseline.loc[safe_mask, col].to_numpy(),
            after.loc[safe_mask, col].to_numpy(),
        )

