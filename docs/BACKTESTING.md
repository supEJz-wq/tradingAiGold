# Backtesting Engine (Phase 5)

Implemented under `trading/strategies/` and `trading/backtesting/`, strictly isolated from `backend/app/services/mt5/` and live/demo order execution.

## Simulation Mechanics
1. **Signal-to-Fill Timing:** Signals generated at bar `t` close queue a pending market order filled at bar `t + 1` **open** (never assuming bar `t` close is an executable fill price).
2. **Spread, Slippage & Commission:**
   - `BUY` enters at `bar_open + spread + slippage`, exits SL at `sl - slippage`, TP at `tp`, or time/EOD exit at `bar_close - slippage`.
   - `SELL` enters at `bar_open - slippage` and exits at Ask (`bid + spread`) with adverse slippage on SL/time/EOD exits.
   - Round-trip commission (`commission_per_lot * lot_size`) is deducted from `NetPnL` on every trade (`NetPnL = GrossPnL - SpreadCost - SlippageCost - CommissionCost`).
3. **Conservative Intrabar & Gap Rules:**
   - If both SL and TP are breached within the same `M15` bar, the engine resolves conservatively to `STOP_LOSS`.
   - If a subsequent bar opens beyond SL (`gap past SL`), the exit fills at the worse bar open price plus adverse slippage.
4. **Risk-Based Lot Sizing:**
   - `risk_budget = equity * risk_per_trade_pct` (default `0.25%`), floored to `LotStep` and clamped to `MaxLot`. If the minimum lot (`MinLot`) exceeds the risk budget, the trade is skipped and counted in `skipped_risk_cap_trades`.
   - Maximum 1 concurrent position; no martingale or grid averaging.
5. **Sensitivity & Comparison:**
   - `run_cost_sensitivity` sweeps spread & slippage multipliers (default `1.0x`, `1.5x`, `2.0x`).
   - `compare_backtest_runs` produces normalized side-by-side comparisons across `BacktestRuns`.

## Candle-Based Backtesting Limitations
- Execution granularity is `M15_CANDLE_OHLC` (`tick_data_used: false`).
- Without historical bid/ask tick data, intrabar path ordering and sub-bar spread spikes cannot be observed directly. Every report payload records these limitations explicitly.

