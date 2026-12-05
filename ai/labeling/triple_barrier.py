import numpy as np
import pandas as pd

LABEL_HOLD = 0
LABEL_BUY = 1
LABEL_SELL = 2

LABEL_NAMES: dict[int, str] = {
    LABEL_HOLD: "HOLD",
    LABEL_BUY: "BUY",
    LABEL_SELL: "SELL",
}


def _evaluate_direction(
    highs: np.ndarray,
    lows: np.ndarray,
    start_idx: int,
    horizon_bars: int,
    tp_level: float,
    sl_level: float,
    is_long: bool,
) -> tuple[bool, int]:
    """Return (won_tp_first, bars_to_exit) with conservative ambiguous-bar resolution."""
    end_idx = min(start_idx + horizon_bars + 1, len(highs))
    for offset, j in enumerate(range(start_idx + 1, end_idx), start=1):
        if is_long:
            hit_tp = highs[j] >= tp_level
            hit_sl = lows[j] <= sl_level
        else:
            hit_tp = lows[j] <= tp_level
            hit_sl = highs[j] >= sl_level

        # Conservative rule: if both TP and SL are breached in the same candle, assume SL first.
        if hit_tp and hit_sl:
            return False, offset
        if hit_sl:
            return False, offset
        if hit_tp:
            return True, offset
    return False, horizon_bars


def label_triple_barrier(
    df: pd.DataFrame,
    horizon_bars: int = 16,
    tp_atr_mult: float = 1.5,
    sl_atr_mult: float = 1.0,
    default_spread_points: int = 20,
    point_size: float = 0.01,
) -> pd.DataFrame:
    """Assign cost-aware BUY/SELL/HOLD labels using future SL/TP barriers.

    Rows without a complete `horizon_bars` future window or valid ATR are excluded.
    """
    out = df.copy().reset_index(drop=True)
    n = len(out)
    if n <= horizon_bars:
        return pd.DataFrame(columns=pd.Index([*out.columns, "label", "long_r", "short_r"]))

    closes = out["close"].to_numpy(dtype=float)
    highs = out["high"].to_numpy(dtype=float)
    lows = out["low"].to_numpy(dtype=float)
    atrs = out["atr_14"].to_numpy(dtype=float)
    spreads = (
        out["spread_points"].to_numpy(dtype=float)
        if "spread_points" in out.columns
        else np.full(n, float(default_spread_points))
    )

    labels = np.full(n, -1, dtype=int)
    long_r = np.zeros(n, dtype=float)
    short_r = np.zeros(n, dtype=float)

    for i in range(n - horizon_bars):
        atr = atrs[i]
        if np.isnan(atr) or atr <= 0.0:
            continue

        entry = closes[i]
        cost = max(0.0, spreads[i]) * point_size
        tp_dist = tp_atr_mult * atr
        sl_dist = sl_atr_mult * atr
        if sl_dist <= 0.0:
            continue

        long_win, _ = _evaluate_direction(
            highs,
            lows,
            i,
            horizon_bars,
            tp_level=entry + tp_dist + cost,
            sl_level=entry - sl_dist + cost,
            is_long=True,
        )
        short_win, _ = _evaluate_direction(
            highs,
            lows,
            i,
            horizon_bars,
            tp_level=entry - tp_dist - cost,
            sl_level=entry + sl_dist - cost,
            is_long=False,
        )

        rr = tp_dist / sl_dist
        cost_r = cost / sl_dist
        long_r[i] = (rr - cost_r) if long_win else (-1.0 - cost_r)
        short_r[i] = (rr - cost_r) if short_win else (-1.0 - cost_r)

        if long_win and not short_win:
            labels[i] = LABEL_BUY
        elif short_win and not long_win:
            labels[i] = LABEL_SELL
        else:
            labels[i] = LABEL_HOLD

    out["label"] = labels
    out["long_r"] = long_r
    out["short_r"] = short_r
    return pd.DataFrame(out.loc[out["label"] >= 0]).reset_index(drop=True)

