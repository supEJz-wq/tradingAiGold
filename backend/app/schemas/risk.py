from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class RiskConfigSchema(BaseModel):
    max_risk_per_trade_pct: float = Field(default=0.0025, gt=0.0, le=0.01)
    max_concurrent_positions: int = Field(default=1, ge=1, le=10)
    max_trades_per_day: int = Field(default=20, ge=1, le=200)
    daily_loss_cutoff_pct: float = Field(default=0.01, gt=0.0, le=0.05)
    max_drawdown_cutoff_pct: float = Field(default=0.05, gt=0.0, le=0.20)
    max_spread_points: int = Field(default=60, ge=0, le=500)
    max_quote_age_seconds: int = Field(default=30, ge=5, le=120)
    min_sl_points: float = Field(default=50.0, gt=0.0, le=1000.0)
    max_sl_points: float = Field(default=3000.0, gt=50.0, le=20000.0)
    min_tp_points: float = Field(default=50.0, gt=0.0, le=1000.0)
    # Entry must not drift more than this fraction of ATR from the signal
    # reference price (late fills after a fast move are chased risk).
    max_entry_drift_atr: float = Field(default=0.35, gt=0.0, le=2.0)
    # Spread cost cap expressed in ATR units (dead-market protection).
    max_spread_atr_ratio: float = Field(default=0.20, gt=0.0, le=1.0)
    # Minimum minutes between filled trades on the same symbol.
    cooldown_minutes: int = Field(default=240, ge=0, le=1440)
    stop_loss_mandatory: Literal[True] = True
    take_profit_mandatory: Literal[True] = True
    martingale_enabled: Literal[False] = False
    grid_averaging_enabled: Literal[False] = False
    live_trading_enabled: Literal[False] = False


class EmergencyStopRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class EmergencyStopResetRequest(BaseModel):
    confirm_manual_reactivation: bool
    note: str = Field(default="Manual operator reactivation", max_length=500)


class EmergencyStopStatusResponse(BaseModel):
    active: bool
    reason: str | None = None
    triggered_at_utc: datetime | None = None
    auto_trading_enabled: bool


class TradeProposalSchema(BaseModel):
    symbol_name: str = Field(default="XAUUSD", min_length=1, max_length=50)
    direction: str
    entry_price: float
    stop_loss_price: float | None = None
    take_profit_price: float | None = None
    idempotency_key: str
    signal_time_utc: datetime
    model_version: str | None = None
    model_approved: bool = False
    model_active: bool = False
    signal_eligible: bool = True
    requested_lot_size: float | None = None


class AccountRiskStateSchema(BaseModel):
    is_demo: bool
    equity: float
    balance: float
    peak_equity: float
    daily_starting_equity: float
    open_positions_count: int = 0
    emergency_stop_active: bool = False
    emergency_stop_reason: str | None = None


class MarketRiskStateSchema(BaseModel):
    mt5_connected: bool
    quote_timestamp_utc: datetime | None = None
    now_utc: datetime
    spread_points: int
    contract_size: float = 100.0
    point_size: float = 0.01
    min_lot: float = 0.01
    max_lot: float = 100.0
    lot_step: float = 0.01


class TradeValidationRequest(BaseModel):
    proposal: TradeProposalSchema
    account: AccountRiskStateSchema
    market: MarketRiskStateSchema
    record_accepted_key: bool = False


class RiskViolationResponse(BaseModel):
    rule_code: str
    message: str
    severity: str


class TradeValidationResponse(BaseModel):
    approved: bool
    approved_lot_size: float | None = None
    estimated_risk_amount: float | None = None
    estimated_risk_pct: float | None = None
    violations: list[RiskViolationResponse]


class RiskEventResponse(BaseModel):
    event_id: int
    event_type: str
    severity: str
    rule_code: str
    symbol_name: str | None = None
    idempotency_key: str | None = None
    details: dict[str, Any]
    created_at_utc: datetime

