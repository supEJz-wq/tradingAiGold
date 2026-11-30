from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ai.features.indicators import add_technical_indicators


def _synthetic_ohlcv(n: int = 80, start_price: float = 2600.0) -> pd.DataFrame:
    base_time = datetime(2026, 1, 5, 0, 0)
    rows = []
    price = start_price
    for i in range(n):
        ts = base_time + timedelta(minutes=15 * i)
        delta = 1.5 if i % 3 != 0 else -0.8
        open_p = price
        close_p = price + delta
        high_p = max(open_p, close_p) + 0.7
        low_p = min(open_p, close_p) - 0.6
        rows.append(
            {
                "open_time_utc": ts,
                "open": open_p,
                "high": high_p,
                "low": low_p,
                "close": close_p,
                "tick_volume": 100 + i,
                "spread_points": 15,
                "real_volume": 0,
            }
        )
        price = close_p
    return pd.DataFrame(rows)


def test_indicators_bounds_and_expected_columns():
    df = _synthetic_ohlcv(80)
    out = add_technical_indicators(df)

    expected_cols = {
        "ema_9",
        "ema_21",
        "ema_50",
        "rsi_14",
        "atr_14",
        "atr_pct",
        "roc_5",
        "roc_14",
        "momentum_5",
        "momentum_14",
        "rolling_vol_20",
        "volatility_ratio",
        "body_ratio",
        "upper_wick_ratio",
        "lower_wick_ratio",
        "trend_dir",
    }
    assert expected_cols.issubset(out.columns)

    valid_rsi = out["rsi_14"].dropna()
    assert (valid_rsi >= 0.0).all() and (valid_rsi <= 100.0).all()

    valid_atr = out["atr_14"].dropna()
    assert (valid_atr > 0.0).all()

    assert (out["body_ratio"] >= 0.0).all() and (out["body_ratio"] <= 1.0 + 1e-9).all()
    assert np.isin(out["trend_dir"], [-1, 0, 1]).all()
    # Uptrending synthetic series should end in bullish EMA alignment
    assert out["trend_dir"].iloc[-1] == 1

