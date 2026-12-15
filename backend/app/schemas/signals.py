from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SignalEvaluateRequest(BaseModel):
    symbol_id: int = Field(..., ge=1)
    # None = use the thresholds swept at training time and stored in the bundle.
    buy_threshold: float | None = Field(default=None, ge=0.1, le=0.99)
    sell_threshold: float | None = Field(default=None, ge=0.1, le=0.99)
    max_candle_age_minutes: int = Field(default=30, ge=15, le=1440)
    sync_from_mt5: bool = False
    now_utc: datetime | None = None


class TradingSignalResponse(BaseModel):
    signal_id: int
    symbol_id: int
    model_id: int
    model_version: str
    decision_timeframe: str
    candle_open_time_utc: datetime
    prediction_time_utc: datetime
    reference_price: float
    spread_points: int
    buy_probability: float
    sell_probability: float
    hold_probability: float
    final_signal: str
    signal_status: str
    risk_eligible: bool
    eligibility_note: str | None = None


class SignalEvaluateResponse(BaseModel):
    created: bool
    signal: TradingSignalResponse


class ForwardTestingReportResponse(BaseModel):
    symbol_id: int
    total_signals: int
    buy_count: int
    sell_count: int
    hold_count: int
    eligible_count: int
    ineligible_count: int
    eligibility_rate: float
    avg_buy_probability: float
    avg_sell_probability: float
    avg_hold_probability: float
    latest_signal_time_utc: datetime | None = None
    latest_candle_age_minutes: float | None = None
    data_fresh: bool
    recent_error_count: int


class MonitorStartRequest(BaseModel):
    symbol_id: int = Field(..., ge=1)
    poll_interval_seconds: int = Field(default=60, ge=15, le=900)
    sync_from_mt5: bool = False
    buy_threshold: float | None = Field(default=None, ge=0.1, le=0.99)
    sell_threshold: float | None = Field(default=None, ge=0.1, le=0.99)


class MonitorStatusResponse(BaseModel):
    running: bool
    symbol_id: int | None = None
    poll_interval_seconds: int
    sync_from_mt5: bool = False
    buy_threshold: float | None = None
    sell_threshold: float | None = None
    last_run_utc: datetime | None = None
    last_error: str | None = None
    cycles_completed: int
    auto_executions_attempted: int = 0
    last_auto_trade_id: int | None = None


class SignalsSecondBrainToggleRequest(BaseModel):
    enabled: bool


class SignalEngineModeRequest(BaseModel):
    mode: Literal["AI_ONLY", "BRAIN_ONLY", "BOTH"]


class SignalsSecondBrainStatusResponse(BaseModel):
    mode: str = "AI_ONLY"
    enabled: bool
    win_strategy_count: int
    best_expectancy_r: float | None = None
    matching_win_strategies: list[str] = Field(default_factory=list)
    recall_trade_count: int = 0

