from dataclasses import replace
from typing import Any

import pandas as pd

from trading.backtesting.engine import BacktestEngine
from trading.backtesting.models import BacktestConfig, SymbolContractSpec
from trading.strategies.base import Strategy


def run_cost_sensitivity(
    feature_df: pd.DataFrame,
    strategy: Strategy,
    spec: SymbolContractSpec,
    base_config: BacktestConfig,
    multipliers: tuple[float, ...] = (1.0, 1.5, 2.0),
) -> list[dict[str, Any]]:
    """Run deterministic cost-sensitivity sweeps across spread and slippage multipliers."""
    results: list[dict[str, Any]] = []
    for mult in multipliers:
        cfg = replace(
            base_config,
            spread_multiplier=float(mult),
            slippage_multiplier=float(mult),
        )
        report = BacktestEngine(spec=spec, config=cfg).run(feature_df, strategy)
        results.append(
            {
                "cost_multiplier": float(mult),
                "trade_count": report.metrics["trade_count"],
                "win_rate": report.metrics["win_rate"],
                "net_pnl": report.metrics["net_pnl"],
                "net_return_pct": report.metrics["net_return_pct"],
                "profit_factor": report.metrics["profit_factor"],
                "max_drawdown_pct": report.metrics["max_drawdown_pct"],
                "total_costs": report.metrics["total_costs"],
            }
        )
    return results


def compare_backtest_runs(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Produce a normalized side-by-side comparison table across stored backtest runs."""
    compared: list[dict[str, Any]] = []
    for run in runs:
        metrics = run.get("metrics", {})
        compared.append(
            {
                "run_id": run["run_id"],
                "strategy_name": run["strategy_name"],
                "model_id": run.get("model_id"),
                "start_utc": run["start_utc"],
                "end_utc": run["end_utc"],
                "initial_balance": run["initial_balance"],
                "final_balance": run["final_balance"],
                "trade_count": metrics.get("trade_count", 0),
                "win_rate": metrics.get("win_rate", 0.0),
                "net_pnl": metrics.get("net_pnl", 0.0),
                "net_return_pct": metrics.get("net_return_pct", 0.0),
                "profit_factor": metrics.get("profit_factor", 0.0),
                "expectancy": metrics.get("expectancy", 0.0),
                "max_drawdown_pct": metrics.get("max_drawdown_pct", 0.0),
                "total_costs": metrics.get("total_costs", 0.0),
            }
        )
    return compared

