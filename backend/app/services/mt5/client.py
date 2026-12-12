import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import MetaTrader5 as mt5

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class MT5Error(RuntimeError):
    """Base exception for MetaTrader 5 integration errors."""


class MT5ConnectionError(MT5Error):
    """Raised when the local MT5 terminal cannot be initialized or queried."""


class DemoAccountRequiredError(MT5Error):
    """Raised when the connected MT5 account is not a verified demo account."""


class SymbolResolutionError(MT5Error):
    """Raised when the broker's XAU/USD symbol cannot be resolved."""


TIMEFRAME_MAP: dict[str, tuple[int, timedelta]] = {
    "M15": (mt5.TIMEFRAME_M15, timedelta(minutes=15)),
    "H1": (mt5.TIMEFRAME_H1, timedelta(hours=1)),
    "H4": (mt5.TIMEFRAME_H4, timedelta(hours=4)),
    "D1": (mt5.TIMEFRAME_D1, timedelta(days=1)),
}


@dataclass(frozen=True)
class AccountSummary:
    login: int
    company: str
    server: str
    trade_mode: int
    is_demo: bool


@dataclass(frozen=True)
class SymbolSpec:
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


class MT5Client:
    """Adapter around the MetaTrader5 desktop terminal (demo account only)."""

    def __init__(
        self,
        terminal_path: str | None = None,
        broker_utc_offset_hours: int | None = None,
        mt5_module: Any = mt5,
    ) -> None:
        settings = get_settings()
        self.terminal_path = (
            terminal_path if terminal_path is not None else settings.mt5_terminal_path
        )
        self.broker_utc_offset_hours = (
            broker_utc_offset_hours
            if broker_utc_offset_hours is not None
            else settings.mt5_broker_utc_offset_hours
        )
        self._mt5 = mt5_module
        self._connected = False

    def __enter__(self) -> "MT5Client":
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.shutdown()

    def connect(self) -> AccountSummary:
        """Initialize MT5 terminal and enforce demo-account-only access."""
        ok = (
            self._mt5.initialize(path=self.terminal_path)
            if self.terminal_path
            else self._mt5.initialize()
        )
        if not ok:
            code, msg = self._mt5.last_error()
            raise MT5ConnectionError(f"MT5 initialize failed ({code}): {msg}")

        self._connected = True
        return self.verify_demo_account()

    def shutdown(self) -> None:
        if self._connected:
            self._mt5.shutdown()
            self._connected = False

    def verify_demo_account(self) -> AccountSummary:
        """Verify that the active MT5 terminal account is a demo account."""
        account = self._mt5.account_info()
        if account is None:
            self.shutdown()
            raise MT5ConnectionError(
                "MT5 account_info() returned None. Ensure terminal is logged in."
            )

        is_demo = account.trade_mode == self._mt5.ACCOUNT_TRADE_MODE_DEMO
        if not is_demo:
            self.shutdown()
            raise DemoAccountRequiredError(
                "Non-demo MT5 account detected. GoldAI only permits demo accounts."
            )

        return AccountSummary(
            login=int(account.login),
            company=str(account.company),
            server=str(account.server),
            trade_mode=int(account.trade_mode),
            is_demo=True,
        )

    def resolve_symbol(self, hint: str = "XAUUSD") -> SymbolSpec:
        """Locate and select the broker's XAU/USD symbol."""
        candidates = [hint, "XAUUSD", "XAUUSDm", "XAUUSD.a", "XAUUSD.i", "GOLD"]
        seen: set[str] = set()
        for candidate in candidates:
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            info = self._mt5.symbol_info(candidate)
            if info is not None:
                if not info.visible:
                    self._mt5.symbol_select(candidate, True)
                    info = self._mt5.symbol_info(candidate)
                if info is not None:
                    return self._to_symbol_spec(info)

        all_symbols = self._mt5.symbols_get() or []
        for sym in all_symbols:
            if "XAUUSD" in sym.name.upper():
                self._mt5.symbol_select(sym.name, True)
                info = self._mt5.symbol_info(sym.name) or sym
                return self._to_symbol_spec(info)

        raise SymbolResolutionError(
            f"Unable to locate XAU/USD symbol on MT5 broker (hint={hint!r})."
        )

    def fetch_live_bars(
        self,
        symbol_name: str,
        timeframe: str,
        count: int = 2,
    ) -> list[dict[str, Any]]:
        """Most recent bars *including* the currently forming candle (live UI stream)."""
        if timeframe not in TIMEFRAME_MAP:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        mt5_tf, _ = TIMEFRAME_MAP[timeframe]
        rates = self._mt5.copy_rates_from_pos(symbol_name, mt5_tf, 0, count)
        if rates is None:
            code, msg = self._mt5.last_error()
            logger.warning("MT5 copy_rates_from_pos returned None (%s): %s", code, msg)
            return []

        offset = timedelta(hours=self.broker_utc_offset_hours)
        return [
            {
                "open_time_utc": (
                    datetime.fromtimestamp(int(row["time"]), tz=timezone.utc).replace(
                        tzinfo=None
                    )
                    - offset
                ),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "tick_volume": int(row["tick_volume"]),
                "spread_points": int(row["spread"]),
            }
            for row in rates
        ]

    def fetch_latest_rates(
        self,
        symbol_name: str,
        timeframe: str,
        count: int = 5000,
    ) -> list[dict[str, Any]]:
        """Fetch the most recent completed bars straight from the terminal buffer.

        ``copy_rates_range`` only serves what the terminal's history cache holds,
        which can lag behind the live bars. The position-based call always sees the
        latest data, so it is used to sync the tail.
        """
        if timeframe not in TIMEFRAME_MAP:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        mt5_tf, _ = TIMEFRAME_MAP[timeframe]
        rates = self._mt5.copy_rates_from_pos(symbol_name, mt5_tf, 0, count)
        if rates is None:
            code, msg = self._mt5.last_error()
            logger.warning("MT5 copy_rates_from_pos returned None (%s): %s", code, msg)
            return []

        offset = timedelta(hours=self.broker_utc_offset_hours)
        candles: list[dict[str, Any]] = []
        # The final row is the currently forming (unclosed) bar.
        for row in list(rates)[:-1]:
            open_time_utc = (
                datetime.fromtimestamp(int(row["time"]), tz=timezone.utc).replace(tzinfo=None)
                - offset
            )
            candles.append(
                {
                    "open_time_utc": open_time_utc,
                    "open": Decimal(str(row["open"])),
                    "high": Decimal(str(row["high"])),
                    "low": Decimal(str(row["low"])),
                    "close": Decimal(str(row["close"])),
                    "tick_volume": int(row["tick_volume"]),
                    "spread_points": int(row["spread"]),
                    "real_volume": int(row["real_volume"]),
                }
            )
        return candles

    def fetch_rates_range(
        self,
        symbol_name: str,
        timeframe: str,
        start_utc: datetime,
        end_utc: datetime,
    ) -> list[dict[str, Any]]:
        """Fetch completed OHLCV candles from MT5 in UTC."""
        if timeframe not in TIMEFRAME_MAP:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        mt5_tf, tf_delta = TIMEFRAME_MAP[timeframe]
        offset = timedelta(hours=self.broker_utc_offset_hours)
        # The MT5 Python API interprets naive datetimes as the PC's local time, so
        # absolute instants must be passed as timezone-aware UTC datetimes.
        query_start = (start_utc + offset).replace(tzinfo=timezone.utc)
        query_end = (end_utc + offset).replace(tzinfo=timezone.utc)

        rates = self._mt5.copy_rates_range(symbol_name, mt5_tf, query_start, query_end)
        if rates is None:
            code, msg = self._mt5.last_error()
            logger.warning("MT5 copy_rates_range returned None (%s): %s", code, msg)
            return []

        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        candles: list[dict[str, Any]] = []
        for row in rates:
            raw_ts = int(row["time"])
            open_time_utc = (
                datetime.fromtimestamp(raw_ts, tz=timezone.utc).replace(tzinfo=None) - offset
            )
            # Exclude currently forming (unclosed) candle.
            if open_time_utc + tf_delta > now_utc:
                continue

            candles.append(
                {
                    "open_time_utc": open_time_utc,
                    "open": Decimal(str(row["open"])),
                    "high": Decimal(str(row["high"])),
                    "low": Decimal(str(row["low"])),
                    "close": Decimal(str(row["close"])),
                    "tick_volume": int(row["tick_volume"]),
                    "spread_points": int(row["spread"]),
                    "real_volume": int(row["real_volume"]),
                }
            )
        return candles

    @staticmethod
    def _to_symbol_spec(info: Any) -> SymbolSpec:
        return SymbolSpec(
            symbol_name=str(info.name),
            contract_size=Decimal(str(info.trade_contract_size)),
            tick_size=Decimal(str(info.trade_tick_size)),
            tick_value=Decimal(str(info.trade_tick_value)),
            point_size=Decimal(str(info.point)),
            digits=int(info.digits),
            min_lot=Decimal(str(info.volume_min)),
            max_lot=Decimal(str(info.volume_max)),
            lot_step=Decimal(str(info.volume_step)),
            trade_mode=int(info.trade_mode),
        )
