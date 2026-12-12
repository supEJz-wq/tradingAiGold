import math
from dataclasses import asdict
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from ai.labeling.triple_barrier import LABEL_BUY, LABEL_SELL
from trading.backtesting.models import (
    BacktestConfig,
    BacktestReport,
    EquityPoint,
    SimulatedTrade,
    SymbolContractSpec,
)
from trading.strategies.base import Strategy


class BacktestEngine:
    """Deterministic event-driven M15 candle backtesting simulator."""

    def __init__(
        self,
        spec: SymbolContractSpec | None = None,
        config: BacktestConfig | None = None,
    ) -> None:
        self.spec = spec or SymbolContractSpec()
        self.config = config or BacktestConfig()

    def _compute_lot_size(self, equity: float, sl_dist: float) -> float | None:
        if equity <= 0.0 or sl_dist <= 0.0:
            return None
        risk_budget = equity * self.config.risk_per_trade_pct
        risk_per_lot = sl_dist * self.spec.contract_size
        if risk_per_lot <= 0.0:
            return None
        raw_lots = risk_budget / risk_per_lot
        steps = math.floor((raw_lots + 1e-12) / self.spec.lot_step)
        lots = round(steps * self.spec.lot_step, 4)
        if lots < self.spec.min_lot:
            return None
        return min(lots, self.spec.max_lot)

    def run(self, feature_df: pd.DataFrame, strategy: Strategy) -> BacktestReport:
        if feature_df.empty:
            raise ValueError("Cannot run backtest on an empty DataFrame.")

        ordered = feature_df.sort_values("open_time_utc").reset_index(drop=True)
        signals = strategy.generate_signals(ordered)
        n = len(ordered)

        times: list[datetime] = []
        for t in ordered["open_time_utc"]:
            dt = pd.Timestamp(t).to_pydatetime()
            if not isinstance(dt, datetime):
                raise ValueError("Invalid open_time_utc timestamp in backtest DataFrame.")
            times.append(dt)
        opens = ordered["open"].to_numpy(dtype=float)
        highs = ordered["high"].to_numpy(dtype=float)
        lows = ordered["low"].to_numpy(dtype=float)
        closes = ordered["close"].to_numpy(dtype=float)
        atrs = ordered["atr_14"].to_numpy(dtype=float)
        spreads = (
            ordered["spread_points"].to_numpy(dtype=float)
            if "spread_points" in ordered.columns
            else np.full(n, float(self.config.default_spread_points))
        )

        equity = float(self.config.initial_balance)
        peak_equity = equity
        max_drawdown_abs = 0.0
        max_drawdown_pct = 0.0

        trades: list[SimulatedTrade] = []
        equity_curve: list[EquityPoint] = []
        skipped_risk_cap_trades = 0

        pending_order: dict[str, Any] | None = None
        position: dict[str, Any] | None = None
        last_exit_idx: int | None = None

        for i in range(n):
            bar_time = times[i]
            bar_open = float(opens[i])
            bar_high = float(highs[i])
            bar_low = float(lows[i])
            bar_close = float(closes[i])
            bar_spread = (
                max(0.0, float(spreads[i]))
                * self.config.spread_multiplier
                * self.spec.point_size
            )
            slip = (
                max(0.0, self.config.slippage_points)
                * self.config.slippage_multiplier
                * self.spec.point_size
            )

            # 1. Fill pending order queued from previous bar's close at current bar's open.
            if pending_order is not None and position is None:
                direction = pending_order["direction"]
                sig_atr = pending_order["atr"]
                sl_dist = self.config.sl_atr_mult * sig_atr
                tp_dist = self.config.tp_atr_mult * sig_atr
                lots = self._compute_lot_size(equity, sl_dist)
                if lots is None:
                    skipped_risk_cap_trades += 1
                else:
                    if direction == "BUY":
                        entry_price = bar_open + bar_spread + slip
                        sl_price = entry_price - sl_dist
                        tp_price = entry_price + tp_dist
                        entry_spread = bar_spread
                    else:
                        entry_price = bar_open - slip
                        sl_price = entry_price + sl_dist
                        tp_price = entry_price - tp_dist
                        entry_spread = 0.0

                    position = {
                        "direction": direction,
                        "signal_time_utc": pending_order["signal_time_utc"],
                        "entry_time_utc": bar_time,
                        "entry_bar_idx": i,
                        "entry_price": entry_price,
                        "sl_price": sl_price,
                        "tp_price": tp_price,
                        "lot_size": lots,
                        "entry_spread": entry_spread,
                        "entry_slip": slip,
                        "sl_dist": sl_dist,
                        "best_price": entry_price,
                    }
                pending_order = None

            # 2. Evaluate exits for an open position on current bar.
            if position is not None:
                direction = position["direction"]
                sl_price = position["sl_price"]
                tp_price = position["tp_price"]
                entry_bar_idx = position["entry_bar_idx"]

                exit_price: float | None = None
                exit_reason: str | None = None
                exit_slip = 0.0
                exit_spread = 0.0

                if direction == "BUY":
                    if i > entry_bar_idx and bar_open <= sl_price:
                        exit_price = bar_open - slip
                        exit_reason = "STOP_LOSS"
                        exit_slip = slip
                    elif i > entry_bar_idx and bar_open >= tp_price:
                        exit_price = bar_open
                        exit_reason = "TAKE_PROFIT"
                    else:
                        hit_sl = bar_low <= sl_price
                        hit_tp = bar_high >= tp_price
                        if hit_sl:
                            # Conservative SL-first tie-breaker when both SL & TP touch intrabar.
                            exit_price = sl_price - slip
                            exit_reason = "STOP_LOSS"
                            exit_slip = slip
                        elif hit_tp:
                            exit_price = tp_price
                            exit_reason = "TAKE_PROFIT"
                else:
                    # SELL exits at Ask (= Bid + bar_spread)
                    if i > entry_bar_idx and (bar_open + bar_spread) >= sl_price:
                        exit_price = bar_open + bar_spread + slip
                        exit_reason = "STOP_LOSS"
                        exit_slip = slip
                        exit_spread = bar_spread
                    elif i > entry_bar_idx and (bar_open + bar_spread) <= tp_price:
                        exit_price = bar_open + bar_spread
                        exit_reason = "TAKE_PROFIT"
                        exit_spread = bar_spread
                    else:
                        hit_sl = (bar_high + bar_spread) >= sl_price
                        hit_tp = (bar_low + bar_spread) <= tp_price
                        if hit_sl:
                            exit_price = sl_price + slip
                            exit_reason = "STOP_LOSS"
                            exit_slip = slip
                            exit_spread = bar_spread
                        elif hit_tp:
                            exit_price = tp_price
                            exit_reason = "TAKE_PROFIT"
                            exit_spread = bar_spread

                # Time-based exit or forced end-of-data close
                if exit_price is None:
                    bars_held = i - entry_bar_idx
                    if (
                        self.config.max_holding_bars is not None
                        and bars_held >= self.config.max_holding_bars
                    ):
                        exit_reason = "TIME_EXIT"
                    elif i == n - 1:
                        exit_reason = "END_OF_DATA"

                    if exit_reason is not None:
                        if direction == "BUY":
                            exit_price = bar_close - slip
                            exit_slip = slip
                        else:
                            exit_price = bar_close + bar_spread + slip
                            exit_slip = slip
                            exit_spread = bar_spread

                # Trailing-stop update at bar close (applies from next bar; no lookahead).
                if exit_price is None and self.config.trailing_stop_r is not None:
                    if direction == "BUY":
                        position["best_price"] = max(position["best_price"], bar_high)
                        candidate = (
                            position["best_price"]
                            - self.config.trailing_stop_r * position["sl_dist"]
                        )
                        if candidate > position["sl_price"]:
                            position["sl_price"] = candidate
                    else:
                        position["best_price"] = min(position["best_price"], bar_low)
                        # Shorts exit at Ask; trail off the ask-side extreme for symmetry.
                        candidate = (
                            position["best_price"]
                            + bar_spread
                            + self.config.trailing_stop_r * position["sl_dist"]
                        )
                        if candidate < position["sl_price"]:
                            position["sl_price"] = candidate

                if exit_price is not None and exit_reason is not None:
                    lots = position["lot_size"]
                    if direction == "BUY":
                        price_pnl = (
                            (exit_price - position["entry_price"]) * lots * self.spec.contract_size
                        )
                        spread_cost = (
                            position["entry_spread"] * lots * self.spec.contract_size
                        )
                    else:
                        price_pnl = (
                            (position["entry_price"] - exit_price) * lots * self.spec.contract_size
                        )
                        spread_cost = exit_spread * lots * self.spec.contract_size

                    commission_cost = self.config.commission_per_lot * lots
                    slippage_cost = (
                        (position["entry_slip"] + exit_slip) * lots * self.spec.contract_size
                    )
                    net_pnl = price_pnl - commission_cost
                    gross_pnl = net_pnl + spread_cost + slippage_cost + commission_cost
                    equity += net_pnl

                    trades.append(
                        SimulatedTrade(
                            direction=direction,
                            signal_time_utc=position["signal_time_utc"],
                            entry_time_utc=position["entry_time_utc"],
                            exit_time_utc=bar_time,
                            entry_price=round(position["entry_price"], 5),
                            exit_price=round(exit_price, 5),
                            stop_loss_price=round(sl_price, 5),
                            take_profit_price=round(tp_price, 5),
                            lot_size=round(lots, 4),
                            spread_cost=round(spread_cost, 4),
                            slippage_cost=round(slippage_cost, 4),
                            commission_cost=round(commission_cost, 4),
                            gross_pnl=round(gross_pnl, 4),
                            net_pnl=round(net_pnl, 4),
                            exit_reason=exit_reason,
                        )
                    )
                    position = None
                    last_exit_idx = i

            # 3. Record end-of-bar equity & drawdown.
            mtm_equity = equity
            if position is not None:
                lots = position["lot_size"]
                est_comm = self.config.commission_per_lot * lots
                if position["direction"] == "BUY":
                    unrealized = (
                        (bar_close - position["entry_price"]) * lots * self.spec.contract_size
                        - est_comm
                    )
                else:
                    unrealized = (
                        (position["entry_price"] - (bar_close + bar_spread))
                        * lots
                        * self.spec.contract_size
                        - est_comm
                    )
                mtm_equity = equity + unrealized

            peak_equity = max(peak_equity, mtm_equity)
            dd_abs = max(0.0, peak_equity - mtm_equity)
            dd_pct = (dd_abs / peak_equity * 100.0) if peak_equity > 0.0 else 0.0
            max_drawdown_abs = max(max_drawdown_abs, dd_abs)
            max_drawdown_pct = max(max_drawdown_pct, dd_pct)

            equity_curve.append(
                EquityPoint(
                    timestamp_utc=bar_time,
                    equity=round(mtm_equity, 2),
                    drawdown_pct=round(dd_pct, 4),
                )
            )

            # 4. Generate signal at bar close for next-bar execution (never on final bar).
            cooldown_ok = (
                self.config.cooldown_bars <= 0
                or last_exit_idx is None
                or (i - last_exit_idx) >= self.config.cooldown_bars
            )
            if position is None and pending_order is None and i < n - 1 and cooldown_ok:
                sig = int(signals[i])
                atr_val = float(atrs[i])
                if sig in (LABEL_BUY, LABEL_SELL) and not np.isnan(atr_val) and atr_val > 0.0:
                    pending_order = {
                        "direction": "BUY" if sig == LABEL_BUY else "SELL",
                        "signal_time_utc": bar_time,
                        "atr": atr_val,
                    }

        metrics = self._compute_metrics(
            trades=trades,
            equity_curve=equity_curve,
            initial_balance=self.config.initial_balance,
            final_equity=equity,
            max_drawdown_abs=max_drawdown_abs,
            max_drawdown_pct=max_drawdown_pct,
            skipped_risk_cap_trades=skipped_risk_cap_trades,
        )
        limitations = {
            "execution_granularity": "M15_CANDLE_OHLC",
            "entry_timing": "next_bar_open",
            "intrabar_ambiguity_policy": "conservative_stop_loss_first",
            "tick_data_used": False,
        }
        return BacktestReport(
            strategy_name=strategy.name,
            start_utc=times[0],
            end_utc=times[-1],
            initial_balance=round(self.config.initial_balance, 2),
            final_balance=round(equity, 2),
            config=asdict(self.config),
            metrics=metrics,
            limitations=limitations,
            trades=trades,
            equity_curve=equity_curve,
        )

    @staticmethod
    def _compute_metrics(
        trades: list[SimulatedTrade],
        equity_curve: list[EquityPoint],
        initial_balance: float,
        final_equity: float,
        max_drawdown_abs: float,
        max_drawdown_pct: float,
        skipped_risk_cap_trades: int,
    ) -> dict[str, Any]:
        trade_count = len(trades)
        net_pnl = final_equity - initial_balance
        net_return_pct = (net_pnl / initial_balance * 100.0) if initial_balance > 0 else 0.0

        if trade_count > 0:
            net_arr = np.array([t.net_pnl for t in trades], dtype=float)
            wins = net_arr[net_arr > 0.0]
            losses = net_arr[net_arr < 0.0]
            win_rate = float(len(wins) / trade_count)
            gross_profit = float(np.sum(wins))
            gross_loss = float(np.abs(np.sum(losses)))
            profit_factor = (
                float(gross_profit / gross_loss) if gross_loss > 0.0 else float(gross_profit)
            )
            expectancy = float(np.mean(net_arr))
            avg_win = float(np.mean(wins)) if len(wins) > 0 else 0.0
            avg_loss = float(np.mean(losses)) if len(losses) > 0 else 0.0

            total_spread_cost = float(sum(t.spread_cost for t in trades))
            total_slippage_cost = float(sum(t.slippage_cost for t in trades))
            total_commission_cost = float(sum(t.commission_cost for t in trades))
            total_costs = total_spread_cost + total_slippage_cost + total_commission_cost

            exit_reasons: dict[str, int] = {}
            for t in trades:
                exit_reasons[t.exit_reason] = exit_reasons.get(t.exit_reason, 0) + 1
        else:
            win_rate = 0.0
            gross_profit = 0.0
            gross_loss = 0.0
            profit_factor = 0.0
            expectancy = 0.0
            avg_win = 0.0
            avg_loss = 0.0
            total_spread_cost = 0.0
            total_slippage_cost = 0.0
            total_commission_cost = 0.0
            total_costs = 0.0
            exit_reasons = {}

        sharpe_proxy = 0.0
        if len(equity_curve) > 2:
            eq_vals = np.array([p.equity for p in equity_curve], dtype=float)
            prev = eq_vals[:-1]
            valid = prev > 0.0
            if np.any(valid):
                bar_rets = (eq_vals[1:][valid] - prev[valid]) / prev[valid]
                std = float(np.std(bar_rets))
                if std > 1e-12:
                    sharpe_proxy = float((np.mean(bar_rets) / std) * math.sqrt(252.0 * 96.0))

        return {
            "trade_count": trade_count,
            "skipped_risk_cap_trades": skipped_risk_cap_trades,
            "win_rate": round(win_rate, 4),
            "net_pnl": round(net_pnl, 4),
            "net_return_pct": round(net_return_pct, 4),
            "gross_profit": round(gross_profit, 4),
            "gross_loss": round(gross_loss, 4),
            "profit_factor": round(profit_factor, 4),
            "expectancy": round(expectancy, 4),
            "avg_win": round(avg_win, 4),
            "avg_loss": round(avg_loss, 4),
            "max_drawdown_abs": round(max_drawdown_abs, 4),
            "max_drawdown_pct": round(max_drawdown_pct, 4),
            "total_spread_cost": round(total_spread_cost, 4),
            "total_slippage_cost": round(total_slippage_cost, 4),
            "total_commission_cost": round(total_commission_cost, 4),
            "total_costs": round(total_costs, 4),
            "sharpe_proxy": round(sharpe_proxy, 4),
            "exit_reasons": exit_reasons,
        }
