from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

StrategyTypeLiteral = Literal["rule_based", "model"]


class BacktestRunRequest(BaseModel):
    symbol_id: int = Field(..., ge=1)
    strategy_type: StrategyTypeLiteral = "rule_based"
    model_id: int | None = Field(default=None, ge=1)
    dataset_version: str = Field(default="xauusd_m15_v1", min_length=1, max_length=100)
    start_utc: datetime | None = None
    end_utc: datetime | None = None
    initial_balance: float = Field(default=10000.0, gt=0.0)
    risk_per_trade_pct: float = Field(default=0.0025, gt=0.0, le=0.05)
    sl_atr_mult: float = Field(default=1.0, gt=0.1, le=10.0)
    tp_atr_mult: float = Field(default=1.5, gt=0.1, le=10.0)
    max_holding_bars: int | None = Field(default=16, ge=1, le=500)
    default_spread_points: int = Field(default=20, ge=0, le=1000)
    slippage_points: float = Field(default=5.0, ge=0.0, le=500.0)
    commission_per_lot: float = Field(default=7.0, ge=0.0, le=200.0)
    # None = use the thresholds swept at training time and stored in the bundle.
    buy_threshold: float | None = Field(default=None, ge=0.1, le=0.99)
    sell_threshold: float | None = Field(default=None, ge=0.1, le=0.99)
    trailing_stop_r: float | None = Field(default=None, ge=0.1, le=5.0)
    cooldown_bars: int = Field(default=16, ge=0, le=500)


class CostSensitivityRequest(BacktestRunRequest):
    multipliers: list[float] = Field(default=[1.0, 1.5, 2.0], min_length=1, max_length=10)


class BacktestRunSummaryResponse(BaseModel):
    run_id: int
    symbol_id: int
    model_id: int | None = None
    strategy_name: str
    dataset_version: str
    start_utc: datetime
    end_utc: datetime
    initial_balance: float
    final_balance: float
    metrics: dict[str, Any]
    status: str
    created_at_utc: datetime


class BacktestRunDetailResponse(BacktestRunSummaryResponse):
    config: dict[str, Any]
    limitations: dict[str, Any]
    equity_curve: list[dict[str, Any]]


class BacktestTradeResponse(BaseModel):
    trade_id: int
    run_id: int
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


class CostSensitivityItem(BaseModel):
    cost_multiplier: float
    trade_count: int
    win_rate: float
    net_pnl: float
    net_return_pct: float
    profit_factor: float
    max_drawdown_pct: float
    total_costs: float


class CostSensitivityResponse(BaseModel):
    symbol_id: int
    strategy_name: str
    limitations: dict[str, Any]
    scenarios: list[CostSensitivityItem]


class BacktestCompareResponse(BaseModel):
    runs: list[dict[str, Any]]

