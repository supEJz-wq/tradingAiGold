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
    """Return (won_tp_first, bars_to_exit) with conservative ambiguous-bar resolution.

    Bars are evaluated from ``start_idx`` (the entry bar) for ``horizon_bars``.
    """
    end_idx = min(start_idx + horizon_bars, len(highs))
    for offset, j in enumerate(range(start_idx, end_idx), start=1):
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
    entry_timing: str = "next_open",
    timeout_exit: str = "close",
    slippage_points: float = 5.0,
    commission_per_lot: float = 7.0,
    contract_size: float = 100.0,
) -> pd.DataFrame:
    """Assign cost-aware BUY/SELL/HOLD labels using future SL/TP barriers.

    Execution-matched defaults (v2):

    * ``entry_timing="next_open"``: the signal fires at bar ``i`` close and
      fills at bar ``i+1`` open, mirroring the backtester/live execution
      instead of assuming an impossible fill at ``close[i]``.
    * ``timeout_exit="close"``: if neither barrier is hit inside the horizon,
      the realized R is the actual close-to-entry move at the horizon close
      (the forced ``TIME_EXIT``), not a blanket ``-1R`` loss.
    * Costs in R include spread + slippage + commission. Commission in price
      terms is ``commission_per_lot / contract_size`` per lot, which cancels
      with position size when expressed in R.

    Labels still encode barrier outcome only (BUY = long TP first, SELL =
    short TP first, otherwise HOLD); ``long_r``/``short_r`` carry the
    continuous, cost-netted realized returns used by the trading metrics.

    Pass ``entry_timing="close"`` / ``timeout_exit="loss"`` for the legacy
    v1 labelling. Rows without a complete future window or valid ATR are
    excluded.
    """
    if entry_timing not in ("next_open", "close"):
        raise ValueError(f"Unsupported entry_timing: {entry_timing}")
    if timeout_exit not in ("close", "loss"):
        raise ValueError(f"Unsupported timeout_exit: {timeout_exit}")

    out = df.copy().reset_index(drop=True)
    n = len(out)
    if n <= horizon_bars:
        return pd.DataFrame(columns=pd.Index([*out.columns, "label", "long_r", "short_r"]))

    opens = out["open"].to_numpy(dtype=float)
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

    slip_price = max(0.0, float(slippage_points)) * point_size
    commission_price = (
        max(0.0, float(commission_per_lot)) / float(contract_size)
        if contract_size > 0
        else 0.0
    )

    for i in range(n - horizon_bars):
        atr = atrs[i]
        if np.isnan(atr) or atr <= 0.0:
            continue

        if entry_timing == "next_open":
            entry_idx = i + 1
            entry_raw = opens[entry_idx]
        else:
            entry_idx = i
            entry_raw = closes[i]
        if np.isnan(entry_raw) or entry_raw <= 0.0:
            continue

        spread_price = max(0.0, spreads[i]) * point_size
        cost_price = spread_price + slip_price + commission_price
        tp_dist = tp_atr_mult * atr
        sl_dist = sl_atr_mult * atr
        if sl_dist <= 0.0:
            continue
        cost_r = cost_price / sl_dist
        rr = tp_dist / sl_dist

        # Effective (post-cost) entry mirrors the backtester: longs pay the
        # spread + slippage on entry, shorts receive the bid-side entry.
        long_entry = entry_raw + cost_price
        short_entry = entry_raw - slip_price

        # Legacy "close" mode evaluated bars strictly after the signal bar.
        eval_start = entry_idx if entry_timing == "next_open" else i + 1
        long_win, _ = _evaluate_direction(
            highs,
            lows,
            eval_start,
            horizon_bars,
            tp_level=long_entry + tp_dist,
            sl_level=long_entry - sl_dist,
            is_long=True,
        )
        short_win, _ = _evaluate_direction(
            highs,
            lows,
            eval_start,
            horizon_bars,
            tp_level=short_entry - tp_dist,
            sl_level=short_entry + sl_dist,
            is_long=False,
        )

        timeout_close_idx = min(eval_start + horizon_bars - 1, n - 1)
        timeout_close = closes[timeout_close_idx]

        if long_win:
            long_r[i] = rr - cost_r
        elif timeout_exit == "close":
            long_r[i] = (timeout_close - entry_raw) / sl_dist - cost_r
        else:
            long_r[i] = -1.0 - cost_r

        if short_win:
            short_r[i] = rr - cost_r
        elif timeout_exit == "close":
            short_r[i] = (entry_raw - timeout_close) / sl_dist - cost_r
        else:
            short_r[i] = -1.0 - cost_r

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
