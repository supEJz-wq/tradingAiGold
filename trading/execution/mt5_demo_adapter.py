from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

import MetaTrader5 as mt5

from trading.execution.models import (
    ClosedDealSummary,
    DemoAccountSnapshot,
    LiveQuote,
    OpenPosition,
    OrderExecutionRequest,
    OrderExecutionResult,
)


class DemoExecutionError(RuntimeError):
    """Base error for MT5 demo execution operations."""


class DemoAccountRequiredError(DemoExecutionError):
    """Raised whenever a non-demo MT5 account is detected."""


class MT5DisconnectedError(DemoExecutionError):
    """Raised when the MT5 desktop terminal is unreachable or not logged in."""


class DemoExecutionAdapterProtocol(Protocol):
    """Structural interface satisfied by MT5DemoExecutionAdapter and test doubles."""

    def get_demo_account_snapshot(self) -> DemoAccountSnapshot: ...

    def get_live_quote(self, symbol_name: str) -> LiveQuote: ...

    def get_open_positions(self, symbol_name: str | None = None) -> list[OpenPosition]: ...

    def get_closed_deal_for_position(
        self, position_ticket: int, lookback_days: int = 14
    ) -> ClosedDealSummary | None: ...

    def submit_market_order(self, req: OrderExecutionRequest) -> OrderExecutionResult: ...

    def close_position(self, position_ticket: int) -> OrderExecutionResult: ...

    def modify_position_sl_tp(
        self, position_ticket: int, stop_loss: float, take_profit: float
    ) -> OrderExecutionResult: ...


