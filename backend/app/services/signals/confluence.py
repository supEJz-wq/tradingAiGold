"""Entry confluence: fundamentals/SMC-ICT checks evaluated against live candles.

The brain's fundamentals/SMC-ICT nodes are knowledge; this service is what
makes them operational at entry time. Each concept becomes a deterministic
check against current market data voting +1 (aligns with the candidate
direction), -1 (fights it) or 0 (neutral/absent):

- HTF_TREND (core): H1 EMA21/50 slope direction.
- M15_TREND: trend_dir / EMA-diff sign on the execution timeframe.
- STRUCTURE (core): swing sequence (HH/HL vs LH/LL) plus fresh BOS break.
- PREMIUM_DISCOUNT (core): position in the recent dealing range —
  longs only from discount (lower half), shorts only from premium.
- LIQUIDITY_SWEEP: recent wick raid beyond a prior swing, closing back
  inside (buy-side sweep favours SELL and vice versa).
- FVG: fresh fair-value gap in the candidate direction near price.
- RSI_MOMENTUM: momentum zone consistent with direction, not exhausted.
- VOLATILITY: ATR vs its recent mean (normal tradable band aligns;
  chaotic >2x fights; dead quiet is neutral).
- SESSION: London/New York hours align; quiet Tokyo is neutral.
- NEWS: macro bias from the news engine (neutral when no bias).

Exact-fit rule (no force-fit): if any CORE check fights (-1) the verdict
is FIGHT and the signal is blocked; otherwise at least
``MIN_ALIGNED_CHECKS`` checks must align or the verdict is WEAK and the
signal is also blocked. Only an OK verdict trades.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

#: Minimum aligned checks required for an exact-fit OK verdict.
MIN_ALIGNED_CHECKS = 4

#: Checks whose opposition alone blocks entry ("concepts fighting").
CORE_CHECKS = ("HTF_TREND", "STRUCTURE", "PREMIUM_DISCOUNT")


@dataclass(frozen=True)
class ConfluenceResult:
    verdict: str  # OK | FIGHT | WEAK
    aligned: int
    checks: dict[str, int]
    note: str


def _ema_last(values: np.ndarray, span: int) -> float | None:
    if len(values) < max(5, span // 2):
        return None
    return float(pd.Series(values).ewm(span=span, adjust=False).mean().iloc[-1])


def _swing_indices(values: np.ndarray, width: int = 2) -> list[int]:
    out: list[int] = []
    for i in range(width, len(values) - width):
        window = values[i - width : i + width + 1]
        if values[i] == window.max() and int((window == values[i]).sum()) == 1:
            out.append(i)
    return out


def _swing_lows(values: np.ndarray, width: int = 2) -> list[int]:
    out: list[int] = []
    for i in range(width, len(values) - width):
        window = values[i - width : i + width + 1]
        if values[i] == window.min() and int((window == values[i]).sum()) == 1:
            out.append(i)
    return out


def _direction_vote(raw_bias: int, direction: str) -> int:
    """+1 align, -1 fight, 0 neutral for a raw +1/-1/0 market bias."""
    if raw_bias == 0:
        return 0
    want = 1 if direction == "BUY" else -1
    return 1 if raw_bias == want else -1


def _structure_bias(m15: pd.DataFrame) -> int:
    """+1 bullish structure, -1 bearish, 0 ranging/unknown."""
    if m15.empty or len(m15) < 30:
        return 0
    highs = m15["high"].to_numpy(dtype=float)
    lows = m15["low"].to_numpy(dtype=float)
    closes = m15["close"].to_numpy(dtype=float)
    sh = _swing_indices(highs)
    sl = _swing_lows(lows)
    bias = 0
    if len(sh) >= 2 and len(sl) >= 2:
        if highs[sh[-1]] > highs[sh[-2]] and lows[sl[-1]] > lows[sl[-2]]:
            bias = 1
        elif highs[sh[-1]] < highs[sh[-2]] and lows[sl[-1]] < lows[sl[-2]]:
            bias = -1
    # Fresh break of the most recent swing (BOS / CHoCH) overrides on tie.
    if sh and closes[-1] > highs[sh[-1]]:
        bias = 1
    elif sl and closes[-1] < lows[sl[-1]]:
        bias = -1
    return bias


def _sweep_bias(m15: pd.DataFrame, lookback: int = 12) -> int:
    """Most recent liquidity sweep in the lookback window (+1 sell-side
    sweep favouring longs, -1 buy-side sweep favouring shorts)."""
    if m15.empty or len(m15) < 30:
        return 0
    highs = m15["high"].to_numpy(dtype=float)
    lows = m15["low"].to_numpy(dtype=float)
    closes = m15["close"].to_numpy(dtype=float)
    opens = m15["open"].to_numpy(dtype=float)
    n = len(closes)
    for j in range(n - 1, max(n - 1 - lookback, 10), -1):
        prior_high = highs[max(0, j - 15) : j - 2].max() if j > 3 else highs[j]
        prior_low = lows[max(0, j - 15) : j - 2].min() if j > 3 else lows[j]
        # Buy-side raid: wick above prior high, closes back below it, red.
        if highs[j] > prior_high and closes[j] < prior_high and closes[j] < opens[j]:
            return -1
        # Sell-side raid: wick below prior low, closes back above it, green.
        if lows[j] < prior_low and closes[j] > prior_low and closes[j] > opens[j]:
            return 1
    return 0


def _fvg_vote(m15: pd.DataFrame, direction: str, atr: float | None) -> int:
    """+1 when a fresh directional FVG sits within 1xATR of price."""
    if m15.empty or len(m15) < 40 or not atr or atr <= 0:
        return 0
    highs = m15["high"].to_numpy(dtype=float)
    lows = m15["low"].to_numpy(dtype=float)
    closes = m15["close"].to_numpy(dtype=float)
    price = float(closes[-1])
    for k in range(len(closes) - 1, max(len(closes) - 41, 1), -1):
        if direction == "BUY" and lows[k] > highs[k - 2]:
            zone_low, zone_high = float(highs[k - 2]), float(lows[k])
            if zone_low - atr <= price <= zone_high + atr:
                return 1
            return 0
        if direction == "SELL" and highs[k] < lows[k - 2]:
            zone_low, zone_high = float(highs[k]), float(lows[k - 2])
            if zone_low - atr <= price <= zone_high + atr:
                return 1
            return 0
    return 0


def evaluate_confluence(
    direction: str,
    candles_by_tf: dict[str, pd.DataFrame],
    mtf_df: pd.DataFrame,
    news_bias: str | None,
    decision_time: datetime,
) -> ConfluenceResult:
    """Score ``direction`` against the fundamentals/SMC-ICT concept checks.

    ``candles_by_tf`` is the raw OHLCV frame per timeframe (at least M15
    and H1 expected); ``mtf_df`` is the feature frame whose last row is the
    decision candle.
    """
    direction = direction.upper()
    checks: dict[str, int] = {}
    m15 = candles_by_tf.get("M15") if candles_by_tf else None
    row: dict[str, Any] = {}
    atr: float | None = None
    if mtf_df is not None and not mtf_df.empty:
        last = mtf_df.iloc[-1]
        row = {c: last[c] for c in mtf_df.columns}
        try:
            atr = float(row.get("atr_14")) if row.get("atr_14") is not None else None
        except (TypeError, ValueError):
            atr = None

    def _f(key: str) -> float | None:
        try:
            value = row.get(key)
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    # HTF trend (core): H1 EMA21 vs EMA50.
    htf_bias = 0
    h1 = candles_by_tf.get("H1") if candles_by_tf else None
    if h1 is not None and not h1.empty and "close" in h1.columns:
        closes_h1 = h1["close"].to_numpy(dtype=float)
        ema21, ema50 = _ema_last(closes_h1, 21), _ema_last(closes_h1, 50)
        if ema21 is not None and ema50 is not None and ema21 != ema50:
            htf_bias = 1 if ema21 > ema50 else -1
    checks["HTF_TREND"] = _direction_vote(htf_bias, direction)

    # M15 trend: trend_dir feature, else EMA-diff sign.
    m15_bias = 0
    trend_dir = _f("trend_dir")
    ema_diff = _f("ema_21_50_diff_atr")
    if trend_dir:
        m15_bias = 1 if trend_dir > 0 else -1
    elif ema_diff:
        m15_bias = 1 if ema_diff > 0 else -1
    checks["M15_TREND"] = _direction_vote(m15_bias, direction)

    # Structure (core) + liquidity sweep from raw M15 candles.
    if m15 is not None and not m15.empty:
        checks["STRUCTURE"] = _direction_vote(_structure_bias(m15), direction)
        checks["LIQUIDITY_SWEEP"] = _direction_vote(_sweep_bias(m15), direction)
        checks["FVG"] = _fvg_vote(m15, direction, atr)
    else:
        checks["STRUCTURE"] = checks["LIQUIDITY_SWEEP"] = checks["FVG"] = 0

    # Premium/discount (core): position in the recent dealing range.
    pd_vote = 0
    if m15 is not None and not m15.empty and len(m15) >= 50:
        window = m15.tail(240)
        hi, lo = float(window["high"].max()), float(window["low"].min())
        close_now = float(window["close"].iloc[-1])
        if hi > lo:
            pos = (close_now - lo) / (hi - lo)
            if direction == "BUY":
                pd_vote = 1 if pos < 0.5 else (-1 if pos > 0.65 else 0)
            else:
                pd_vote = 1 if pos > 0.5 else (-1 if pos < 0.35 else 0)
    checks["PREMIUM_DISCOUNT"] = pd_vote

    # RSI momentum zone.
    rsi_vote = 0
    rsi = _f("rsi_14")
    if rsi is not None:
        if direction == "BUY":
            if 50 <= rsi <= 70:
                rsi_vote = 1
            elif rsi < 40 or rsi > 78:
                rsi_vote = -1
        else:
            if 30 <= rsi <= 50:
                rsi_vote = 1
            elif rsi > 60 or rsi < 22:
                rsi_vote = -1
    checks["RSI_MOMENTUM"] = rsi_vote

    # Volatility regime vs recent ATR mean.
    vol_vote = 0
    if atr and mtf_df is not None and "atr_14" in mtf_df.columns and len(mtf_df) >= 20:
        mean_atr = float(mtf_df["atr_14"].astype(float).iloc[-100:].mean())
        if mean_atr > 0:
            ratio = atr / mean_atr
            if ratio > 2.0:
                vol_vote = -1
            elif 0.7 <= ratio <= 1.5:
                vol_vote = 1
    checks["VOLATILITY"] = vol_vote

    # Session environment (never fights, only aligns or neutral).
    hour = decision_time.hour
    checks["SESSION"] = 1 if 7 <= hour < 17 else 0

    # News bias alignment.
    bias = str(news_bias or "").upper()
    checks["NEWS"] = (
        1 if bias == direction else (-1 if bias in ("BUY", "SELL") else 0)
    )

    aligned = sum(1 for v in checks.values() if v > 0)
    fights = [name for name in CORE_CHECKS if checks.get(name) == -1]
    if fights:
        verdict = "FIGHT"
    elif aligned >= MIN_ALIGNED_CHECKS:
        verdict = "OK"
    else:
        verdict = "WEAK"

    detail = ", ".join(f"{k}{v:+d}" for k, v in checks.items() if v != 0) or "none"
    note = f"CONFLUENCE_{verdict} align={aligned} ({detail})"
    return ConfluenceResult(verdict=verdict, aligned=aligned, checks=checks, note=note)
