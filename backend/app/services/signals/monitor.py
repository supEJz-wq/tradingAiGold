import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models.demo_trading import DemoTrade
from app.services.execution.service import DemoExecutionService
from app.services.risk.service import RiskService
from app.services.signals.service import SignalEngineService
from trading.execution.mt5_demo_adapter import (
    DemoAccountRequiredError,
    DemoExecutionAdapterProtocol,
    MT5DisconnectedError,
)

logger = logging.getLogger(__name__)


def _catchup_eligible(
    signal_row: Any, has_attempt: bool, already_attempted: bool, now_utc: datetime
) -> bool:
    """Whether a pre-existing signal should be auto-executed as a catch-up.

    The monitor normally only executes signals it creates itself in the
    same cycle. Signals created manually (Evaluate button) or before a
    monitor/backend restart would otherwise never trade. Catch-up applies
    the same gates as a fresh signal (news gate + brain recheck + risk
    engine incl. entry-drift all still run inside execute_signal), is
    limited to still-fresh candles (decision time + 30m, mirroring the
    signal freshness rule), and never re-attempts a signal that already
    has an execution record.
    """
    if already_attempted or has_attempt:
        return False
    if not signal_row.RiskEligible or signal_row.FinalSignal not in ("BUY", "SELL"):
        return False
    decision_time = signal_row.CandleOpenTimeUTC + timedelta(minutes=15)
    return (now_utc - decision_time).total_seconds() <= 30 * 60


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
        self._catch_up_attempted_ids: set[int] = set()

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
            self._catch_up_attempted_ids = set()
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
            "sync_from_mt5": self._sync_from_mt5,
            "buy_threshold": self._buy_threshold,
            "sell_threshold": self._sell_threshold,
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

            # Breakeven management: lock +1R profits at entry+buffer.
            try:
                exec_service.manage_open_positions()
            except DemoAccountRequiredError as exc:
                risk_service.trigger_emergency_stop(
                    "Auto-halted: non-demo MT5 account detected during position management."
                )
                self._last_error = str(exc)
                logger.critical("Auto-halted monitor due to non-demo account: %s", exc)
                return {
                    "signal_created": created,
                    "signal_id": signal_row.SignalID,
                    "auto_trade_id": None,
                }
            except Exception as exc:
                logger.warning("Skipping breakeven management this cycle: %s", exc)

            # Fresh signals execute immediately; pre-existing eligible
            # signals (manual Evaluate, or created before this monitor
            # session started) get one catch-up attempt while still fresh.
            should_execute = created
            if not should_execute and signal_row.SignalID not in self._catch_up_attempted_ids:
                # One catch-up consideration per signal per monitor session.
                self._catch_up_attempted_ids.add(signal_row.SignalID)
                has_attempt = (
                    db.scalar(
                        select(DemoTrade).where(
                            DemoTrade.IdempotencyKey
                            == f"signal-{signal_row.SignalID}-{signal_row.ModelVersion}"
                        )
                    )
                    is not None
                )
                eval_now = now_utc or datetime.now(timezone.utc).replace(tzinfo=None)
                should_execute = _catchup_eligible(signal_row, has_attempt, False, eval_now)
                if should_execute:
                    logger.info(
                        "SignalMonitor catch-up execution for pre-existing signal %s",
                        signal_row.SignalID,
                    )

            if (
                should_execute
                and signal_row.RiskEligible
                and signal_row.FinalSignal in ("BUY", "SELL")
            ):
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
