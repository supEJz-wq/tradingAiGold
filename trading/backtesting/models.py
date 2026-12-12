from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class SymbolContractSpec:
    symbol_name: str = "XAUUSD"
    contract_size: float = 100.0
    point_size: float = 0.01
    min_lot: float = 0.01
    max_lot: float = 100.0
    lot_step: float = 0.01


@dataclass(frozen=True)
class BacktestConfig:
    initial_balance: float = 10000.0
    risk_per_trade_pct: float = 0.0025
    sl_atr_mult: float = 1.0
    tp_atr_mult: float = 1.5
    max_holding_bars: int | None = 16
    default_spread_points: int = 20
    slippage_points: float = 5.0
    commission_per_lot: float = 7.0
    spread_multiplier: float = 1.0
    slippage_multiplier: float = 1.0
    buy_threshold: float = 0.60
    sell_threshold: float = 0.60
    # Trailing stop distance in multiples of the initial SL distance. When set,
    # the stop only ever tightens (at bar close, from that bar's extreme) to
    # best_price - trailing_stop_r * initial_sl_dist for longs (mirror for shorts).
    trailing_stop_r: float | None = None
    # Bars to wait after a trade exits before a new signal may be queued
    # (mirrors the live risk-engine cooldown; 0 disables).
    cooldown_bars: int = 0


@dataclass(frozen=True)
class SimulatedTrade:
    direction: str
    signal_time_utc: datetime
    entry_time_utc: datetime
    exit_time_utc: datetime
    entry_price: float
    exit_price: float
    stop_loss_price: float
    take_profit_price: float
    lot_size: float
    spread_cost: float
    slippage_cost: float
    commission_cost: float
    gross_pnl: float
    net_pnl: float
    exit_reason: str


@dataclass(frozen=True)
class EquityPoint:
    timestamp_utc: datetime
    equity: float
    drawdown_pct: float


@dataclass(frozen=True)
class BacktestReport:
    strategy_name: str
    start_utc: datetime
    end_utc: datetime
    initial_balance: float
    final_balance: float
    config: dict[str, Any]
    metrics: dict[str, Any]
    limitations: dict[str, Any]
    trades: list[SimulatedTrade] = field(default_factory=list)
    equity_curve: list[EquityPoint] = field(default_factory=list)

