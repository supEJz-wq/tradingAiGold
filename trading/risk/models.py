from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class RiskConfig:
    """Validated demo-only risk configuration with mandatory safety invariants."""

    max_risk_per_trade_pct: float = 0.0025
    max_concurrent_positions: int = 1
    max_trades_per_day: int = 20
    daily_loss_cutoff_pct: float = 0.01
    max_drawdown_cutoff_pct: float = 0.05
    max_spread_points: int = 60
    max_quote_age_seconds: int = 30
    min_sl_points: float = 50.0
    max_sl_points: float = 3000.0
    min_tp_points: float = 50.0
    # Entry must not drift more than this fraction of ATR from the signal
    # reference price (stale/late fills after a fast move are chased risk).
    max_entry_drift_atr: float = 0.35
    # Spread cost expressed in ATR units; dead-market spreads that are huge
    # relative to volatility destroy expectancy even when nominally small.
    max_spread_atr_ratio: float = 0.20
    # Minimum minutes between filled trades on the same symbol (16 M15 bars).
    cooldown_minutes: int = 240
    stop_loss_mandatory: bool = True
    take_profit_mandatory: bool = True
    martingale_enabled: bool = False
    grid_averaging_enabled: bool = False
    live_trading_enabled: bool = False

    def __post_init__(self) -> None:
        if not (0.0 < self.max_risk_per_trade_pct <= 0.01):
            raise ValueError("max_risk_per_trade_pct must be within (0.0, 0.01].")
        if not (1 <= self.max_concurrent_positions <= 10):
            raise ValueError("max_concurrent_positions must be between 1 and 10.")
        if not (1 <= self.max_trades_per_day <= 200):
            raise ValueError("max_trades_per_day must be between 1 and 200.")
        if not (0.0 < self.daily_loss_cutoff_pct <= 0.05):
            raise ValueError("daily_loss_cutoff_pct must be within (0.0, 0.05].")
        if not (0.0 < self.max_drawdown_cutoff_pct <= 0.20):
            raise ValueError("max_drawdown_cutoff_pct must be within (0.0, 0.20].")
        if self.max_spread_points < 0:
            raise ValueError("max_spread_points must be >= 0.")
        if not (5 <= self.max_quote_age_seconds <= 120):
            raise ValueError("max_quote_age_seconds must be within [5, 120].")
        if self.min_sl_points <= 0.0 or self.max_sl_points <= self.min_sl_points:
            raise ValueError("Invalid min_sl_points / max_sl_points bounds.")
        if self.min_tp_points <= 0.0:
            raise ValueError("min_tp_points must be > 0.")
        if not (0.0 < self.max_entry_drift_atr <= 2.0):
            raise ValueError("max_entry_drift_atr must be within (0.0, 2.0].")
        if not (0.0 < self.max_spread_atr_ratio <= 1.0):
            raise ValueError("max_spread_atr_ratio must be within (0.0, 1.0].")
        if not (0 <= self.cooldown_minutes <= 1440):
            raise ValueError("cooldown_minutes must be within [0, 1440].")
        if not self.stop_loss_mandatory:
            raise ValueError("Stop-loss is mandatory and cannot be disabled.")
        if not self.take_profit_mandatory:
            raise ValueError("Take-profit is mandatory and cannot be disabled.")
        if self.martingale_enabled:
            raise ValueError("Martingale is permanently disabled.")
        if self.grid_averaging_enabled:
            raise ValueError("Grid averaging is permanently disabled.")
        if self.live_trading_enabled:
            raise ValueError("Live-account trading is permanently disabled.")


@dataclass(frozen=True)
class TradeProposal:
    symbol_name: str
    direction: str
    entry_price: float
    stop_loss_price: float | None
    take_profit_price: float | None
    idempotency_key: str
    signal_time_utc: datetime
    model_version: str | None = None
    model_approved: bool = False
    model_active: bool = False
    signal_eligible: bool = True
    requested_lot_size: float | None = None
    # Signal-time reference price + ATR at signal time, for drift gating.
    reference_price: float | None = None
    atr_value: float | None = None


@dataclass(frozen=True)
class AccountRiskState:
    is_demo: bool
    equity: float
    balance: float
    peak_equity: float
    daily_starting_equity: float
    open_positions_count: int = 0
    trades_today: int = 0
    last_trade_at_utc: datetime | None = None
    emergency_stop_active: bool = False
    emergency_stop_reason: str | None = None


@dataclass(frozen=True)
class MarketRiskState:
    mt5_connected: bool
    quote_timestamp_utc: datetime | None
    now_utc: datetime
    spread_points: int
    contract_size: float = 100.0
    point_size: float = 0.01
    min_lot: float = 0.01
    max_lot: float = 100.0
    lot_step: float = 0.01
    atr_value: float | None = None


@dataclass(frozen=True)
class RiskViolation:
    rule_code: str
    message: str
    severity: str = "WARNING"


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    approved_lot_size: float | None
    estimated_risk_amount: float | None
    estimated_risk_pct: float | None
    violations: list[RiskViolation] = field(default_factory=list)

