import numpy as np
import pandas as pd


def add_market_structure(
    df: pd.DataFrame,
    swing_lookback: int = 3,
    sr_window: int = 20,
) -> pd.DataFrame:
    """Compute strictly causal market-structure, S/R, breakout, session, and regime features."""
    out = df.copy()
    high = out["high"].astype(float)
    low = out["low"].astype(float)
    close = out["close"].astype(float)
    safe_atr = out["atr_14"].replace(0.0, np.nan)

    # Causal swing high/low: a pivot at (t - k) is only confirmed at t using [t - 2k, t].
    window_size = 2 * swing_lookback + 1
    rolling_max = high.rolling(window=window_size, min_periods=window_size).max()
    rolling_min = low.rolling(window=window_size, min_periods=window_size).min()

    candidate_high = high.shift(swing_lookback)
    candidate_low = low.shift(swing_lookback)

    confirmed_swing_high = np.where(candidate_high == rolling_max, candidate_high, np.nan)
    confirmed_swing_low = np.where(candidate_low == rolling_min, candidate_low, np.nan)

    out["last_swing_high"] = pd.Series(confirmed_swing_high, index=out.index).ffill()
    out["last_swing_low"] = pd.Series(confirmed_swing_low, index=out.index).ffill()

    out["dist_to_swing_high_atr"] = (out["last_swing_high"] - close) / safe_atr
    out["dist_to_swing_low_atr"] = (close - out["last_swing_low"]) / safe_atr

    # Causal prior resistance/support (excluding current bar)
    prior_res = high.shift(1).rolling(window=sr_window, min_periods=sr_window).max()
    prior_sup = low.shift(1).rolling(window=sr_window, min_periods=sr_window).min()

    out["rolling_res_20"] = prior_res
    out["rolling_sup_20"] = prior_sup
    out["breakout_up_dist_atr"] = (close - prior_res) / safe_atr
    out["breakout_down_dist_atr"] = (prior_sup - close) / safe_atr

    # Trading session flags (UTC)
    hours = pd.to_datetime(out["open_time_utc"]).dt.hour
    out["is_asian_session"] = ((hours >= 0) & (hours < 8)).astype(int)
    out["is_london_session"] = ((hours >= 8) & (hours < 16)).astype(int)
    out["is_ny_session"] = ((hours >= 13) & (hours < 22)).astype(int)
    out["is_london_ny_overlap"] = ((hours >= 13) & (hours < 16)).astype(int)

    # Volatility regime: 1 = high, -1 = low, 0 = normal
    vol_ratio = out["volatility_ratio"]
    out["volatility_regime"] = np.where(
        vol_ratio > 1.25, 1, np.where(vol_ratio < 0.75, -1, 0)
    )

    # Cyclical time encodings (smooth alternative to the coarse session flags)
    ts = pd.to_datetime(out["open_time_utc"])
    hour_angle = 2.0 * np.pi * ts.dt.hour.to_numpy(dtype=float) / 24.0
    dow_angle = 2.0 * np.pi * ts.dt.dayofweek.to_numpy(dtype=float) / 7.0
    out["hour_sin"] = np.sin(hour_angle)
    out["hour_cos"] = np.cos(hour_angle)
    out["dow_sin"] = np.sin(dow_angle)
    out["dow_cos"] = np.cos(dow_angle)

    return out