class MT5DemoExecutionAdapter:
    """Strictly demo-account-only MT5 order and position execution adapter."""

    def __init__(
        self,
        terminal_path: str = "",
        mt5_module: Any = mt5,
        broker_utc_offset_hours: int = 0,
    ) -> None:
        self.terminal_path = terminal_path
        self._mt5 = mt5_module
        # MT5 timestamps are broker server time; convert them to real UTC.
        self.broker_utc_offset_hours = broker_utc_offset_hours

    def _ensure_demo_session(self) -> Any:
        ok = (
            self._mt5.initialize(path=self.terminal_path)
            if self.terminal_path
            else self._mt5.initialize()
        )
        if not ok:
            code, msg = self._mt5.last_error()
            raise MT5DisconnectedError(f"MT5 initialize failed ({code}): {msg}")

        account = self._mt5.account_info()
        if account is None:
            self._mt5.shutdown()
            raise MT5DisconnectedError("MT5 account_info() returned None.")

        if account.trade_mode != self._mt5.ACCOUNT_TRADE_MODE_DEMO:
            self._mt5.shutdown()
            raise DemoAccountRequiredError(
                "LIVE ACCOUNT BLOCKED: GoldAI refuses order/account execution on non-demo accounts."
            )
        return account

    def _resolve_filling_mode(self, symbol_info: Any) -> int:
        filling_mask = int(getattr(symbol_info, "filling_mode", 0))
        if filling_mask & 1:
            return int(self._mt5.ORDER_FILLING_FOK)
        if filling_mask & 2:
            return int(self._mt5.ORDER_FILLING_IOC)
        return int(self._mt5.ORDER_FILLING_RETURN)

    def get_demo_account_snapshot(self) -> DemoAccountSnapshot:
        account = self._ensure_demo_session()
        try:
            return DemoAccountSnapshot(
                connected=True,
                is_demo=True,
                login=int(account.login),
                server=str(account.server),
                company=str(account.company),
                balance=float(account.balance),
                equity=float(account.equity),
                margin_free=float(getattr(account, "margin_free", account.equity)),
                currency=str(getattr(account, "currency", "USD")),
            )
        finally:
            self._mt5.shutdown()

    def get_live_quote(self, symbol_name: str) -> LiveQuote:
        self._ensure_demo_session()
        try:
            info = self._mt5.symbol_info(symbol_name)
            if info is None:
                raise DemoExecutionError(f"Symbol {symbol_name!r} not found in MT5.")
            if not info.visible:
                self._mt5.symbol_select(symbol_name, True)

            tick = self._mt5.symbol_info_tick(symbol_name)
            if tick is None:
                raise MT5DisconnectedError(f"No live tick available for {symbol_name!r}.")

            point = float(info.point) if float(info.point) > 0 else 0.01
            bid = float(tick.bid)
            ask = float(tick.ask)
            spread_pts = round((ask - bid) / point)
            quote_ts = (
                datetime.fromtimestamp(int(tick.time), tz=timezone.utc).replace(tzinfo=None)
                - timedelta(hours=self.broker_utc_offset_hours)
            )
            return LiveQuote(
                symbol_name=symbol_name,
                bid=bid,
                ask=ask,
                spread_points=max(0, spread_pts),
                quote_time_utc=quote_ts,
            )
        finally:
            self._mt5.shutdown()

    def get_open_positions(self, symbol_name: str | None = None) -> list[OpenPosition]:
        self._ensure_demo_session()
        try:
            raw = (
                self._mt5.positions_get(symbol=symbol_name)
                if symbol_name
                else self._mt5.positions_get()
            )
            if not raw:
                return []
            positions: list[OpenPosition] = []
            for p in raw:
                direction = "BUY" if int(p.type) == int(self._mt5.POSITION_TYPE_BUY) else "SELL"
                opened = datetime.fromtimestamp(int(p.time), tz=timezone.utc).replace(
                    tzinfo=None
                )
                positions.append(
                    OpenPosition(
                        position_ticket=int(p.ticket),
                        symbol_name=str(p.symbol),
                        direction=direction,
                        volume=float(p.volume),
                        open_price=float(p.price_open),
                        current_price=float(p.price_current),
                        sl=float(p.sl),
                        tp=float(p.tp),
                        profit=float(p.profit),
                        opened_at_utc=opened,
                        magic=int(p.magic),
                    )
                )
            return positions
        finally:
            self._mt5.shutdown()

    def get_closed_deal_for_position(
        self, position_ticket: int, lookback_days: int = 14
    ) -> ClosedDealSummary | None:
        _ = lookback_days
        self._ensure_demo_session()
        try:
            # In MetaTrader5 bindings, position= is mutually exclusive with date_from/date_to.
            deals = self._mt5.history_deals_get(position=position_ticket)
            if not deals:
                return None

            # Match DEAL_ENTRY_OUT (1) or DEAL_ENTRY_INOUT (2) closing deals.
            out_deals = [d for d in deals if int(getattr(d, "entry", -1)) in (1, 2)]
            target = out_deals[-1] if out_deals else deals[-1]
            closed_ts = datetime.fromtimestamp(int(target.time), tz=timezone.utc).replace(
                tzinfo=None
            )
            return ClosedDealSummary(
                position_ticket=position_ticket,
                deal_ticket=int(target.ticket),
                close_price=float(target.price),
                realized_pnl=float(target.profit),
                closed_at_utc=closed_ts,
            )
        finally:
            self._mt5.shutdown()

    def submit_market_order(self, req: OrderExecutionRequest) -> OrderExecutionResult:
        if req.direction not in ("BUY", "SELL"):
            raise ValueError(f"Unsupported direction: {req.direction!r}")
        if req.lot_size <= 0.0:
            raise ValueError("lot_size must be > 0.")
        if req.stop_loss_price <= 0.0 or req.take_profit_price <= 0.0:
            raise ValueError("Mandatory stop_loss_price and take_profit_price must be > 0.")

        self._ensure_demo_session()
        try:
            info = self._mt5.symbol_info(req.symbol_name)
            if info is None:
                raise DemoExecutionError(f"Symbol {req.symbol_name!r} not found in MT5.")
            if not info.visible:
                self._mt5.symbol_select(req.symbol_name, True)

            tick = self._mt5.symbol_info_tick(req.symbol_name)
            if tick is None:
                return OrderExecutionResult(
                    success=False,
                    retcode=None,
                    message="MT5 symbol_info_tick returned None.",
                    order_ticket=None,
                    deal_ticket=None,
                    position_ticket=None,
                    executed_price=None,
                    filled_volume=None,
                )

            is_buy = req.direction == "BUY"
            order_type = int(self._mt5.ORDER_TYPE_BUY if is_buy else self._mt5.ORDER_TYPE_SELL)
            price = float(tick.ask if is_buy else tick.bid)
            digits = int(info.digits)

            payload = {
                "action": int(self._mt5.TRADE_ACTION_DEAL),
                "symbol": req.symbol_name,
                "volume": round(float(req.lot_size), 4),
                "type": order_type,
                "price": round(price, digits),
                "sl": round(float(req.stop_loss_price), digits),
                "tp": round(float(req.take_profit_price), digits),
                "deviation": int(req.deviation_points),
                "magic": int(req.magic),
                "comment": req.comment,
                "type_time": int(self._mt5.ORDER_TIME_GTC),
                "type_filling": self._resolve_filling_mode(info),
            }

            result = self._mt5.order_send(payload)
            if result is None:
                code, msg = self._mt5.last_error()
                return OrderExecutionResult(
                    success=False,
                    retcode=int(code),
                    message=f"order_send returned None ({code}): {msg}",
                    order_ticket=None,
                    deal_ticket=None,
                    position_ticket=None,
                    executed_price=None,
                    filled_volume=None,
                )

            retcode = int(result.retcode)
            if retcode != int(self._mt5.TRADE_RETCODE_DONE):
                return OrderExecutionResult(
                    success=False,
                    retcode=retcode,
                    message=str(getattr(result, "comment", f"Broker retcode {retcode}")),
                    order_ticket=getattr(result, "order", None),
                    deal_ticket=getattr(result, "deal", None),
                    position_ticket=None,
                    executed_price=None,
                    filled_volume=None,
                )

            order_ticket = int(getattr(result, "order", 0) or 0)
            deal_ticket = int(getattr(result, "deal", 0) or 0)
            pos_ticket = int(getattr(result, "position", 0) or order_ticket)
            return OrderExecutionResult(
                success=True,
                retcode=retcode,
                message=str(getattr(result, "comment", "Executed")),
                order_ticket=order_ticket,
                deal_ticket=deal_ticket,
                position_ticket=pos_ticket,
                executed_price=float(getattr(result, "price", price)),
                filled_volume=float(getattr(result, "volume", req.lot_size)),
            )
        finally:
            self._mt5.shutdown()

    def close_position(self, position_ticket: int) -> OrderExecutionResult:
        self._ensure_demo_session()
        try:
            raw = self._mt5.positions_get(ticket=position_ticket)
            if not raw:
                raise LookupError(f"Open MT5 demo position {position_ticket} not found.")
            pos = raw[0]

            info = self._mt5.symbol_info(pos.symbol)
            tick = self._mt5.symbol_info_tick(pos.symbol)
            if info is None or tick is None:
                return OrderExecutionResult(
                    success=False,
                    retcode=None,
                    message="Symbol info or tick unavailable for closing position.",
                    order_ticket=None,
                    deal_ticket=None,
                    position_ticket=position_ticket,
                    executed_price=None,
                    filled_volume=None,
                )

            is_buy_pos = int(pos.type) == int(self._mt5.POSITION_TYPE_BUY)
            close_type = int(
                self._mt5.ORDER_TYPE_SELL if is_buy_pos else self._mt5.ORDER_TYPE_BUY
            )
            close_price = float(tick.bid if is_buy_pos else tick.ask)
            digits = int(info.digits)

            payload = {
                "action": int(self._mt5.TRADE_ACTION_DEAL),
                "symbol": str(pos.symbol),
                "volume": float(pos.volume),
                "type": close_type,
                "position": int(pos.ticket),
                "price": round(close_price, digits),
                "deviation": 20,
                "magic": int(pos.magic),
                "comment": "GoldAI-Demo-Close",
                "type_time": int(self._mt5.ORDER_TIME_GTC),
                "type_filling": self._resolve_filling_mode(info),
            }

            result = self._mt5.order_send(payload)
            if result is None:
                code, msg = self._mt5.last_error()
                return OrderExecutionResult(
                    success=False,
                    retcode=int(code),
                    message=f"Close order_send returned None ({code}): {msg}",
                    order_ticket=None,
                    deal_ticket=None,
                    position_ticket=position_ticket,
                    executed_price=None,
                    filled_volume=None,
                )

            retcode = int(result.retcode)
            success = retcode == int(self._mt5.TRADE_RETCODE_DONE)
            return OrderExecutionResult(
                success=success,
                retcode=retcode,
                message=str(getattr(result, "comment", f"Retcode {retcode}")),
                order_ticket=int(getattr(result, "order", 0) or 0),
                deal_ticket=int(getattr(result, "deal", 0) or 0),
                position_ticket=position_ticket,
                executed_price=float(getattr(result, "price", close_price)) if success else None,
                filled_volume=float(getattr(result, "volume", pos.volume)) if success else None,
            )
        finally:
            self._mt5.shutdown()

    def modify_position_sl_tp(
        self, position_ticket: int, stop_loss: float, take_profit: float
    ) -> OrderExecutionResult:
        """Move SL/TP on an open position (TRADE_ACTION_SLTP)."""
        self._ensure_demo_session()
        try:
            raw = self._mt5.positions_get(ticket=position_ticket)
            if not raw:
                raise LookupError(f"Open MT5 demo position {position_ticket} not found.")
            pos = raw[0]
            info = self._mt5.symbol_info(pos.symbol)
            digits = int(info.digits) if info is not None else 2
            payload = {
                "action": int(self._mt5.TRADE_ACTION_SLTP),
                "symbol": str(pos.symbol),
                "position": int(pos.ticket),
                "sl": round(float(stop_loss), digits),
                "tp": round(float(take_profit), digits),
                "magic": int(pos.magic),
                "comment": "GoldAI-Demo-BE",
                "type_time": int(self._mt5.ORDER_TIME_GTC),
            }
            result = self._mt5.order_send(payload)
            if result is None:
                code, msg = self._mt5.last_error()
                return OrderExecutionResult(
                    success=False,
                    retcode=int(code),
                    message=f"Modify order_send returned None ({code}): {msg}",
                    order_ticket=None,
                    deal_ticket=None,
                    position_ticket=position_ticket,
                    executed_price=None,
                    filled_volume=None,
                )
            retcode = int(result.retcode)
            return OrderExecutionResult(
                success=retcode == int(self._mt5.TRADE_RETCODE_DONE),
                retcode=retcode,
                message=str(getattr(result, "comment", f"Retcode {retcode}")),
                order_ticket=int(getattr(result, "order", 0) or 0),
                deal_ticket=int(getattr(result, "deal", 0) or 0),
                position_ticket=position_ticket,
                executed_price=None,
                filled_volume=None,
            )
        finally:
            self._mt5.shutdown()
