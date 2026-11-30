import logging
import threading
from datetime import datetime, timezone
from typing import Any

from app.database.session import SessionLocal
from app.services.signals.service import SignalEngineService

logger = logging.getLogger(__name__)


class SignalMonitor:
    """Background polling loop for signal-only M15 inference (stopped by default)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._running = False
        self._symbol_id: int | None = None
        self._poll_interval_seconds = 60
        self._sync_from_mt5 = False
        self._buy_threshold = 0.50
        self._sell_threshold = 0.50
        self._last_run_utc: datetime | None = None
        self._last_error: str | None = None
        self._cycles_completed = 0

    def start(
        self,
        symbol_id: int,
        poll_interval_seconds: int = 60,
        sync_from_mt5: bool = False,
        buy_threshold: float = 0.50,
        sell_threshold: float = 0.50,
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
        }

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            db = SessionLocal()
            try:
                if self._symbol_id is not None:
                    SignalEngineService(db=db).evaluate_latest(
                        symbol_id=self._symbol_id,
                        buy_threshold=self._buy_threshold,
                        sell_threshold=self._sell_threshold,
                        sync_from_mt5=self._sync_from_mt5,
                    )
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
