from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ai.labeling.triple_barrier import LABEL_BUY, LABEL_HOLD
from trading.backtesting.engine import BacktestEngine
from trading.backtesting.models import BacktestConfig, SymbolContractSpec
from trading.backtesting.sensitivity import run_cost_sensitivity


class _StaticSignalStrategy:
    def __init__(self, signals: list[int], name: str = "static_test") -> None:
        self._signals = np.array(signals, dtype=int)
        self.name = name

    def generate_signals(self, feature_df: pd.DataFrame) -> np.ndarray:
        return self._signals[: len(feature_df)]


def _bars(rows: list[tuple[float, float, float, float]], atr: float = 5.0) -> pd.DataFrame:
    base = datetime(2026, 2, 2, 0, 0)
    data = []
    for idx, (o, h, low_p, c) in enumerate(rows):
        data.append(
            {
                "open_time_utc": base + timedelta(minutes=15 * idx),
                "open": o,
                "high": h,
                "low": low_p,
                "close": c,
                "atr_14": atr,
                "spread_points": 20,
            }
        )
    return pd.DataFrame(data)


def test_p5_tc01_next_bar_open_fill_and_cost_accounting():
    # Bar 0: BUY signal at close (must NOT fill at bar 0 close 2600.0)
    # Bar 1: Opens at 2610.0 -> fills BUY at 2610.0 + 0.20 (spread) + 0.05 (slip) = 2610.25
    # Bar 2: Hits TP (2610.25 + 7.50 = 2617.75) cleanly
    df = _bars(
        [
            (2599.0, 2601.0, 2598.0, 2600.0),
            (2610.0, 2612.0, 2609.0, 2611.0),
            (2611.0, 2620.0, 2610.5, 2619.0),
        ],
        atr=5.0,
    )
    spec = SymbolContractSpec(
        symbol_name="XAUUSD",
        contract_size=100.0,
        point_size=0.01,
        min_lot=0.01,
        max_lot=100.0,
        lot_step=0.01,
    )
    cfg = BacktestConfig(
        initial_balance=10000.0,
        risk_per_trade_pct=0.0025,
        sl_atr_mult=1.0,
        tp_atr_mult=1.5,
        slippage_points=5.0,
        commission_per_lot=7.0,
    )
    strategy = _StaticSignalStrategy([LABEL_BUY, LABEL_HOLD, LABEL_HOLD])
    report = BacktestEngine(spec=spec, config=cfg).run(df, strategy)

    assert len(report.trades) == 1
    trade = report.trades[0]
    assert trade.signal_time_utc == df.iloc[0]["open_time_utc"].to_pydatetime()
    assert trade.entry_time_utc == df.iloc[1]["open_time_utc"].to_pydatetime()
    assert trade.entry_price == 2610.25
    assert trade.exit_reason == "TAKE_PROFIT"
    # Risk = $25, SL = 5.0 * 100 = $500/lot -> 0.05 lots
    assert trade.lot_size == 0.05
    # Accounting identity: net_pnl == gross_pnl - spread - slippage - commission
    expected_net = round(
        trade.gross_pnl - trade.spread_cost - trade.slippage_cost - trade.commission_cost,
        4,
    )
    assert abs(trade.net_pnl - expected_net) <= 1e-3
    assert trade.commission_cost == round(7.0 * 0.05, 4)


