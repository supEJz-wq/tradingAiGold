from datetime import timedelta

import numpy as np
import pandas as pd

TIMEFRAME_DELTAS: dict[str, timedelta] = {
    "M15": timedelta(minutes=15),
    "H1": timedelta(hours=1),
    "H4": timedelta(hours=4),
    "D1": timedelta(days=1),
}

HTF_EXPORT_COLUMNS: list[str] = [
    "close",
    "high",
    "low",
    "ema_9",
    "ema_21",
    "ema_50",
    "rsi_14",
    "atr_14",
    "atr_pct",
    "ema_9_21_diff_atr",
    "ema_21_50_diff_atr",
    "momentum_5",
    "roc_5",
    "volatility_ratio",
    "volatility_regime",
    "trend_dir",
    "last_swing_high",
    "last_swing_low",
]


def synchronize_higher_timeframes(
    m15_df: pd.DataFrame,
    htf_frames: dict[str, pd.DataFrame],
) -> pd.DataFrame:
    """Point-in-time join of completed H1, H4, and D1 features onto M15 rows.

    A higher-timeframe candle is visible once `open_time_utc + tf_delta <= m15_decision_time_utc`.
    """
    base = m15_df.copy()
    base["open_time_utc"] = pd.to_datetime(base["open_time_utc"])
    base = base.sort_values("open_time_utc").reset_index(drop=True)
    base["decision_time_utc"] = base["open_time_utc"] + TIMEFRAME_DELTAS["M15"]

    for tf in ("H1", "H4", "D1"):
        prefix = tf.lower()
        htf = htf_frames.get(tf)
        if htf is None or htf.empty:
            for col in HTF_EXPORT_COLUMNS:
                base[f"{prefix}_{col}"] = np.nan
            continue

        htf_prep = htf.copy()
        htf_prep["open_time_utc"] = pd.to_datetime(htf_prep["open_time_utc"])
        htf_prep = htf_prep.sort_values("open_time_utc").reset_index(drop=True)
        htf_prep["close_time_utc"] = htf_prep["open_time_utc"] + TIMEFRAME_DELTAS[tf]

        cols_to_keep = ["close_time_utc"] + [c for c in HTF_EXPORT_COLUMNS if c in htf_prep.columns]
        htf_slice = pd.DataFrame(htf_prep[cols_to_keep]).rename(
            columns={c: f"{prefix}_{c}" for c in cols_to_keep if c != "close_time_utc"}
        )

        base = pd.merge_asof(
            base,
            htf_slice,
            left_on="decision_time_utc",
            right_on="close_time_utc",
            direction="backward",
            allow_exact_matches=True,
        ).drop(columns=["close_time_utc"])

    # Previous completed daily high/low distances normalized by M15 ATR
    safe_m15_atr = base["atr_14"].replace(0.0, np.nan)
    if "d1_high" in base.columns and "d1_low" in base.columns:
        base["dist_to_prev_d1_high_atr"] = (base["d1_high"] - base["close"]) / safe_m15_atr
        base["dist_to_prev_d1_low_atr"] = (base["close"] - base["d1_low"]) / safe_m15_atr
    else:
        base["dist_to_prev_d1_high_atr"] = np.nan
        base["dist_to_prev_d1_low_atr"] = np.nan

    # Multi-timeframe trend alignment score (-4 to +4)
    trend_cols = [
        c
        for c in ("trend_dir", "h1_trend_dir", "h4_trend_dir", "d1_trend_dir")
        if c in base.columns
    ]
    base["mtf_trend_alignment"] = base[trend_cols].fillna(0).sum(axis=1)

    return base

