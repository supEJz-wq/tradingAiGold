"""Chart-pattern detectors: order blocks, breakers, FVGs, sweeps, structure."""

from datetime import datetime, timedelta

import pandas as pd

from app.services.signals.confluence import evaluate_knowledge_checks
from app.services.signals.patterns import detect_patterns

START = datetime(2026, 12, 14, 0, 0)


def _frame(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open_time_utc": [START + timedelta(minutes=15 * i) for i in range(len(rows))],
            "open": [r[0] for r in rows],
            "high": [r[1] for r in rows],
            "low": [r[2] for r in rows],
            "close": [r[3] for r in rows],
        }
    )


def _flat(n: int) -> list[tuple[float, float, float, float]]:
    return [(100.0, 101.0, 99.0, 100.0)] * n


def _bullish_displacement() -> list[tuple[float, float, float, float]]:
    rows = _flat(101)
    rows[100] = (102.0, 103.0, 101.8, 102.8)  # swing high spike
    rows += _flat(9)  # 101..109 flat
    rows.append((102.0, 102.0, 99.0, 100.0))  # 110: order-block red candle (zone 99-102)
    rows.append((100.5, 105.0, 104.0, 104.5))  # 111: displacement breaks swing high + FVG
    rows.append((104.5, 107.0, 104.0, 106.5))  # 112
    rows.append((106.5, 108.0, 106.0, 107.5))  # 113
    return rows


def test_detects_bullish_order_block_with_mitigation():
    rows = _bullish_displacement()
    # Retrace into the zone (mitigation) then bounce away.
    rows.append((107.5, 108.0, 105.0, 106.0))
    rows.append((106.0, 103.0, 100.5, 101.5))  # wick into zone 99-102
    rows.append((101.5, 104.0, 101.0, 103.5))
    detected = detect_patterns(_frame(rows))
    buys = [b for b in detected["order_blocks"] if b["direction"] == "BUY"]
    assert buys, detected
    assert buys[-1]["zone_low"] == 99.0
    assert buys[-1]["zone_high"] == 102.0
    assert buys[-1]["mitigated"] is True
    # The displacement left a bullish FVG behind.
    assert any(f["direction"] == "BUY" for f in detected["fair_value_gaps"])
    assert any(
        e["type"] == "BOS" and e["direction"] == "BUY"
        for e in detected["structure_events"]
    )


def test_detects_bearish_order_block_mirror():
    rows = _flat(101)
    rows[100] = (98.0, 98.2, 97.0, 97.2)  # swing low spike
    rows += _flat(9)
    rows.append((99.0, 102.0, 98.5, 101.0))  # 110: order-block green candle (zone 98.5-102)
    rows.append((100.5, 101.0, 96.0, 96.5))  # 111: bearish displacement breaks swing low
    rows.append((96.5, 97.0, 94.0, 94.5))  # 112
    rows.append((94.5, 95.0, 93.0, 93.5))  # 113
    detected = detect_patterns(_frame(rows))
    sells = [b for b in detected["order_blocks"] if b["direction"] == "SELL"]
    assert sells, detected
    assert sells[-1]["zone_low"] == 98.5
    assert sells[-1]["zone_high"] == 102.0


def test_breaker_forms_after_invalidation_and_reclaim():
    rows = _bullish_displacement()
    rows.append((107.5, 108.0, 105.0, 106.0))
    rows.append((106.0, 100.0, 98.0, 98.5))  # close BELOW zone low 99 -> invalidated
    rows.append((98.5, 101.5, 98.2, 100.5))  # close back ABOVE zone low -> breaker
    rows.append((100.5, 103.0, 100.0, 102.0))
    detected = detect_patterns(_frame(rows))
    assert any(b["direction"] == "BUY" for b in detected["breakers"]), detected


def test_detects_supply_demand_zone():
    rows = _flat(100)
    # Tight 4-bar base (range 100.8-99.3) then displacement breaks above it.
    rows += [(100.0, 100.8, 99.3, 100.2)] * 4
    rows.append((100.2, 104.5, 100.0, 104.0))
    rows.append((104.0, 105.0, 103.5, 104.8))
    detected = detect_patterns(_frame(rows))
    buys = [z for z in detected["supply_demand"] if z["direction"] == "BUY"]
    assert buys, detected
    assert buys[-1]["zone_low"] == 99.3
    assert buys[-1]["zone_high"] == 100.8


