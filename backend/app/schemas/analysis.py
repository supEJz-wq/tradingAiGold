from datetime import datetime
from typing import Any

from pydantic import BaseModel


class TimeframeSummary(BaseModel):
    timeframe: str
    candle_count: int
    latest_open_time_utc: datetime | None = None
    latest_close: float | None = None
    ema_9: float | None = None
    ema_21: float | None = None
    ema_50: float | None = None
    rsi_14: float | None = None
    atr_14: float | None = None
    trend_dir: int | None = None
    volatility_regime: int | None = None
    last_swing_high: float | None = None
    last_swing_low: float | None = None


class MultiTimeframeSummaryResponse(BaseModel):
    symbol_id: int
    feature_set_version: str
    timeframes: list[TimeframeSummary]
    mtf_trend_alignment: int | None = None


class FeatureSnapshotResponse(BaseModel):
    symbol_id: int
    feature_set_version: str
    count: int
    rows: list[dict[str, Any]]

