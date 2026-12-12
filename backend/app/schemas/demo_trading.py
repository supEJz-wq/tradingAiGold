from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

NewsTradingMode = Literal["OFF", "BLACKOUT_ONLY", "CONFLUENCE_ONLY", "BIAS_STRICT"]


class AutoTradingToggleRequest(BaseModel):
    enabled: bool
    confirm_demo_only: bool = False


class SecondBrainToggleRequest(BaseModel):
    enabled: bool


class NewsModeRequest(BaseModel):
    mode: NewsTradingMode


class DemoTradingStatusResponse(BaseModel):
    mt5_connected: bool
    is_demo: bool
    account_login: int | None = None
    server_name: str | None = None
    balance: float | None = None
    equity: float | None = None
    open_positions_count: int = 0
    auto_trading_enabled: bool
    second_brain_learning_enabled: bool = False
    news_trading_mode: str = "OFF"
    emergency_stop_active: bool
    emergency_stop_reason: str | None = None
    detail: str | None = None


class ExecuteSignalRequest(BaseModel):
    signal_id: int = Field(..., ge=1)
    sl_atr_mult: float = Field(default=1.0, gt=0.1, le=10.0)
    tp_atr_mult: float = Field(default=1.5, gt=0.1, le=10.0)
    require_auto_enabled: bool = False
    now_utc: datetime | None = None


class ClosePositionRequest(BaseModel):
    confirm_close: bool
    reason: str = Field(default="Manual operator close", max_length=300)


class ClosePositionResponse(BaseModel):
    closed: bool
    position_ticket: int
    close_price: float | None = None
    message: str


class DemoTradeResponse(BaseModel):
    demo_trade_id: int
    symbol_id: int
    signal_id: int | None = None
    model_version: str | None = None
    idempotency_key: str
    direction: str
    requested_lot_size: float
    filled_lot_size: float | None = None
    requested_price: float
    executed_price: float | None = None
    stop_loss_price: float
    take_profit_price: float
    close_price: float | None = None
    realized_pnl: float | None = None
    mt5_order_ticket: int | None = None
    mt5_deal_ticket: int | None = None
    mt5_position_ticket: int | None = None
    broker_retcode: int | None = None
    broker_message: str | None = None
    execution_status: str
    reconciliation_status: str
    opened_at_utc: datetime | None = None
    closed_at_utc: datetime | None = None
    created_at_utc: datetime


class OpenPositionResponse(BaseModel):
    position_ticket: int
    symbol_name: str
    direction: str
    volume: float
    open_price: float
    current_price: float
    sl: float
    tp: float
    profit: float
    opened_at_utc: datetime
    magic: int


class ReconcileResponse(BaseModel):
    checked_trades: int
    reconciled_open: int
    reconciled_closed: int
    mismatches: int


class DemoPerformanceReportResponse(BaseModel):
    total_records: int
    open_count: int
    closed_count: int
    rejected_risk_count: int
    failed_execution_count: int
    win_count: int
    loss_count: int
    win_rate: float
    realized_pnl_total: float
    recent_error_count: int

