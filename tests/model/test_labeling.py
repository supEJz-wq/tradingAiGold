from datetime import datetime, timedelta

import pandas as pd

from ai.labeling.triple_barrier import LABEL_BUY, LABEL_HOLD, label_triple_barrier


def test_ambiguous_intrabar_sl_and_tp_resolves_conservatively():
    base = datetime(2026, 1, 1, 0, 0)
    # Bar 0: entry at close=2600, atr=10. Long TP = 2615+cost, Long SL = 2590+cost
    # Bar 1: wide bar hitting BOTH 2620 (TP) and 2580 (SL) in the same candle.
    # Conservative rule must NOT award BUY or SELL win -> must resolve to HOLD.
    rows = [
        {
            "open_time_utc": base,
            "open": 2598.0,
            "high": 2602.0,
            "low": 2597.0,
            "close": 2600.0,
            "atr_14": 10.0,
            "spread_points": 20,
        },
        {
            "open_time_utc": base + timedelta(minutes=15),
            "open": 2600.0,
            "high": 2630.0,
            "low": 2570.0,
            "close": 2600.0,
            "atr_14": 10.0,
            "spread_points": 20,
        },
        {
            "open_time_utc": base + timedelta(minutes=30),
            "open": 2600.0,
            "high": 2601.0,
            "low": 2599.0,
            "close": 2600.0,
            "atr_14": 10.0,
            "spread_points": 20,
        },
    ]
    df = pd.DataFrame(rows)
    labeled = label_triple_barrier(df, horizon_bars=2, tp_atr_mult=1.5, sl_atr_mult=1.0)
    assert len(labeled) == 1
    assert labeled.iloc[0]["label"] == LABEL_HOLD


def test_clean_long_tp_hit_labels_buy():
    base = datetime(2026, 1, 1, 0, 0)
    rows = [
        {
            "open_time_utc": base,
            "open": 2599.0,
            "high": 2601.0,
            "low": 2598.0,
            "close": 2600.0,
            "atr_14": 5.0,
            "spread_points": 10,
        },
        {
            "open_time_utc": base + timedelta(minutes=15),
            "open": 2600.0,
            "high": 2610.0,  # >= 2600 + 7.5 + 0.10 = 2607.60
            "low": 2599.5,  # > 2595.10 SL
            "close": 2609.0,
            "atr_14": 5.0,
            "spread_points": 10,
        },
        {
            "open_time_utc": base + timedelta(minutes=30),
            "open": 2609.0,
            "high": 2610.0,
            "low": 2608.0,
            "close": 2609.0,
            "atr_14": 5.0,
            "spread_points": 10,
        },
    ]
    labeled = label_triple_barrier(
        pd.DataFrame(rows), horizon_bars=2, tp_atr_mult=1.5, sl_atr_mult=1.0
    )
    assert len(labeled) == 1
    assert labeled.iloc[0]["label"] == LABEL_BUY

