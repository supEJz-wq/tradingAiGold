from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class DemoAccountSnapshot:
    connected: bool
    is_demo: bool
    login: int
    server: str
    company: str
    balance: float
    equity: float
    margin_free: float
    currency: str


@dataclass(frozen=True)
class LiveQuote:
    symbol_name: str
    bid: float
    ask: float
    spread_points: int
    quote_time_utc: datetime


@dataclass(frozen=True)
class OpenPosition:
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


@dataclass(frozen=True)
class ClosedDealSummary:
    position_ticket: int
    deal_ticket: int
    close_price: float
    realized_pnl: float
    closed_at_utc: datetime


@dataclass(frozen=True)
class OrderExecutionRequest:
    symbol_name: str
    direction: str
    lot_size: float
    stop_loss_price: float
    take_profit_price: float
    deviation_points: int = 20
    magic: int = 90015
    comment: str = "GoldAI-Demo"


@dataclass(frozen=True)
class OrderExecutionResult:
    success: bool
    retcode: int | None
    message: str
    order_ticket: int | None
    deal_ticket: int | None
    position_ticket: int | None
    executed_price: float | None
    filled_volume: float | None

