import pandas as pd

from ai.features.indicators import add_technical_indicators
from ai.features.structure import add_market_structure
from ai.features.synchronizer import synchronize_higher_timeframes

FEATURE_SET_VERSION = "v2.0.0"

FEATURE_COLUMNS: list[str] = [
    "ema_9",
    "ema_21",
    "ema_50",
    "ema_9_21_diff_atr",
    "ema_21_50_diff_atr",
    "rsi_14",
    "atr_14",
    "atr_pct",
    "roc_5",
    "roc_14",
    "momentum_5",
    "momentum_14",
    "rolling_vol_20",
    "volatility_ratio",
    "volatility_regime",
    "body_ratio",
    "upper_wick_ratio",
    "lower_wick_ratio",
    "candle_direction",
    "trend_dir",
    "dist_to_swing_high_atr",
    "dist_to_swing_low_atr",
    "breakout_up_dist_atr",
    "breakout_down_dist_atr",
    "is_asian_session",
    "is_london_session",
    "is_ny_session",
    "is_london_ny_overlap",
    "tick_volume",
    "spread_points",
    # v2 scale-free / regime features (M15 level; HTF exports unchanged)
    "momentum_5_atr",
    "momentum_14_atr",
    "rsi_slope_5",
    "rsi_slope_14",
    "ema50_dist_atr",
    "close_to_ema9_atr",
    "bollinger_pct_b",
    "bollinger_width_atr",
    "adx_14",
    "di_diff_14",
    "atr_rel_range_100",
    "vwap96_dist_atr",
    "spread_atr_ratio",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "h1_rsi_14",
    "h1_atr_pct",
    "h1_ema_9_21_diff_atr",
    "h1_ema_21_50_diff_atr",
    "h1_momentum_5",
    "h1_volatility_ratio",
    "h1_trend_dir",
    "h4_rsi_14",
    "h4_atr_pct",
    "h4_ema_9_21_diff_atr",
    "h4_ema_21_50_diff_atr",
    "h4_momentum_5",
    "h4_volatility_ratio",
    "h4_trend_dir",
    "d1_rsi_14",
    "d1_atr_pct",
    "d1_ema_9_21_diff_atr",
    "d1_ema_21_50_diff_atr",
    "d1_volatility_ratio",
    "d1_trend_dir",
    "dist_to_prev_d1_high_atr",
    "dist_to_prev_d1_low_atr",
    "mtf_trend_alignment",
]


def compute_timeframe_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute indicators and market structure for a single timeframe."""
    if df.empty:
        return df.copy()
    enriched = add_technical_indicators(df)
    return add_market_structure(enriched)


def build_multi_timeframe_features(
    candles_by_tf: dict[str, pd.DataFrame],
) -> pd.DataFrame:
    """Build synchronized, leak-free M15 + H1/H4/D1 feature matrix."""
    m15_raw = candles_by_tf.get("M15")
    if m15_raw is None or m15_raw.empty:
        return pd.DataFrame()

    m15_feat = compute_timeframe_features(m15_raw)
    htf_feats: dict[str, pd.DataFrame] = {}
    for tf in ("H1", "H4", "D1"):
        raw = candles_by_tf.get(tf)
        if raw is not None and not raw.empty:
            htf_feats[tf] = compute_timeframe_features(raw)

    return synchronize_higher_timeframes(m15_feat, htf_feats)

