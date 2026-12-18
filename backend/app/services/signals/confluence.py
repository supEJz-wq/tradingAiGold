"""Entry confluence: fundamentals/SMC-ICT checks evaluated against live candles.

The brain's fundamentals/SMC-ICT nodes are knowledge; this service is what
makes them operational at entry time. Each concept becomes a deterministic
check against current market data voting +1 (aligns with the candidate
direction), -1 (fights it) or 0 (neutral/absent):

- HTF_TREND (core): majority EMA21/50 slope sign across H1/H4/D1.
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

    # HTF trend (core): majority EMA21-vs-EMA50 sign across H1/H4/D1 —
    # the same higher-timeframe picture every mode checks (AI features
    # already span these timeframes; brain scenario now carries them too).
    htf_votes: list[int] = []
    for tf in ("H1", "H4", "D1"):
        frame = candles_by_tf.get(tf) if candles_by_tf else None
        if frame is None or frame.empty or "close" not in frame.columns:
            continue
        closes_tf = frame["close"].to_numpy(dtype=float)
        ema21, ema50 = _ema_last(closes_tf, 21), _ema_last(closes_tf, 50)
        if ema21 is not None and ema50 is not None and ema21 != ema50:
            htf_votes.append(1 if ema21 > ema50 else -1)
    vote_sum = sum(htf_votes)
    htf_bias = 1 if vote_sum > 0 else (-1 if vote_sum < 0 else 0)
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


def evaluate_knowledge_checks(
    direction: str,
    candles_by_tf: dict[str, pd.DataFrame] | None,
    mtf_df: pd.DataFrame | None,
    htf_majority: int,
    decision_time: datetime,
) -> dict[str, int]:
    """Extended Second-Brain knowledge checks for the BRAIN_ONLY plan.

    Each knowledge group contributes only when the current market situation
    actually presents it (neutral otherwise — never force-fit):

    - OTE_ZONE: price sitting in the 62-79% retracement (OTE) zone of the
      recent impulse leg for this direction.
    - RSI_DIVERGENCE: regular bullish/bearish RSI divergence over the last
      two M15 swing extremes.
    - ADX_STRENGTH: strong trend (ADX>=25) aligned with the HTF majority.
    - IPDA_RANGE: position inside the 40-day D1 range (discount/premium).
    - PO3_PHASE: distribution hours (13-21 UTC) following the HTF majority.
    - ORDER_BLOCK / BREAKER / SUPPLY_DEMAND / REJECTION / UNICORN: zone
      detectors run on M15, H1 and H4 candles, combined by timeframe
      priority (H4 > H1 > M15, first non-neutral vote wins) — symmetric
      for BUY and SELL candidate directions.
    - TURTLE_SOUP / DISPLACEMENT / INDUCEMENT / MODEL_2022: execution-
      timeframe (M15) timing patterns.
    """
    direction = direction.upper()
    checks: dict[str, int] = {
        "OTE_ZONE": 0,
        "RSI_DIVERGENCE": 0,
        "ADX_STRENGTH": 0,
        "IPDA_RANGE": 0,
        "PO3_PHASE": 0,
        "ORDER_BLOCK": 0,
        "BREAKER": 0,
        "SUPPLY_DEMAND": 0,
        "REJECTION": 0,
        "UNICORN": 0,
        "TURTLE_SOUP": 0,
        "DISPLACEMENT": 0,
        "INDUCEMENT": 0,
        "MODEL_2022": 0,
    }
    if not candles_by_tf:
        return checks
    m15 = candles_by_tf.get("M15")
    want = 1 if direction == "BUY" else -1

    # OTE zone: position within the last-120-bar dealing range.
    if m15 is not None and not m15.empty and len(m15) >= 60:
        window = m15.tail(120)
        hi = float(window["high"].max())
        lo = float(window["low"].min())
        close_now = float(window["close"].iloc[-1])
        if hi > lo:
            pos = (close_now - lo) / (hi - lo)
            ote_lo, ote_hi = (0.21, 0.38) if direction == "BUY" else (0.62, 0.79)
            if ote_lo <= pos <= ote_hi:
                checks["OTE_ZONE"] = 1

    # RSI divergence over last two M15 swing extremes.
    if (
        m15 is not None
        and not m15.empty
        and mtf_df is not None
        and "rsi_14" in mtf_df.columns
        and len(mtf_df) == len(m15)
        and len(m15) >= 30
    ):
        highs = m15["high"].to_numpy(dtype=float)
        lows = m15["low"].to_numpy(dtype=float)
        rsi_series = mtf_df["rsi_14"].to_numpy(dtype=float)
        sh = _swing_indices(highs)
        sl = _swing_lows(lows)
        bearish_div = (
            len(sh) >= 2
            and highs[sh[-1]] > highs[sh[-2]]
            and rsi_series[sh[-1]] < rsi_series[sh[-2]]
        )
        bullish_div = (
            len(sl) >= 2
            and lows[sl[-1]] < lows[sl[-2]]
            and rsi_series[sl[-1]] > rsi_series[sl[-2]]
        )
        if bearish_div:
            checks["RSI_DIVERGENCE"] = _direction_vote(-1, direction)  # bearish div
        elif bullish_div:
            checks["RSI_DIVERGENCE"] = _direction_vote(1, direction)  # bullish div

    # ADX trend strength aligned with HTF majority.
    if mtf_df is not None and not mtf_df.empty and "adx_14" in mtf_df.columns:
        try:
            adx = float(mtf_df["adx_14"].iloc[-1])
        except (TypeError, ValueError):
            adx = None
        if adx is not None and adx >= 25 and htf_majority != 0:
            checks["ADX_STRENGTH"] = 1 if htf_majority == want else -1

    # IPDA: position in the 40-day D1 range.
    d1 = candles_by_tf.get("D1")
    if d1 is not None and not d1.empty and len(d1) >= 40:
        window40 = d1.tail(40)
        hi40 = float(window40["high"].max())
        lo40 = float(window40["low"].min())
        close_d1 = float(window40["close"].iloc[-1])
        if hi40 > lo40:
            pos40 = (close_d1 - lo40) / (hi40 - lo40)
            if direction == "BUY":
                if pos40 < 0.35:
                    checks["IPDA_RANGE"] = 1
                elif pos40 > 0.75:
                    checks["IPDA_RANGE"] = -1
            else:
                if pos40 > 0.65:
                    checks["IPDA_RANGE"] = 1
                elif pos40 < 0.25:
                    checks["IPDA_RANGE"] = -1

    # PO3 distribution phase: NY afternoon delivery along HTF majority.
    if 13 <= decision_time.hour < 21 and htf_majority == want:
        checks["PO3_PHASE"] = 1

    # Order blocks, breakers, supply/demand, rejection zones and unicorn
    # overlap — detected on M15 (execution), H1 and H4 (bias) candles and
    # combined by timeframe priority H4 > H1 > M15: the first non-neutral
    # vote in that order wins, so a higher-timeframe zone agreement (or
    # fight) overrides execution-timeframe noise. Symmetric for BUY/SELL.
    if candles_by_tf:
        from app.services.signals.patterns import detect_patterns

        def _zone_vote(zones: list[dict[str, Any]], close_now: float) -> int:
            vote = 0
            for zone in zones:
                height = float(zone["zone_high"]) - float(zone["zone_low"])
                pad = 0.25 * height
                inside = (
                    float(zone["zone_low"]) - pad
                    <= close_now
                    <= float(zone["zone_high"]) + pad
                )
                if not inside:
                    continue
                if zone["direction"] == direction:
                    return 1
                vote = -1
            return vote

        def _unicorn_vote(detected: dict[str, Any]) -> int:
            fvgs = detected.get("fair_value_gaps") or []
            for breaker in detected.get("breakers") or []:
                for fvg in fvgs:
                    if fvg["direction"] != breaker["direction"]:
                        continue
                    overlap = min(
                        float(breaker["zone_high"]), float(fvg["zone_high"])
                    ) - max(float(breaker["zone_low"]), float(fvg["zone_low"]))
                    if overlap > 0:
                        return 1 if breaker["direction"] == direction else -1
            return 0

        zone_keys = (
            ("ORDER_BLOCK", "order_blocks"),
            ("BREAKER", "breakers"),
            ("SUPPLY_DEMAND", "supply_demand"),
            ("REJECTION", "rejection_blocks"),
        )
        per_tf_votes: dict[str, dict[str, int]] = {}
        for tf in ("M15", "H1", "H4"):
            frame_tf = candles_by_tf.get(tf)
            if frame_tf is None or frame_tf.empty or len(frame_tf) < 60:
                continue
            detected_tf = detect_patterns(frame_tf)
            close_tf = float(frame_tf["close"].iloc[-1])
            votes_tf = {
                check: _zone_vote(detected_tf.get(src) or [], close_tf)
                for check, src in zone_keys
            }
            votes_tf["UNICORN"] = _unicorn_vote(detected_tf)
            per_tf_votes[tf] = votes_tf
        for check_key in ("ORDER_BLOCK", "BREAKER", "SUPPLY_DEMAND", "REJECTION", "UNICORN"):
            for tf in ("H4", "H1", "M15"):  # HTF priority, first non-neutral wins
                vote_tf = per_tf_votes.get(tf, {}).get(check_key, 0)
                if vote_tf != 0:
                    checks[check_key] = vote_tf
                    break

    # Turtle soup: sweep of a prior extreme in the last 3 bars, closing
    # back inside (the ICT fade of the raid).
    if m15 is not None and not m15.empty and len(m15) >= 20:
        highs_a = m15["high"].to_numpy(dtype=float)
        lows_a = m15["low"].to_numpy(dtype=float)
        closes_a = m15["close"].to_numpy(dtype=float)
        opens_a = m15["open"].to_numpy(dtype=float)
        n_a = len(closes_a)
        turtle_bias = 0
        for j in range(n_a - 1, max(n_a - 4, 15), -1):
            prior_high = highs_a[max(0, j - 15) : j - 2].max()
            prior_low = lows_a[max(0, j - 15) : j - 2].min()
            if highs_a[j] > prior_high and closes_a[j] < prior_high and closes_a[j] < opens_a[j]:
                turtle_bias = -1
                break
            if lows_a[j] < prior_low and closes_a[j] > prior_low and closes_a[j] > opens_a[j]:
                turtle_bias = 1
                break
        checks["TURTLE_SOUP"] = _direction_vote(turtle_bias, direction)

        # Displacement: net move over the last 4 bars vs median range.
        med_range = float(np.median((highs_a - lows_a)[-50:])) if n_a >= 10 else 0.0
        if med_range > 0 and n_a >= 5:
            move = float(closes_a[-1] - closes_a[-4])
            if move >= 1.5 * med_range:
                checks["DISPLACEMENT"] = _direction_vote(1, direction)
            elif move <= -1.5 * med_range:
                checks["DISPLACEMENT"] = _direction_vote(-1, direction)

        # Inducement: near-equal swing highs/lows raided and rejected.
        sh_all = _swing_indices(highs_a)
        sl_all = _swing_lows(lows_a)
        inducement_bias = 0
        if len(sh_all) >= 2 and med_range > 0:
            h1, h2 = highs_a[sh_all[-2]], highs_a[sh_all[-1]]
            if abs(h1 - h2) <= 0.15 * med_range:
                level = max(h1, h2)
                for j in range(sh_all[-1] + 1, n_a):
                    if highs_a[j] > level and closes_a[j] < min(h1, h2):
                        inducement_bias = -1
        if len(sl_all) >= 2 and med_range > 0:
            l1, l2 = lows_a[sl_all[-2]], lows_a[sl_all[-1]]
            if abs(l1 - l2) <= 0.15 * med_range:
                level = min(l1, l2)
                for j in range(sl_all[-1] + 1, n_a):
                    if lows_a[j] < level and closes_a[j] > max(l1, l2):
                        inducement_bias = 1
        checks["INDUCEMENT"] = _direction_vote(inducement_bias, direction)

        # ICT 2022 model sequence: sweep -> structure shift -> FVG entry.
        checks["MODEL_2022"] = _model_2022_vote(
            direction, highs_a, lows_a, opens_a, closes_a, med_range
        )

    return checks


def _model_2022_vote(
    direction: str,
    highs: np.ndarray,
    lows: np.ndarray,
    opens: np.ndarray,
    closes: np.ndarray,
    med_range: float,
) -> int:
    """+1/-1 when the latest completed sweep→shift→FVG sequence favours
    /opposes ``direction``; 0 when no sequence completed recently."""
    n = len(closes)
    if n < 40 or med_range <= 0:
        return 0
    sh = _swing_indices(highs)
    sl = _swing_lows(lows)

    def last_swing(idxs: list[int], before: int) -> int | None:
        prev = [j for j in idxs if j < before]
        return prev[-1] if prev else None

    for sweep in range(n - 1, max(n - 80, 15), -1):
        prior_high = highs[max(0, sweep - 15) : sweep - 2].max()
        prior_low = lows[max(0, sweep - 15) : sweep - 2].min()
        seq_dir: str | None = None
        raid_up = (
            highs[sweep] > prior_high
            and closes[sweep] < prior_high
            and closes[sweep] < opens[sweep]
        )
        raid_down = (
            lows[sweep] < prior_low
            and closes[sweep] > prior_low
            and closes[sweep] > opens[sweep]
        )
        if raid_up:
            seq_dir = "SELL"  # buy-side raid first
        elif raid_down:
            seq_dir = "BUY"  # sell-side raid first
        if seq_dir is None:
            continue
        # Structure shift in the sequence direction within 20 bars.
        shift_idx: int | None = None
        for j in range(sweep + 1, min(sweep + 21, n)):
            swing_extreme = last_swing(sl if seq_dir == "BUY" else sh, j)
            if swing_extreme is None:
                continue
            if seq_dir == "BUY" and closes[j] > highs[swing_extreme]:
                shift_idx = j
                break
            if seq_dir == "SELL" and closes[j] < lows[swing_extreme]:
                shift_idx = j
                break
        if shift_idx is None:
            continue
        # FVG in the sequence direction within 10 bars after the shift,
        # with price still near that gap.
        for j in range(shift_idx + 1, min(shift_idx + 11, n)):
            if seq_dir == "BUY" and lows[j] > highs[j - 2]:
                zone_low, zone_high = float(highs[j - 2]), float(lows[j])
            elif seq_dir == "SELL" and highs[j] < lows[j - 2]:
                zone_low, zone_high = float(highs[j]), float(lows[j - 2])
            else:
                continue
            if zone_low - med_range <= float(closes[-1]) <= zone_high + med_range:
                return 1 if seq_dir == direction else -1
            return 0
        return 0
    return 0
