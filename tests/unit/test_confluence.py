"""Entry confluence: exact-fit only — aligned concepts trade, fighting blocks."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from app.services.signals.confluence import evaluate_confluence

DECISION = datetime(2026, 12, 14, 10, 0)  # London session


def _candles(closes: np.ndarray, start: datetime) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    opens = np.roll(closes, 1)
    opens[0] = closes[0]
    times = [start + timedelta(minutes=15 * i) for i in range(len(closes))]
    return pd.DataFrame(
        {
            "open_time_utc": times,
            "open": opens,
            "high": closes + 1.0,
            "low": closes - 1.0,
            "close": closes,
            "spread_points": 20,
        }
    )


def _mtf(trend_dir: float, rsi: float, atr: float = 2.0, n: int = 120) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trend_dir": [trend_dir] * n,
            "rsi_14": [rsi] * n,
            "atr_14": [atr] * n,
            "ema_21_50_diff_atr": [trend_dir * 0.5] * n,
        }
    )


def _aligned_buy_market():
    # 240-bar range 159..241, then a rising HH/HL leg (pullback pattern
    # +4/-2) ending at 190 in discount with a fresh break of the last
    # swing high on the final bars.
    base = 200 + 40 * np.sin(np.linspace(0, 24 * np.pi, 240))
    # Peaks followed by >=2 lower bars so window-2 swings register;
    # final bars break above the last swing high (fresh BOS).
    pattern = np.array(
        [0, 2, 6, 3, 1, 6, 10, 7, 5, 10, 14, 11, 9, 14, 18, 21, 22],
        dtype=float,
    )
    tail = 166 + pattern  # ends at 188, fresh swing break at the end
    closes = np.concatenate([base, tail])
    m15 = _candles(closes, DECISION - timedelta(minutes=15 * len(closes)))
    h1 = _candles(np.linspace(150, 190, 200), DECISION - timedelta(hours=200))
    return {"M15": m15, "H1": h1}, _mtf(1.0, 60.0)


def test_aligned_buy_passes_exact_fit():
    candles, mtf = _aligned_buy_market()
    result = evaluate_confluence("BUY", candles, mtf, "BUY", DECISION)
    assert result.checks["HTF_TREND"] == 1
    assert result.checks["M15_TREND"] == 1
    assert result.checks["STRUCTURE"] == 1
    assert result.checks["PREMIUM_DISCOUNT"] == 1
    assert result.checks["NEWS"] == 1
    assert result.checks["SESSION"] == 1
    assert result.verdict == "OK"
    assert result.aligned >= 4
    assert result.note.startswith("CONFLUENCE_OK")


def test_core_fight_blocks_even_if_others_align():
    candles, mtf = _aligned_buy_market()
    # Flip the higher timeframe down: HTF trend now fights the BUY.
    candles["H1"] = _candles(np.linspace(190, 150, 200), DECISION - timedelta(hours=200))
    result = evaluate_confluence("BUY", candles, mtf, "BUY", DECISION)
    assert result.checks["HTF_TREND"] == -1
    assert result.verdict == "FIGHT"
    assert "HTF_TREND-1" in result.note


def test_premium_location_fights_buy():
    # Same uptrend tail but price ends in deep premium of the range.
    base = 200 + 20 * np.sin(np.linspace(0, 24 * np.pi, 240))
    tail = np.linspace(214, 219, 20)
    closes = np.concatenate([base, tail])
    m15 = _candles(closes, DECISION - timedelta(minutes=15 * len(closes)))
    h1 = _candles(np.linspace(150, 190, 200), DECISION - timedelta(hours=200))
    candles = {"M15": m15, "H1": h1}
    result = evaluate_confluence("BUY", candles, _mtf(1.0, 60.0), "BUY", DECISION)
    # Range high ~221, price ~219 -> pos > 0.65 premium: core fight for BUY.
    assert result.checks["PREMIUM_DISCOUNT"] == -1
    assert result.verdict == "FIGHT"


def test_flat_market_is_weak_not_forced():
    closes = 100 + np.sin(np.linspace(0, 40 * np.pi, 260))
    m15 = _candles(closes, DECISION - timedelta(minutes=15 * len(closes)))
    h1 = _candles(np.full(200, 100.0), DECISION - timedelta(hours=200))
    candles = {"M15": m15, "H1": h1}
    tokyo = datetime(2026, 12, 14, 3, 0)
    result = evaluate_confluence("BUY", candles, _mtf(0.0, 50.0), "NEUTRAL", tokyo)
    assert result.verdict == "WEAK"
    assert result.aligned < 4


def test_htf_majority_across_h1_h4_d1():
    candles, mtf = _aligned_buy_market()
    # H1 up but H4 and D1 down: majority (2 of 3) fights the BUY.
    candles["H4"] = _candles(np.linspace(240, 200, 200), DECISION - timedelta(hours=800))
    candles["D1"] = _candles(np.linspace(300, 250, 200), DECISION - timedelta(days=200))
    result = evaluate_confluence("BUY", candles, mtf, "BUY", DECISION)
    assert result.checks["HTF_TREND"] == -1
    assert result.verdict == "FIGHT"
    # Flip H4 up: majority becomes 2 up vs 1 down -> aligns again.
    candles["H4"] = _candles(np.linspace(200, 240, 200), DECISION - timedelta(hours=800))
    result_up = evaluate_confluence("BUY", candles, mtf, "BUY", DECISION)
    assert result_up.checks["HTF_TREND"] == 1


def test_sell_mirror_of_aligned_buy():
    candles, mtf = _aligned_buy_market()
    # Mirror image: downtrend everywhere, price in premium -> SELL fits.
    candles["M15"] = _candles(
        400 - candles["M15"]["close"].to_numpy(dtype=float),
        DECISION - timedelta(minutes=15 * len(candles["M15"])),
    )
    candles["H1"] = _candles(np.linspace(250, 210, 200), DECISION - timedelta(hours=200))
    result = evaluate_confluence("SELL", candles, _mtf(-1.0, 40.0), "SELL", DECISION)
    assert result.checks["HTF_TREND"] == 1
    assert result.checks["PREMIUM_DISCOUNT"] == 1
    assert result.verdict == "OK"
