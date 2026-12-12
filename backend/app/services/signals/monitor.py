import logging
import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.services.execution.service import DemoExecutionService
from app.services.risk.service import RiskService
from app.services.signals.service import SignalEngineService
from trading.execution.mt5_demo_adapter import (
    DemoAccountRequiredError,
    DemoExecutionAdapterProtocol,
    MT5DisconnectedError,
)

logger = logging.getLogger(__name__)


class SignalMonitor:
    """Background M15 polling loop (signal-only by default; demo auto-exec when enabled)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._running = False
        self._symbol_id: int | None = None
        self._poll_interval_seconds = 60
        self._sync_from_mt5 = False
        self._buy_threshold: float | None = None
        self._sell_threshold: float | None = None
        self._last_run_utc: datetime | None = None
        self._last_error: str | None = None
        self._cycles_completed = 0
        self._auto_executions_attempted = 0
        self._last_auto_trade_id: int | None = None

    def start(
        self,
        symbol_id: int,
        poll_interval_seconds: int = 60,
        sync_from_mt5: bool = False,
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if self._running and self._thread and self._thread.is_alive():
                return self.status()

            self._symbol_id = symbol_id
            self._poll_interval_seconds = poll_interval_seconds
            self._sync_from_mt5 = sync_from_mt5
            self._buy_threshold = buy_threshold
            self._sell_threshold = sell_threshold
            self._last_error = None
            self._stop_event.clear()
            self._running = True
            self._thread = threading.Thread(
                target=self._run_loop,
                name="GoldAI-SignalMonitor",
                daemon=True,
            )
            self._thread.start()
            return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_event.set()
            thread = self._thread
            self._running = False

        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        return self.status()

    def status(self) -> dict[str, Any]:
        return {
            "running": self._running,
            "symbol_id": self._symbol_id,
            "poll_interval_seconds": self._poll_interval_seconds,
            "last_run_utc": self._last_run_utc,
            "last_error": self._last_error,
            "cycles_completed": self._cycles_completed,
            "auto_executions_attempted": self._auto_executions_attempted,
            "last_auto_trade_id": self._last_auto_trade_id,
        }

    def run_cycle(
        self,
        db: Session,
        adapter: DemoExecutionAdapterProtocol | None = None,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Run one signal evaluation cycle and optional risk-gated demo auto-execution."""
        if self._symbol_id is None:
            return {"signal_created": False, "signal_id": None, "auto_trade_id": None}

        created, signal_row = SignalEngineService(db=db).evaluate_latest(
            symbol_id=self._symbol_id,
            buy_threshold=self._buy_threshold,
            sell_threshold=self._sell_threshold,
            sync_from_mt5=self._sync_from_mt5,
            now_utc=now_utc,
        )

        auto_trade_id: int | None = None
        risk_service = RiskService(db=db)
        stop_status = risk_service.get_emergency_stop_status()

        if stop_status.get("auto_trading_enabled") and not stop_status.get("active"):
            exec_service = DemoExecutionService(db=db, adapter=adapter)
            try:
                exec_service.reconcile_positions()
            except DemoAccountRequiredError as exc:
                risk_service.trigger_emergency_stop(
                    "Auto-halted: non-demo MT5 account detected during reconciliation."
                )
                self._last_error = str(exc)
                logger.critical("Auto-halted monitor due to non-demo account: %s", exc)
                return {
                    "signal_created": created,
                    "signal_id": signal_row.SignalID,
                    "auto_trade_id": None,
                }
            except MT5DisconnectedError as exc:
                logger.warning("Skipping demo reconciliation while MT5 disconnected: %s", exc)

            if created and signal_row.RiskEligible and signal_row.FinalSignal in ("BUY", "SELL"):
                news_allowed, news_reason = exec_service.evaluate_news_gate(
                    signal_row.FinalSignal, now_utc=now_utc
                )
                if not news_allowed:
                    logger.info(
                        "Auto-execution skipped by news gate for signal %s: %s",
                        signal_row.SignalID,
                        news_reason,
                    )
                else:
                    self._auto_executions_attempted += 1
                    try:
                        trade = exec_service.execute_signal(
                            signal_id=signal_row.SignalID,
                            require_auto_enabled=True,
                            now_utc=now_utc,
                        )
                        auto_trade_id = trade.DemoTradeID
                        self._last_auto_trade_id = trade.DemoTradeID
                    except DemoAccountRequiredError as exc:
                        risk_service.trigger_emergency_stop(
                            "Auto-halted: non-demo MT5 account detected during demo execution."
                        )
                        self._last_error = str(exc)
                        logger.critical(
                            "Auto-halted monitor on non-demo execution attempt: %s", exc
                        )
                    except (ValueError, RuntimeError) as exc:
                        logger.warning(
                            "Auto-execution skipped for signal %s: %s",
                            signal_row.SignalID,
                            exc,
                        )

        return {
            "signal_created": created,
            "signal_id": signal_row.SignalID,
            "auto_trade_id": auto_trade_id,
        }

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            db = SessionLocal()
            try:
                self.run_cycle(db=db)
                self._last_run_utc = datetime.now(timezone.utc).replace(tzinfo=None)
                self._last_error = None
                self._cycles_completed += 1
            except Exception as exc:
                logger.warning("SignalMonitor cycle error: %s", exc)
                self._last_run_utc = datetime.now(timezone.utc).replace(tzinfo=None)
                self._last_error = str(exc)
            finally:
                db.close()

            self._stop_event.wait(timeout=self._poll_interval_seconds)


signal_monitor = SignalMonitor()
