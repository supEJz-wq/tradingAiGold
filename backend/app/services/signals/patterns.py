"""Chart-pattern detectors over stored OHLC candles.

Pure functions over a candles DataFrame (columns: open_time_utc/open/high/
low/close), shared by the BRAIN_ONLY knowledge checks and the
``GET /market-data/patterns`` endpoint that feeds the chart overlays.

Detectors (all direction-symmetric, BUY/SELL mirrors):

- Order blocks: the last opposite-direction candle before a displacement
  leg (strong body move breaking the last swing + a fair value gap left
  behind). A zone stays valid until a candle *closes* through it;
  mitigation = price traded back into the zone.
- Breaker blocks: an invalidated order block that price later reclaims
  (closes back inside the zone) — the zone flips role.
- Fair value gaps: 3-candle wick-to-wick imbalances (recent ones kept).
- Liquidity sweeps: wick raid beyond a recent swing extreme that closes
  back inside (buy-side sweep -> bearish bias and vice versa).
- Structure events: swing-sequence breaks classified BOS (continuation)
  vs CHoCH (first break against the prior trend).
- OTE zone: 62-79% retracement band of the last impulse leg.
"""

from typing import Any

import numpy as np
import pandas as pd


def _swing_highs(highs: np.ndarray, width: int = 2) -> list[int]:
    out: list[int] = []
    for i in range(width, len(highs) - width):
        window = highs[i - width : i + width + 1]
        if highs[i] == window.max() and int((window == highs[i]).sum()) == 1:
            out.append(i)
    return out


def _swing_lows(lows: np.ndarray, width: int = 2) -> list[int]:
    out: list[int] = []
    for i in range(width, len(lows) - width):
        window = lows[i - width : i + width + 1]
        if lows[i] == window.min() and int((window == lows[i]).sum()) == 1:
            out.append(i)
    return out


def _iso(ts: Any) -> str:
    return str(ts)


