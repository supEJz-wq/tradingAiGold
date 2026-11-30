from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

TimeframeLiteral = Literal["M15", "H1", "H4", "D1"]


class MT5StatusResponse(BaseModel):
    connected: bool
    is_demo: bool
    broker_name: str | None = None
    server_name: str | None = None
    account_login: int | None = None
    symbol_resolved: str | None = None
    detail: str | None = None


class TradingSymbolResponse(BaseModel):
    symbol_id: int
    broker_id: int
    symbol_name: str
    contract_size: Decimal
    tick_size: Decimal
    tick_value: Decimal
    point_size: Decimal
    digits: int
    min_lot: Decimal
    max_lot: Decimal
    lot_step: Decimal
    trade_mode: int
    updated_at_utc: datetime


class CandleResponse(BaseModel):
    open_time_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    tick_volume: int
    spread_points: int
    real_volume: int


class DataImportResponse(BaseModel):
    import_id: int
    symbol_id: int
    timeframe: str
    range_start_utc: datetime
    range_end_utc: datetime
    status: str
    rows_fetched: int
    rows_inserted: int
    error_message: str | None = None
    started_at_utc: datetime
    completed_at_utc: datetime | None = None


class DataQualityIssueResponse(BaseModel):
    issue_id: int
    import_id: int | None = None
    timeframe: str
    issue_type: str
    severity: str
    candle_time_utc: datetime | None = None
    description: str
    detected_at_utc: datetime


class SyncRequest(BaseModel):
    timeframes: list[TimeframeLiteral] = Field(default=["M15", "H1", "H4", "D1"])
    history_years: int | None = Field(default=None, ge=1, le=20)
    incremental: bool = Field(default=True)