def test_p5_tc02_ambiguous_intrabar_resolves_sl_first_and_gap_fills_at_open():
    # Case A: Ambiguous bar hits BOTH SL and TP -> must resolve conservatively to STOP_LOSS
    df_ambig = _bars(
        [
            (2600.0, 2601.0, 2599.0, 2600.0),  # signal
            (2600.0, 2630.0, 2570.0, 2600.0),  # entry bar hits both SL (2595.25) and TP (2607.75)
        ],
        atr=5.0,
    )
    cfg = BacktestConfig(slippage_points=5.0, commission_per_lot=0.0)
    rep_ambig = BacktestEngine(config=cfg).run(
        df_ambig, _StaticSignalStrategy([LABEL_BUY, LABEL_HOLD])
    )
    assert len(rep_ambig.trades) == 1
    assert rep_ambig.trades[0].exit_reason == "STOP_LOSS"
    assert rep_ambig.trades[0].net_pnl < 0.0

    # Case B: Next-bar open gaps below SL -> fills at worse bar open - slippage
    df_gap = _bars(
        [
            (2600.0, 2601.0, 2599.0, 2600.0),  # signal
            (2600.0, 2602.0, 2599.0, 2601.0),  # fill at 2600.25, SL = 2595.25
            (2580.0, 2582.0, 2579.0, 2581.0),  # gaps open at 2580.0 (< 2595.25)
        ],
        atr=5.0,
    )
    rep_gap = BacktestEngine(config=cfg).run(
        df_gap, _StaticSignalStrategy([LABEL_BUY, LABEL_HOLD, LABEL_HOLD])
    )
    assert len(rep_gap.trades) == 1
    assert rep_gap.trades[0].exit_reason == "STOP_LOSS"
    assert rep_gap.trades[0].exit_price == 2579.95  # 2580.0 - 0.05 slip


def test_p5_tc03_lot_sizing_enforces_risk_cap_and_skips_oversized_min_lot():
    df = _bars(
        [
            (2600.0, 2601.0, 2599.0, 2600.0),
            (2600.0, 2602.0, 2599.0, 2601.0),
            (2601.0, 2610.0, 2600.5, 2609.0),
        ],
        atr=5.0,
    )
    # Tiny balance ($1000 * 0.25% = $2.50 budget),
    # min_lot 0.01 * $500/lot = $5.00 risk > $2.50 -> skip!
    tiny_cfg = BacktestConfig(initial_balance=1000.0, risk_per_trade_pct=0.0025)
    rep_tiny = BacktestEngine(config=tiny_cfg).run(
        df, _StaticSignalStrategy([LABEL_BUY, LABEL_HOLD, LABEL_HOLD])
    )
    assert len(rep_tiny.trades) == 0
    assert rep_tiny.metrics["skipped_risk_cap_trades"] == 1


def test_p5_tc04_backtest_is_deterministic_and_reproducible():
    df = _bars(
        [
            (2600.0, 2601.0, 2599.0, 2600.0),
            (2600.0, 2603.0, 2599.5, 2602.0),
            (2602.0, 2612.0, 2601.0, 2610.0),
            (2610.0, 2611.0, 2609.0, 2610.5),
        ],
        atr=4.0,
    )
    engine = BacktestEngine()
    strategy = _StaticSignalStrategy([LABEL_BUY, LABEL_HOLD, LABEL_HOLD, LABEL_HOLD])
    r1 = engine.run(df, strategy)
    r2 = engine.run(df, strategy)
    assert r1.trades == r2.trades
    assert r1.metrics == r2.metrics
    assert r1.equity_curve == r2.equity_curve


def test_p5_tc05_cost_sensitivity_reduces_net_pnl_with_higher_multipliers():
    # Exit via TIME_EXIT so entry spread/slippage and exit slippage directly reduce NetPnL.
    df = _bars(
        [
            (2600.0, 2601.0, 2599.0, 2600.0),
            (2600.0, 2602.0, 2599.0, 2601.0),
            (2601.0, 2605.0, 2600.5, 2604.0),
            (2604.0, 2606.0, 2603.0, 2605.0),
        ],
        atr=5.0,
    )
    spec = SymbolContractSpec()
    cfg = BacktestConfig(
        initial_balance=10000.0,
        max_holding_bars=2,
        slippage_points=10.0,
        commission_per_lot=7.0,
    )
    strategy = _StaticSignalStrategy([LABEL_BUY, LABEL_HOLD, LABEL_HOLD, LABEL_HOLD])

    scenarios = run_cost_sensitivity(df, strategy, spec, cfg, multipliers=(1.0, 1.5, 2.0))
    assert len(scenarios) == 3
    assert scenarios[0]["total_costs"] < scenarios[1]["total_costs"] < scenarios[2]["total_costs"]
    assert scenarios[0]["net_pnl"] > scenarios[1]["net_pnl"] > scenarios[2]["net_pnl"]