def detect_patterns(df: pd.DataFrame, max_bars: int = 600) -> dict[str, Any]:
    """Detect order blocks/breakers/FVGs/sweeps/structure/OTE on ``df``."""
    result: dict[str, Any] = {
        "order_blocks": [],
        "breakers": [],
        "supply_demand": [],
        "rejection_blocks": [],
        "fair_value_gaps": [],
        "sweeps": [],
        "structure_events": [],
        "ote_zone": None,
    }
    if df is None or df.empty or len(df) < 60:
        return result
    frame = df.tail(max_bars).reset_index(drop=True)
    highs = frame["high"].to_numpy(dtype=float)
    lows = frame["low"].to_numpy(dtype=float)
    opens = frame["open"].to_numpy(dtype=float)
    closes = frame["close"].to_numpy(dtype=float)
    times = frame["open_time_utc"].tolist()
    ranges = highs - lows
    n = len(frame)

    def med_range(i: int) -> float:
        lo = max(0, i - 50)
        window = ranges[lo:i] if i > lo else ranges[:1]
        med = float(np.median(window)) if len(window) else 0.0
        return med or 1.0

    sh = _swing_highs(highs)
    sl = _swing_lows(lows)

    def last_swing_before(idxs: list[int], i: int) -> int | None:
        prev = [j for j in idxs if j < i]
        return prev[-1] if prev else None

    def has_bullish_fvg(k: int) -> bool:
        # Gap left by the displacement candle itself or the next one.
        for j in (k, k + 1):
            if 2 <= j < n and lows[j] > highs[j - 2]:
                return True
        return False

    def has_bearish_fvg(k: int) -> bool:
        for j in (k, k + 1):
            if 2 <= j < n and highs[j] < lows[j - 2]:
                return True
        return False

    # --- Order blocks + breakers (single forward state scan) ----------
    blocks: list[dict[str, Any]] = []
    for k in range(10, n):
        body = abs(closes[k] - opens[k])
        med = med_range(k)
        bullish_disp = (
            closes[k] > opens[k]
            and body >= 1.2 * med
            and (lambda j: j is not None and closes[k] > highs[j])(last_swing_before(sh, k))
            and has_bullish_fvg(k)
        )
        bearish_disp = (
            closes[k] < opens[k]
            and body >= 1.2 * med
            and (lambda j: j is not None and closes[k] < lows[j])(last_swing_before(sl, k))
            and has_bearish_fvg(k)
        )
        if bullish_disp:
            # Last bearish candle before the up-leg that ends at k.
            j = k - 1
            while j >= 0 and closes[j] >= opens[j]:
                j -= 1
            if j >= 0 and closes[j] < opens[j] and k - j <= 12:
                blocks.append(
                    {
                        "direction": "BUY",
                        "zone_low": float(lows[j]),
                        "zone_high": float(highs[j]),
                        "index": int(j),
                        "time": _iso(times[j]),
                        "state": "valid",
                        "mitigated": False,
                    }
                )
        if bearish_disp:
            j = k - 1
            while j >= 0 and closes[j] <= opens[j]:
                j -= 1
            if j >= 0 and closes[j] > opens[j] and k - j <= 12:
                blocks.append(
                    {
                        "direction": "SELL",
                        "zone_low": float(lows[j]),
                        "zone_high": float(highs[j]),
                        "index": int(j),
                        "time": _iso(times[j]),
                        "state": "valid",
                        "mitigated": False,
                    }
                )

    # Forward state: mitigation (traded into zone) -> invalidation (close
    # through) -> breaker (close back inside after invalidation).
    breakers: list[dict[str, Any]] = []
    for block in blocks:
        start = block["index"] + 1
        for i in range(start, n):
            in_zone = lows[i] <= block["zone_high"] and highs[i] >= block["zone_low"]
            if in_zone and block["state"] == "valid":
                block["mitigated"] = True
            if block["direction"] == "BUY":
                if block["state"] == "valid" and closes[i] < block["zone_low"]:
                    block["state"] = "invalidated"
                elif block["state"] == "invalidated" and closes[i] > block["zone_low"]:
                    block["state"] = "breaker"
                    breakers.append(
                        {**block, "breaker_index": int(i), "breaker_time": _iso(times[i])}
                    )
                    break
            else:
                if block["state"] == "valid" and closes[i] > block["zone_high"]:
                    block["state"] = "invalidated"
                elif block["state"] == "invalidated" and closes[i] < block["zone_high"]:
                    block["state"] = "breaker"
                    breakers.append(
                        {**block, "breaker_index": int(i), "breaker_time": _iso(times[i])}
                    )
                    break

    valid_blocks = [b for b in blocks if b["state"] == "valid"]
    latest_by_dir: dict[str, dict[str, Any]] = {}
    for b in valid_blocks:
        latest_by_dir[b["direction"]] = b  # scan order: last wins (freshest)
    result["order_blocks"] = [
        {k: v for k, v in b.items() if k != "index"} for b in latest_by_dir.values()
    ]

    latest_breaker: dict[str, dict[str, Any]] = {}
    for b in breakers:
        if b["state"] == "breaker":
            latest_breaker[b["direction"]] = b
    result["breakers"] = [
        {k: v for k, v in b.items() if k not in ("index", "breaker_index")}
        for b in latest_breaker.values()
    ]

    # --- Supply/demand zones: tight base, then displacement breaks out --
    sd_zones: list[dict[str, Any]] = []
    i = 20
    while i < n:
        med = med_range(i)
        formed = False
        for length in (3, 4, 5, 6):
            start = i - length
            if start < 0:
                continue
            base_hi = float(highs[start:i].max())
            base_lo = float(lows[start:i].min())
            if base_hi - base_lo > 1.2 * med:
                continue
            body = abs(closes[i] - opens[i])
            if body < 1.2 * med:
                continue
            if closes[i] > opens[i] and closes[i] > base_hi:
                sd_zones.append(
                    {
                        "direction": "BUY",
                        "zone_low": base_lo,
                        "zone_high": base_hi,
                        "index": int(start),
                        "time": _iso(times[start]),
                        "state": "valid",
                    }
                )
                i += length
                formed = True
                break
            if closes[i] < opens[i] and closes[i] < base_lo:
                sd_zones.append(
                    {
                        "direction": "SELL",
                        "zone_low": base_lo,
                        "zone_high": base_hi,
                        "index": int(start),
                        "time": _iso(times[start]),
                        "state": "valid",
                    }
                )
                i += length
                formed = True
                break
        if not formed:
            i += 1
    for zone in sd_zones:
        for j in range(zone["index"] + 1, n):
            if zone["direction"] == "BUY" and closes[j] < zone["zone_low"]:
                zone["state"] = "invalidated"
                break
            if zone["direction"] == "SELL" and closes[j] > zone["zone_high"]:
                zone["state"] = "invalidated"
                break
    latest_sd: dict[str, dict[str, Any]] = {}
    for zone in sd_zones:
        if zone["state"] == "valid":
            latest_sd[zone["direction"]] = zone
    result["supply_demand"] = [
        {k: v for k, v in z.items() if k != "index"} for z in latest_sd.values()
    ]

    # --- Rejection blocks: dominant wick at a swing extreme -------------
    rejections: list[dict[str, Any]] = []
    sh_set, sl_set = set(sh), set(sl)
    for j in range(2, n - 2):
        rng = highs[j] - lows[j]
        if rng <= 0:
            continue
        body_hi = max(opens[j], closes[j])
        body_lo = min(opens[j], closes[j])
        upper_wick = highs[j] - body_hi
        lower_wick = body_lo - lows[j]
        if j in sh_set and upper_wick >= 0.6 * rng and closes[j] <= body_lo + 0.4 * rng:
            rejections.append(
                {
                    "direction": "SELL",
                    "zone_low": float(body_lo),
                    "zone_high": float(body_hi),
                    "extreme": float(highs[j]),
                    "index": int(j),
                    "time": _iso(times[j]),
                    "state": "valid",
                }
            )
        elif j in sl_set and lower_wick >= 0.6 * rng and closes[j] >= body_hi - 0.4 * rng:
            rejections.append(
                {
                    "direction": "BUY",
                    "zone_low": float(body_lo),
                    "zone_high": float(body_hi),
                    "extreme": float(lows[j]),
                    "index": int(j),
                    "time": _iso(times[j]),
                    "state": "valid",
                }
            )
    for zone in rejections:
        for j in range(zone["index"] + 1, n):
            if zone["direction"] == "SELL" and closes[j] > zone["extreme"]:
                zone["state"] = "invalidated"
                break
            if zone["direction"] == "BUY" and closes[j] < zone["extreme"]:
                zone["state"] = "invalidated"
                break
    latest_rej: dict[str, dict[str, Any]] = {}
    for zone in rejections:
        if zone["state"] == "valid":
            latest_rej[zone["direction"]] = zone
    result["rejection_blocks"] = [
        {k: v for k, v in z.items() if k != "index"} for z in latest_rej.values()
    ]

    # --- Fair value gaps (recent, both directions) ----------------------
    fvgs: list[dict[str, Any]] = []
    for k in range(2, n):
        if lows[k] > highs[k - 2]:
            zone_low, zone_high = float(highs[k - 2]), float(lows[k])
            mitigated = bool(((lows[k:] <= zone_high) | (highs[k:] >= zone_low)).any())
            fvgs.append(
                {
                    "direction": "BUY",
                    "zone_low": zone_low,
                    "zone_high": zone_high,
                    "index": int(k),
                    "time": _iso(times[k]),
                    "mitigated": mitigated,
                }
            )
        elif highs[k] < lows[k - 2]:
            zone_low, zone_high = float(highs[k]), float(lows[k - 2])
            mitigated = bool(((lows[k:] <= zone_high) | (highs[k:] >= zone_low)).any())
            fvgs.append(
                {
                    "direction": "SELL",
                    "zone_low": zone_low,
                    "zone_high": zone_high,
                    "index": int(k),
                    "time": _iso(times[k]),
                    "mitigated": mitigated,
                }
            )
    result["fair_value_gaps"] = [{k: v for k, v in f.items() if k != "index"} for f in fvgs[-6:]]

    # --- Liquidity sweeps (recent) --------------------------------------
    sweeps: list[dict[str, Any]] = []
    for j in range(max(15, n - 300), n):
        prior_high = highs[max(0, j - 15) : j - 2].max()
        prior_low = lows[max(0, j - 15) : j - 2].min()
        if highs[j] > prior_high and closes[j] < prior_high and closes[j] < opens[j]:
            sweeps.append(
                {"bias": "SELL", "price": float(highs[j]), "index": int(j), "time": _iso(times[j])}
            )
        elif lows[j] < prior_low and closes[j] > prior_low and closes[j] > opens[j]:
            sweeps.append(
                {"bias": "BUY", "price": float(lows[j]), "index": int(j), "time": _iso(times[j])}
            )
    result["sweeps"] = [{k: v for k, v in s.items() if k != "index"} for s in sweeps[-6:]]

    # --- Structure events (BOS / CHoCH) ---------------------------------
    events: list[dict[str, Any]] = []
    last_type: dict[str, str] = {}
    for i in range(10, n):
        prev_sh = last_swing_before(sh, i)
        prev_sl = last_swing_before(sl, i)
        if (
            prev_sh is not None
            and closes[i] > highs[prev_sh]
            and last_type.get("up") != str(prev_sh)
        ):
            prior_sl = last_swing_before(sl, prev_sh)
            prior_sl2 = None
            sl_before = [j for j in sl if prior_sl is not None and j < prior_sl]
            if sl_before:
                prior_sl2 = sl_before[-1]
            choch = bool(
                prior_sl is not None and prior_sl2 is not None and lows[prior_sl] < lows[prior_sl2]
            )
            events.append(
                {
                    "type": "CHoCH" if choch else "BOS",
                    "direction": "BUY",
                    "price": float(closes[i]),
                    "index": int(i),
                    "time": _iso(times[i]),
                }
            )
            last_type["up"] = str(prev_sh)
        if (
            prev_sl is not None
            and closes[i] < lows[prev_sl]
            and last_type.get("down") != str(prev_sl)
        ):
            prior_sh = last_swing_before(sh, prev_sl)
            sh_before = [j for j in sh if prior_sh is not None and j < prior_sh]
            prior_sh2 = sh_before[-1] if sh_before else None
            choch = bool(
                prior_sh is not None
                and prior_sh2 is not None
                and highs[prior_sh] > highs[prior_sh2]
            )
            events.append(
                {
                    "type": "CHoCH" if choch else "BOS",
                    "direction": "SELL",
                    "price": float(closes[i]),
                    "index": int(i),
                    "time": _iso(times[i]),
                }
            )
            last_type["down"] = str(prev_sl)
    result["structure_events"] = [
        {k: v for k, v in e.items() if k != "index"} for e in events[-10:]
    ]

    # --- OTE zone of the last impulse leg (120-bar range) ---------------
    if n >= 60:
        window = slice(max(0, n - 120), n)
        leg_hi = float(highs[window].max())
        leg_lo = float(lows[window].min())
        if leg_hi > leg_lo:
            span = leg_hi - leg_lo
            last_sh = sh[-1] if sh else None
            last_sl = sl[-1] if sl else None
            if last_sh is not None and (last_sl is None or last_sh > last_sl):
                leg_dir = "BUY"
                ote_low, ote_high = leg_hi - 0.79 * span, leg_hi - 0.62 * span
            elif last_sl is not None:
                leg_dir = "SELL"
                ote_low, ote_high = leg_lo + 0.62 * span, leg_lo + 0.79 * span
            else:
                leg_dir, ote_low, ote_high = "BUY", leg_lo, leg_hi
            result["ote_zone"] = {
                "direction": leg_dir,
                "leg_low": leg_lo,
                "leg_high": leg_hi,
                "zone_low": float(ote_low),
                "zone_high": float(ote_high),
            }
    return result