def test_detects_rejection_block_at_swing_high():
    rows = _flat(100)
    # Long upper wick at a swing high, close near the body low -> bearish rejection.
    rows.append((100.0, 106.0, 99.5, 100.2))
    rows += _flat(5)
    detected = detect_patterns(_frame(rows))
    sells = [z for z in detected["rejection_blocks"] if z["direction"] == "SELL"]
    assert sells, detected
    assert sells[-1]["zone_high"] == 100.2  # body top, not the wick


def test_turtle_soup_and_2022_sequence_votes():
    rows = _flat(101)
    rows[100] = (102.0, 103.0, 101.8, 102.8)  # swing high
    rows += _flat(9)
    # Sell-side raid + close back above prior low = bullish turtle soup.
    rows.append((100.0, 101.0, 97.5, 100.5))
    # Displacement up breaking the swing high, leaving a bullish FVG.
    rows.append((100.5, 105.0, 104.0, 104.5))
    rows.append((104.5, 106.0, 104.2, 105.5))
    candles = {"M15": _frame(rows)}
    decision = START + timedelta(days=1)
    buy = evaluate_knowledge_checks("BUY", candles, None, 1, decision)
    sell = evaluate_knowledge_checks("SELL", candles, None, 1, decision)
    assert buy["TURTLE_SOUP"] == 1
    assert sell["TURTLE_SOUP"] == -1
    # 2022 sequence (sweep -> shift -> FVG) completed after the raid bar;
    # price is still within 1 median-range of the FVG zone at the end.
    assert buy["MODEL_2022"] == 1
    assert sell["MODEL_2022"] == -1


def _bearish_displacement() -> list[tuple[float, float, float, float]]:
    rows = _flat(101)
    rows[100] = (98.0, 98.2, 97.0, 97.2)  # swing low spike
    rows += _flat(9)
    rows.append((99.0, 102.0, 98.5, 101.0))  # green OB candle, zone 98.5-102
    rows.append((100.5, 101.0, 96.0, 96.5))  # bearish displacement + FVG
    rows.append((96.5, 97.0, 94.0, 94.5))
    rows.append((94.5, 95.0, 93.0, 93.5))
    return rows


def test_zone_votes_use_htf_priority_over_m15():
    # M15 ends inside a BUY order-block zone (+1 for BUY)...
    m15_rows = _bullish_displacement()
    m15_rows.append((107.5, 108.0, 104.0, 105.0))
    m15_rows.append((105.0, 106.0, 100.8, 101.2))  # close inside BUY OB zone
    m15 = _frame(m15_rows)
    # ...but H4 ends inside a SELL order-block zone (-1 for BUY), and the
    # higher timeframe wins the combined vote.
    h4_rows = _bearish_displacement()
    h4_rows.append((93.5, 96.0, 93.0, 94.0))
    h4_rows.append((94.0, 101.5, 93.8, 100.8))  # close inside SELL OB zone
    h4 = _frame(h4_rows)

    decision = START + timedelta(days=1)
    both = evaluate_knowledge_checks(
        "BUY", {"M15": m15, "H4": h4}, None, 1, decision
    )
    assert both["ORDER_BLOCK"] == -1  # H4 priority overrides M15
    m15_only = evaluate_knowledge_checks("BUY", {"M15": m15}, None, 1, decision)
    assert m15_only["ORDER_BLOCK"] == 1
    sell_view = evaluate_knowledge_checks(
        "SELL", {"M15": m15, "H4": h4}, None, 1, decision
    )
    assert sell_view["ORDER_BLOCK"] == 1  # symmetric mirror for SELL


def test_knowledge_check_order_block_vote_at_zone():
    rows = _bullish_displacement()
    rows.append((107.5, 108.0, 104.0, 105.0))
    rows.append((105.0, 106.0, 100.8, 101.2))  # final close inside OB zone 99-102
    frame = _frame(rows)
    candles = {"M15": frame}
    buy = evaluate_knowledge_checks("BUY", candles, None, 1, START + timedelta(days=1))
    sell = evaluate_knowledge_checks("SELL", candles, None, 1, START + timedelta(days=1))
    assert buy["ORDER_BLOCK"] == 1
    assert sell["ORDER_BLOCK"] == -1
