import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai.features.indicators import add_technical_indicators
from app.core.config import get_settings
from app.models.ai import AIModel
from app.models.demo_trading import DemoTrade
from app.models.market_data import TradingSymbol
from app.models.risk import RiskEvent
from app.models.signals import TradingSignal
from app.models.system import AppSetting, SystemLog
from app.services.analysis.service import AnalysisService
from app.services.risk.service import KEY_AUTO_TRADING, RiskService
from trading.execution.models import OrderExecutionRequest
from trading.execution.mt5_demo_adapter import (
    DemoAccountRequiredError,
    DemoExecutionAdapterProtocol,
    MT5DemoExecutionAdapter,
    MT5DisconnectedError,
)
from trading.risk.models import AccountRiskState, MarketRiskState, TradeProposal

KEY_PEAK_EQUITY = "demo.peak_equity"
KEY_DAILY_EQUITY = "demo.daily_starting_equity"
KEY_SECOND_BRAIN_LEARNING = "demo.second_brain_learning_enabled"
KEY_NEWS_TRADING_MODE = "demo.news_trading_mode"
VALID_NEWS_MODES = ("OFF", "BLACKOUT_ONLY", "CONFLUENCE_ONLY", "BIAS_STRICT")
NEWS_BLACKOUT_MINUTES = 30


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dec(val: float, places: int) -> Decimal:
    return Decimal(f"{val:.{places}f}")


def _dec_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class DemoExecutionService:
    """Controlled demo-account-only execution service gated by Phase 6 RiskEngine."""

    def __init__(
        self,
        db: Session,
        adapter: DemoExecutionAdapterProtocol | None = None,
    ) -> None:
        self.db = db
        settings = get_settings()
        self.adapter: DemoExecutionAdapterProtocol = adapter or MT5DemoExecutionAdapter(
            terminal_path=settings.mt5_terminal_path,
            broker_utc_offset_hours=settings.mt5_broker_utc_offset_hours,
        )
        self.risk_service = RiskService(db=db)

    def _log_system(self, level: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.db.add(
            SystemLog(
                Level=level,
                Source="DemoExecution",
                Message=message,
                Details=json.dumps(details) if details else None,
                CreatedAtUTC=_utc_now(),
            )
        )

    def _handle_live_account_blocked(
        self,
        *,
        signal_id: int,
        symbol_name: str,
        idempotency_key: str,
        exc: DemoAccountRequiredError,
    ) -> None:
        self._log_system("CRITICAL", str(exc), {"signal_id": signal_id})
        self.db.add(
            RiskEvent(
                EventType="LIVE_ACCOUNT_BLOCKED",
                Severity="CRITICAL",
                RuleCode="DEMO_ACCOUNT_REQUIRED",
                SymbolName=symbol_name,
                IdempotencyKey=idempotency_key,
                DetailsJSON=json.dumps({"error": str(exc)}),
            )
        )
        self.db.commit()

    def _record_disconnected_trade(
        self,
        *,
        symbol_id: int,
        signal: TradingSignal,
        idempotency_key: str,
        requested_lot_size: float,
        requested_price: float,
        sl_price: float,
        tp_price: float,
        exc: MT5DisconnectedError,
    ) -> DemoTrade:
        self._log_system(
            "ERROR",
            f"MT5 disconnected during demo execution: {exc}",
            {"signal_id": signal.SignalID},
        )
        failed_trade = DemoTrade(
            SymbolID=symbol_id,
            SignalID=signal.SignalID,
            ModelVersion=signal.ModelVersion,
            IdempotencyKey=idempotency_key,
            Direction=signal.FinalSignal,
            RequestedLotSize=_dec(requested_lot_size, 4),
            RequestedPrice=_dec(requested_price, 5),
            StopLossPrice=_dec(sl_price, 5),
            TakeProfitPrice=_dec(tp_price, 5),
            BrokerMessage=str(exc)[:500],
            ExecutionStatus="FAILED_DISCONNECTED",
            ReconciliationStatus="NOT_APPLICABLE",
        )
        self.db.add(failed_trade)
        self.db.commit()
        return failed_trade

    def _upsert_setting(self, key: str, value: str, description: str) -> None:
        row = self.db.scalar(select(AppSetting).where(AppSetting.SettingKey == key))
        if row is None:
            self.db.add(
                AppSetting(
                    SettingKey=key,
                    SettingValue=value,
                    Description=description,
                    UpdatedAtUTC=_utc_now(),
                )
            )
        else:
            row.SettingValue = value
            row.UpdatedAtUTC = _utc_now()

    def _get_setting(self, key: str) -> str | None:
        row = self.db.scalar(select(AppSetting).where(AppSetting.SettingKey == key))
        return row.SettingValue if row is not None else None

    def _update_equity_watermarks(self, equity: float, now_utc: datetime) -> tuple[float, float]:
        raw_peak = self._get_setting(KEY_PEAK_EQUITY)
        peak = max(equity, float(raw_peak)) if raw_peak else equity
        self._upsert_setting(KEY_PEAK_EQUITY, f"{peak:.2f}", "Demo peak equity watermark")

        today_str = now_utc.date().isoformat()
        raw_daily = self._get_setting(KEY_DAILY_EQUITY)
        daily_start = equity
        if raw_daily:
            parsed = json.loads(raw_daily)
            if parsed.get("date") == today_str:
                daily_start = float(parsed.get("equity", equity))
            else:
                self._upsert_setting(
                    KEY_DAILY_EQUITY,
                    json.dumps({"date": today_str, "equity": equity}),
                    "Daily starting demo equity",
                )
        else:
            self._upsert_setting(
                KEY_DAILY_EQUITY,
                json.dumps({"date": today_str, "equity": equity}),
                "Daily starting demo equity",
            )
        return peak, daily_start

    def set_auto_trading(self, enabled: bool, confirm_demo_only: bool) -> dict[str, Any]:
        stop_status = self.risk_service.get_emergency_stop_status()
        if enabled:
            if not confirm_demo_only:
                raise ValueError(
                    "Enabling automatic demo trading requires confirm_demo_only=True."
                )
            if stop_status.get("active"):
                raise RuntimeError(
                    "Cannot enable automatic demo trading while Emergency Stop is active."
                )
            self._upsert_setting(KEY_AUTO_TRADING, "true", "Automatic demo trading activation flag")
            self.db.add(
                RiskEvent(
                    EventType="AUTO_TRADING_ENABLED",
                    Severity="WARNING",
                    RuleCode="MANUAL_ACTIVATION",
                    DetailsJSON=json.dumps({"confirm_demo_only": True}),
                )
            )
        else:
            self._upsert_setting(
                KEY_AUTO_TRADING, "false", "Automatic demo trading activation flag"
            )
            self.db.add(
                RiskEvent(
                    EventType="AUTO_TRADING_DISABLED",
                    Severity="INFO",
                    RuleCode="MANUAL_DEACTIVATION",
                    DetailsJSON=json.dumps({"enabled": False}),
                )
            )
        self.db.commit()
        return self.get_status()

    def is_second_brain_learning_enabled(self) -> bool:
        """Win recording into the Second Brain is automatic and always on.

        The decision (AI_ONLY / BRAIN_ONLY / BOTH) lives only in Signals;
        it never gated *recording*. Kept for API/status compatibility —
        the legacy ``demo.second_brain_learning_enabled`` setting is ignored.
        """
        return True

    def set_second_brain_learning(self, enabled: bool) -> dict[str, Any]:
        """Deprecated toggle endpoint: recording stays always-on."""
        self._upsert_setting(
            KEY_SECOND_BRAIN_LEARNING,
            "true",
            "Auto-harvest closed demo trades into Second Brain memory (automatic, always on)",
        )
        self._log_system(
            "INFO",
            "Second Brain win recording is automatic (always on); legacy learning toggle ignored.",
            {"enabled": True, "requested": enabled},
        )
        self.db.commit()
        return self.get_status()

    def _recheck_second_brain(
        self, signal: TradingSignal
    ) -> tuple[bool, str, dict[str, Any] | None]:
        """Re-ask the decider at execution time, before any trade plan.

        Honours the current engine mode (``signals.engine_mode``) so a mode
        or memory change between signal creation and execution is applied,
        matching the rule used at signal time:
        - AI_ONLY: no brain check.
        - BRAIN_ONLY: brain memory alone must still decide this direction.
        - BOTH: WIN-strategy confirmation is the hard gate; scenario
          recall is advisory and recorded in the returned message.
        """
        if signal.FinalSignal not in ("BUY", "SELL"):
            return True, "SECOND_BRAIN_RECHECK_SKIP (non-directional signal)", None
        from app.services.signals.service import SignalEngineService

        svc = SignalEngineService(db=self.db)
        engine_mode = svc.get_engine_mode()
        if engine_mode == "AI_ONLY":
            return True, "SECOND_BRAIN_RECHECK_OFF (AI_ONLY mode)", None
        if engine_mode == "BRAIN_ONLY":
            # Re-run the same plan with current candles so the extended
            # knowledge checks (OTE/IPDA/PO3 from raw candles) apply at
            # execution time too; failures degrade to ctx-only scoring.
            candles_by_tf = None
            try:
                from app.services.analysis.service import TIMEFRAMES, AnalysisService

                analysis = AnalysisService(db=self.db)
                candles_by_tf = {
                    tf: analysis.load_candles_df(
                        symbol_id=signal.SymbolID, timeframe=tf, limit=1500
                    )
                    for tf in TIMEFRAMES
                }
            except Exception:
                candles_by_tf = None
            brain_dir, brain_msg, brain_details = svc._brain_only_decision(
                svc._scenario_from_stored_signal(signal),
                candles_by_tf=candles_by_tf,
            )
            context = (brain_details or {}).get("context") or {}
            recall = context.get(signal.FinalSignal)
            if brain_dir != signal.FinalSignal:
                return False, f"BRAIN_ONLY_RECHECK_BLOCKED ({brain_msg})", recall
            return True, f"BRAIN_ONLY_RECHECK_OK ({brain_msg})", recall
        ok, brain_msg = svc._check_second_brain_confirmation(signal.FinalSignal)
        if not ok:
            return False, brain_msg, None
        recall = svc._recall_similar_wins(svc._scenario_from_stored_signal(signal))
        if recall.get("found") and recall.get("best_match"):
            best = recall["best_match"]
            avg_txt = (
                f"{float(recall['avg_expectancy_r']):+.2f}R"
                if recall.get("avg_expectancy_r") is not None
                else "n/a"
            )
            brain_msg += (
                f" · RECALL n={recall['match_count']} "
                f"best={str(best['title'])[:30]} ({best['score']}/100, avg {avg_txt})"
            )
        else:
            brain_msg += " · RECALL_NONE"
        return True, brain_msg, recall

    def get_news_trading_mode(self) -> str:
        raw = (self._get_setting(KEY_NEWS_TRADING_MODE) or "OFF").strip().upper()
        return raw if raw in VALID_NEWS_MODES else "OFF"

    def set_news_trading_mode(self, mode: str) -> dict[str, Any]:
        normalized = mode.strip().upper()
        if normalized not in VALID_NEWS_MODES:
            raise ValueError(f"Unsupported news trading mode: {mode}")
        self._upsert_setting(
            KEY_NEWS_TRADING_MODE,
            normalized,
            "News trading gate mode for automatic demo execution",
        )
        self._log_system(
            "INFO",
            f"Demo news trading mode set to {normalized}.",
            {"mode": normalized},
        )
        self.db.commit()
        return self.get_status()

    def evaluate_news_gate(
        self, direction: str, now_utc: datetime | None = None
    ) -> tuple[bool, str]:
        """Check whether auto demo execution is allowed under the active news mode."""
        mode = self.get_news_trading_mode()
        if mode == "OFF":
            return True, "NEWS_OFF"

        eval_time = now_utc or _utc_now()
        try:
            from app.services.news.bias import NewsBiasService

            snap = NewsBiasService(db=self.db).get_current_bias(as_of_utc=eval_time)
        except Exception as exc:
            if mode == "BIAS_STRICT":
                return False, f"News bias unavailable under BIAS_STRICT: {exc}"
            return True, "NEWS_UNAVAILABLE"

        if mode == "BLACKOUT_ONLY":
            next_ev = snap.get("next_high_impact_event")
            if next_ev and int(next_ev.get("minutes_until", 9999)) <= NEWS_BLACKOUT_MINUTES:
                return (
                    False,
                    f"Blocked: HIGH impact event '{next_ev['title']}' in "
                    f"{next_ev['minutes_until']}m.",
                )
            return True, "NEWS_BLACKOUT_CLEAR"

        news_bias = str(snap.get("bias") or "NEUTRAL").upper()
        sig_dir = direction.strip().upper()
        if mode == "CONFLUENCE_ONLY":
            if news_bias in ("BUY", "SELL") and news_bias != sig_dir:
                return (
                    False,
                    f"Blocked by news conflict: signal={sig_dir}, news_bias={news_bias}.",
                )
            return True, f"NEWS_CONFLUENCE_OK ({news_bias})"

        # BIAS_STRICT
        if news_bias != sig_dir:
            return (
                False,
                f"Blocked by strict news bias: signal={sig_dir}, news_bias={news_bias}.",
            )
        return True, f"NEWS_STRICT_OK ({news_bias})"

    def get_status(self) -> dict[str, Any]:
        stop_status = self.risk_service.get_emergency_stop_status()
        brain_enabled = self.is_second_brain_learning_enabled()
        news_mode = self.get_news_trading_mode()
        try:
            snap = self.adapter.get_demo_account_snapshot()
            positions = self.adapter.get_open_positions()
            return {
                "mt5_connected": True,
                "is_demo": snap.is_demo,
                "account_login": snap.login,
                "server_name": snap.server,
                "balance": snap.balance,
                "equity": snap.equity,
                "open_positions_count": len(positions),
                "auto_trading_enabled": stop_status["auto_trading_enabled"],
                "second_brain_learning_enabled": brain_enabled,
                "news_trading_mode": news_mode,
                "emergency_stop_active": stop_status["active"],
                "emergency_stop_reason": stop_status["reason"],
                "detail": None,
            }
        except (MT5DisconnectedError, DemoAccountRequiredError) as exc:
            return {
                "mt5_connected": False,
                "is_demo": False,
                "account_login": None,
                "server_name": None,
                "balance": None,
                "equity": None,
                "open_positions_count": 0,
                "auto_trading_enabled": stop_status["auto_trading_enabled"],
                "second_brain_learning_enabled": brain_enabled,
                "news_trading_mode": news_mode,
                "emergency_stop_active": stop_status["active"],
                "emergency_stop_reason": stop_status["reason"],
                "detail": str(exc),
            }

    def execute_signal(
        self,
        signal_id: int,
        sl_atr_mult: float = 1.0,
        tp_atr_mult: float = 1.5,
        require_auto_enabled: bool = False,
        now_utc: datetime | None = None,
    ) -> DemoTrade:
        eval_now = now_utc or _utc_now()
        signal = self.db.scalar(
            select(TradingSignal).where(TradingSignal.SignalID == signal_id)
        )
        if signal is None:
            raise LookupError(f"TradingSignal {signal_id} not found.")

        symbol = self.db.scalar(
            select(TradingSymbol).where(TradingSymbol.SymbolID == signal.SymbolID)
        )
        if symbol is None:
            raise LookupError(f"TradingSymbol {signal.SymbolID} not found.")

        model_row = self.db.scalar(select(AIModel).where(AIModel.ModelID == signal.ModelID))
        model_approved = bool(model_row and model_row.ApprovalStatus == "APPROVED")
        model_active = bool(model_row and model_row.IsActive)

        if require_auto_enabled and not self.risk_service.get_emergency_stop_status()[
            "auto_trading_enabled"
        ]:
            raise RuntimeError("Automatic demo trading is currently disabled.")

        idempotency_key = f"signal-{signal.SignalID}-{signal.ModelVersion}"
        existing_trade = self.db.scalar(
            select(DemoTrade).where(DemoTrade.IdempotencyKey == idempotency_key)
        )
        if existing_trade is not None:
            raise ValueError(f"Duplicate execution blocked for {idempotency_key}.")

        # Second Brain recheck BEFORE building the trade plan (SL/TP/lot):
        # honours the toggle/memory as they are now, not as they were when
        # the signal was created. No-op when the toggle is OFF.
        brain_ok, brain_msg, brain_recall = self._recheck_second_brain(signal)
        self._log_system(
            "INFO" if brain_ok else "WARNING",
            f"Second Brain recheck for signal {signal.SignalID}: {brain_msg}",
            {
                "signal_id": signal.SignalID,
                "direction": signal.FinalSignal,
                "recall_matches": (brain_recall or {}).get("match_count"),
                "approved": brain_ok,
            },
        )
        self.db.commit()
        if not brain_ok:
            raise RuntimeError(
                f"Second Brain recheck blocked execution for signal "
                f"{signal.SignalID}: {brain_msg}"
            )

        # Estimate ATR from stored M15 candles to construct mandatory SL/TP distances.
        analysis = AnalysisService(db=self.db)
        m15_df = analysis.load_candles_df(symbol_id=symbol.SymbolID, timeframe="M15", limit=100)
        atr_val = float(symbol.PointSize) * 200.0
        if not m15_df.empty:
            enriched = add_technical_indicators(m15_df)
            last_atr = enriched["atr_14"].iloc[-1]
            if last_atr == last_atr and float(last_atr) > 0.0:
                atr_val = float(last_atr)

        sl_dist = atr_val * sl_atr_mult
        tp_dist = atr_val * tp_atr_mult
        ref_price = float(signal.ReferencePrice)
        if signal.FinalSignal == "BUY":
            sl_price = round(ref_price - sl_dist, symbol.Digits)
            tp_price = round(ref_price + tp_dist, symbol.Digits)
        elif signal.FinalSignal == "SELL":
            sl_price = round(ref_price + sl_dist, symbol.Digits)
            tp_price = round(ref_price - tp_dist, symbol.Digits)
        else:
            sl_price = round(ref_price - sl_dist, symbol.Digits)
            tp_price = round(ref_price + tp_dist, symbol.Digits)

        # Query MT5 demo account, live quote, and open positions.
        try:
            account_snap = self.adapter.get_demo_account_snapshot()
            quote = self.adapter.get_live_quote(symbol.SymbolName)
            open_positions = self.adapter.get_open_positions(symbol.SymbolName)
        except DemoAccountRequiredError as exc:
            self._handle_live_account_blocked(
                signal_id=signal_id,
                symbol_name=symbol.SymbolName,
                idempotency_key=idempotency_key,
                exc=exc,
            )
            raise
        except MT5DisconnectedError as exc:
            return self._record_disconnected_trade(
                symbol_id=symbol.SymbolID,
                signal=signal,
                idempotency_key=idempotency_key,
                requested_lot_size=float(symbol.MinLot),
                requested_price=ref_price,
                sl_price=sl_price,
                tp_price=tp_price,
                exc=exc,
            )

        entry_price = quote.ask if signal.FinalSignal == "BUY" else quote.bid
        if signal.FinalSignal == "BUY":
            sl_price = round(entry_price - sl_dist, symbol.Digits)
            tp_price = round(entry_price + tp_dist, symbol.Digits)
        elif signal.FinalSignal == "SELL":
            sl_price = round(entry_price + sl_dist, symbol.Digits)
            tp_price = round(entry_price - tp_dist, symbol.Digits)

        peak_equity, daily_start = self._update_equity_watermarks(account_snap.equity, eval_now)

        proposal = TradeProposal(
            symbol_name=symbol.SymbolName,
            direction=signal.FinalSignal,
            entry_price=entry_price,
            stop_loss_price=sl_price,
            take_profit_price=tp_price,
            idempotency_key=idempotency_key,
            signal_time_utc=signal.CandleOpenTimeUTC,
            model_version=signal.ModelVersion,
            model_approved=model_approved,
            model_active=model_active,
            signal_eligible=signal.RiskEligible,
            reference_price=ref_price,
            atr_value=atr_val,
        )
        day_start_utc = eval_now.replace(hour=0, minute=0, second=0, microsecond=0)
        # Only filled trades count toward the daily budget (not rejected attempts).
        trades_today = len(
            self.db.scalars(
                select(DemoTrade).where(
                    DemoTrade.CreatedAtUTC >= day_start_utc,
                    DemoTrade.MT5PositionTicket.is_not(None),
                )
            ).all()
        )
        last_trade_row = self.db.scalar(
            select(DemoTrade)
            .where(
                DemoTrade.SymbolID == symbol.SymbolID,
                DemoTrade.MT5PositionTicket.is_not(None),
            )
            .order_by(DemoTrade.CreatedAtUTC.desc())
            .limit(1)
        )
        account_state = AccountRiskState(
            is_demo=account_snap.is_demo,
            equity=account_snap.equity,
            balance=account_snap.balance,
            peak_equity=peak_equity,
            daily_starting_equity=daily_start,
            open_positions_count=len(open_positions),
            trades_today=trades_today,
            last_trade_at_utc=last_trade_row.CreatedAtUTC if last_trade_row else None,
        )
        market_state = MarketRiskState(
            mt5_connected=True,
            quote_timestamp_utc=quote.quote_time_utc,
            now_utc=eval_now,
            spread_points=quote.spread_points,
            contract_size=float(symbol.ContractSize),
            point_size=float(symbol.PointSize),
            min_lot=float(symbol.MinLot),
            max_lot=float(symbol.MaxLot),
            lot_step=float(symbol.LotStep),
            atr_value=atr_val,
        )

        # Mandatory Phase 6 RiskEngine validation (never bypassed).
        decision = self.risk_service.validate_trade(
            proposal=proposal,
            account=account_state,
            market=market_state,
            record_accepted_key=True,
        )
        if not decision.approved or decision.approved_lot_size is None:
            reasons = "; ".join(v.rule_code for v in decision.violations)
            rejected_trade = DemoTrade(
                SymbolID=symbol.SymbolID,
                SignalID=signal.SignalID,
                ModelVersion=signal.ModelVersion,
                IdempotencyKey=idempotency_key,
                Direction=signal.FinalSignal,
                RequestedLotSize=_dec(float(symbol.MinLot), 4),
                RequestedPrice=_dec(entry_price, 5),
                StopLossPrice=_dec(sl_price, 5),
                TakeProfitPrice=_dec(tp_price, 5),
                BrokerMessage=reasons[:500],
                ExecutionStatus="REJECTED_RISK",
                ReconciliationStatus="NOT_APPLICABLE",
            )
            self.db.add(rejected_trade)
            self.db.commit()
            return rejected_trade

        exec_req = OrderExecutionRequest(
            symbol_name=symbol.SymbolName,
            direction=signal.FinalSignal,
            lot_size=decision.approved_lot_size,
            stop_loss_price=sl_price,
            take_profit_price=tp_price,
        )
        try:
            exec_res = self.adapter.submit_market_order(exec_req)
        except DemoAccountRequiredError as exc:
            self._handle_live_account_blocked(
                signal_id=signal_id,
                symbol_name=symbol.SymbolName,
                idempotency_key=idempotency_key,
                exc=exc,
            )
            raise
        except MT5DisconnectedError as exc:
            return self._record_disconnected_trade(
                symbol_id=symbol.SymbolID,
                signal=signal,
                idempotency_key=idempotency_key,
                requested_lot_size=decision.approved_lot_size,
                requested_price=entry_price,
                sl_price=sl_price,
                tp_price=tp_price,
                exc=exc,
            )

        if exec_res.success:
            trade_row = DemoTrade(
                SymbolID=symbol.SymbolID,
                SignalID=signal.SignalID,
                ModelVersion=signal.ModelVersion,
                IdempotencyKey=idempotency_key,
                Direction=signal.FinalSignal,
                RequestedLotSize=_dec(decision.approved_lot_size, 4),
                FilledLotSize=(
                    _dec(exec_res.filled_volume, 4)
                    if exec_res.filled_volume is not None
                    else _dec(decision.approved_lot_size, 4)
                ),
                RequestedPrice=_dec(entry_price, 5),
                ExecutedPrice=(
                    _dec(exec_res.executed_price, 5)
                    if exec_res.executed_price is not None
                    else _dec(entry_price, 5)
                ),
                StopLossPrice=_dec(sl_price, 5),
                TakeProfitPrice=_dec(tp_price, 5),
                MT5OrderTicket=exec_res.order_ticket,
                MT5DealTicket=exec_res.deal_ticket,
                MT5PositionTicket=exec_res.position_ticket,
                BrokerRetcode=exec_res.retcode,
                BrokerMessage=exec_res.message[:500],
                ExecutionStatus="OPEN",
                ReconciliationStatus="PENDING",
                OpenedAtUTC=eval_now,
            )
        else:
            self._log_system(
                "ERROR",
                f"MT5 demo order rejected by broker: {exec_res.message}",
                {"signal_id": signal_id, "retcode": exec_res.retcode},
            )
            trade_row = DemoTrade(
                SymbolID=symbol.SymbolID,
                SignalID=signal.SignalID,
                ModelVersion=signal.ModelVersion,
                IdempotencyKey=idempotency_key,
                Direction=signal.FinalSignal,
                RequestedLotSize=_dec(decision.approved_lot_size, 4),
                RequestedPrice=_dec(entry_price, 5),
                StopLossPrice=_dec(sl_price, 5),
                TakeProfitPrice=_dec(tp_price, 5),
                BrokerRetcode=exec_res.retcode,
                BrokerMessage=exec_res.message[:500],
                ExecutionStatus="FAILED_BROKER",
                ReconciliationStatus="NOT_APPLICABLE",
            )

        self.db.add(trade_row)
        self.db.commit()
        return trade_row

    def reconcile_positions(self) -> dict[str, int]:
        live_positions = self.adapter.get_open_positions()
        live_tickets = {p.position_ticket: p for p in live_positions}

        open_rows = list(
            self.db.scalars(
                select(DemoTrade).where(DemoTrade.ExecutionStatus == "OPEN")
            ).all()
        )
        reconciled_open = 0
        reconciled_closed = 0
        mismatches = 0

        for row in open_rows:
            ticket = row.MT5PositionTicket
            if ticket is None:
                row.ReconciliationStatus = "MISMATCH"
                mismatches += 1
                continue

            if ticket in live_tickets:
                row.ReconciliationStatus = "RECONCILED"
                reconciled_open += 1
                continue

            deal = self.adapter.get_closed_deal_for_position(ticket)
            if deal is not None:
                row.ExecutionStatus = "CLOSED"
                row.ClosePrice = _dec(deal.close_price, 5)
                row.RealizedPnL = _dec(deal.realized_pnl, 4)
                row.ClosedAtUTC = deal.closed_at_utc
                row.ReconciliationStatus = "RECONCILED"
                reconciled_closed += 1
            else:
                row.ReconciliationStatus = "MISMATCH"
                mismatches += 1

        self.db.commit()

        if reconciled_closed > 0:
            try:
                from app.services.brain.service import BrainService

                harvest_result = BrainService(db=self.db).harvest_wins()
                self._log_system(
                    "INFO",
                    "Second Brain synced after closed demo trades.",
                    {
                        "reconciled_closed": reconciled_closed,
                        "winning_trades_created": harvest_result.get(
                            "winning_trades_created", 0
                        ),
                        "updated_nodes": harvest_result.get("updated_nodes", 0),
                    },
                )
                self.db.commit()
            except Exception as exc:
                self.db.rollback()
                self._log_system(
                    "WARNING",
                    f"Second Brain auto-sync failed after reconciliation: {exc}",
                    {"reconciled_closed": reconciled_closed},
                )
                self.db.commit()

        return {
            "checked_trades": len(open_rows),
            "reconciled_open": reconciled_open,
            "reconciled_closed": reconciled_closed,
            "mismatches": mismatches,
        }

    def manage_open_positions(self) -> dict[str, int]:
        """Breakeven management from the Entry/Exit knowledge nodes.

        Once an open demo trade is >= +1R in favour, move its stop to
        entry plus a small buffer (5% of the initial risk distance) so the
        trade can no longer lose. Idempotent: the moved SL is persisted on
        the trade row, so later cycles skip it. Adapters without
        ``modify_position_sl_tp`` (test doubles) are skipped gracefully.
        """
        modify = getattr(self.adapter, "modify_position_sl_tp", None)
        open_rows = list(
            self.db.scalars(
                select(DemoTrade).where(DemoTrade.ExecutionStatus == "OPEN")
            ).all()
        )
        if modify is None or not open_rows:
            return {"checked_trades": len(open_rows), "moved_to_breakeven": 0}

        live_by_ticket = {
            p.position_ticket: p for p in self.adapter.get_open_positions()
        }
        moved = 0
        for row in open_rows:
            ticket = row.MT5PositionTicket
            live = live_by_ticket.get(ticket) if ticket is not None else None
            if live is None:
                continue
            entry = _dec_or_none(row.ExecutedPrice) or _dec_or_none(row.RequestedPrice)
            sl = _dec_or_none(row.StopLossPrice)
            tp = _dec_or_none(row.TakeProfitPrice)
            if entry is None or sl is None or tp is None:
                continue
            is_buy = (row.Direction or "").upper() == "BUY"
            # Already protected (SL on the profit side of entry)?
            if (is_buy and sl >= entry) or (not is_buy and sl <= entry):
                continue
            risk_dist = abs(entry - tp) / 1.5 if tp != entry else abs(entry - sl)
            if risk_dist <= 0:
                continue
            current = float(live.current_price)
            favourable = (current - entry) if is_buy else (entry - current)
            if favourable < risk_dist:
                continue
            buffer = risk_dist * 0.05
            new_sl = entry + buffer if is_buy else entry - buffer
            symbol = self.db.get(TradingSymbol, row.SymbolID)
            digits = int(symbol.Digits) if symbol is not None else 2
            new_sl = round(new_sl, digits)
            res = modify(int(ticket), new_sl, float(tp))
            if res.success:
                row.StopLossPrice = _dec(new_sl, 5)
                moved += 1
                self._log_system(
                    "INFO",
                    f"Moved stop to breakeven for demo trade {row.DemoTradeID} "
                    f"(ticket {ticket}) at +1R: SL -> {new_sl}",
                    {
                        "demo_trade_id": row.DemoTradeID,
                        "position_ticket": int(ticket),
                        "new_stop_loss": new_sl,
                    },
                )
            else:
                self._log_system(
                    "WARNING",
                    f"Breakeven stop move failed for demo trade {row.DemoTradeID}: {res.message}",
                    {"demo_trade_id": row.DemoTradeID, "retcode": res.retcode},
                )
        if moved:
            self.db.commit()
        return {"checked_trades": len(open_rows), "moved_to_breakeven": moved}

    def close_position(
        self,
        position_ticket: int,
        confirm_close: bool,
        reason: str = "Manual operator close",
    ) -> dict[str, Any]:
        if not confirm_close:
            raise ValueError("Closing an open position requires confirm_close=True.")

        res = self.adapter.close_position(position_ticket)
        if not res.success:
            self._log_system(
                "ERROR",
                f"Failed to close demo position {position_ticket}: {res.message}",
                {"position_ticket": position_ticket, "retcode": res.retcode},
            )
            self.db.commit()
            raise RuntimeError(f"Broker close failed ({res.retcode}): {res.message}")

        now_utc = _utc_now()
        trade_row = self.db.scalar(
            select(DemoTrade).where(DemoTrade.MT5PositionTicket == position_ticket)
        )
        if trade_row is not None:
            trade_row.ExecutionStatus = "CLOSED"
            trade_row.ReconciliationStatus = "RECONCILED"
            if res.executed_price is not None:
                trade_row.ClosePrice = _dec(res.executed_price, 5)
            try:
                deal = self.adapter.get_closed_deal_for_position(position_ticket)
            except Exception:
                deal = None
            if deal is not None:
                trade_row.RealizedPnL = _dec(deal.realized_pnl, 4)
                if res.executed_price is None:
                    trade_row.ClosePrice = _dec(deal.close_price, 5)
            trade_row.ClosedAtUTC = now_utc
            trade_row.BrokerMessage = f"Closed manually: {reason}"[:500]

        self._log_system(
            "INFO",
            f"Closed demo position {position_ticket}",
            {"position_ticket": position_ticket, "reason": reason},
        )
        self.db.commit()

        # Manual closes bypass reconcile's OPEN-scan (the row is already
        # CLOSED above), so harvest explicitly here. Win recording is
        # automatic: harvest_wins() only ever creates WIN nodes for
        # profitable closed trades, whatever the decider mode.
        if trade_row is not None:
            try:
                from app.services.brain.service import BrainService

                harvest_result = BrainService(db=self.db).harvest_wins()
                self._log_system(
                    "INFO",
                    "Second Brain synced after manual demo close.",
                    {
                        "position_ticket": position_ticket,
                        "winning_trades_created": harvest_result.get(
                            "winning_trades_created", 0
                        ),
                        "updated_nodes": harvest_result.get("updated_nodes", 0),
                    },
                )
                self.db.commit()
            except Exception as exc:
                self.db.rollback()
                self._log_system(
                    "WARNING",
                    f"Second Brain auto-sync failed after manual close: {exc}",
                    {"position_ticket": position_ticket},
                )
                self.db.commit()

        return {
            "closed": True,
            "position_ticket": position_ticket,
            "close_price": res.executed_price,
            "message": res.message,
        }

    def list_open_positions(self) -> list[dict[str, Any]]:
        try:
            positions = self.adapter.get_open_positions()
        except (MT5DisconnectedError, DemoAccountRequiredError):
            return []
        return [
            {
                "position_ticket": p.position_ticket,
                "symbol_name": p.symbol_name,
                "direction": p.direction,
                "volume": p.volume,
                "open_price": p.open_price,
                "current_price": p.current_price,
                "sl": p.sl,
                "tp": p.tp,
                "profit": p.profit,
                "opened_at_utc": p.opened_at_utc,
                "magic": p.magic,
            }
            for p in positions
        ]

    def list_trades(self, limit: int = 100) -> list[DemoTrade]:
        return list(
            self.db.scalars(
                select(DemoTrade)
                .order_by(DemoTrade.CreatedAtUTC.desc(), DemoTrade.DemoTradeID.desc())
                .limit(limit)
            ).all()
        )

    def get_performance_report(self) -> dict[str, Any]:
        trades = self.list_trades(limit=1000)
        open_count = sum(1 for t in trades if t.ExecutionStatus == "OPEN")
        closed = [t for t in trades if t.ExecutionStatus == "CLOSED"]
        rejected_risk = sum(1 for t in trades if t.ExecutionStatus == "REJECTED_RISK")
        failed = sum(
            1
            for t in trades
            if t.ExecutionStatus in ("FAILED_DISCONNECTED", "FAILED_BROKER")
        )
        pnls = [float(t.RealizedPnL) for t in closed if t.RealizedPnL is not None]
        wins = sum(1 for p in pnls if p > 0.0)
        losses = sum(1 for p in pnls if p < 0.0)
        win_rate = round(wins / len(pnls), 4) if pnls else 0.0
        realized_total = round(sum(pnls), 4)

        recent_errors = len(
            self.db.scalars(
                select(SystemLog.LogID)
                .where(
                    SystemLog.Source == "DemoExecution",
                    SystemLog.Level.in_(["ERROR", "CRITICAL"]),
                )
                .limit(100)
            ).all()
        )

        return {
            "total_records": len(trades),
            "open_count": open_count,
            "closed_count": len(closed),
            "rejected_risk_count": rejected_risk,
            "failed_execution_count": failed,
            "win_count": wins,
            "loss_count": losses,
            "win_rate": win_rate,
            "realized_pnl_total": realized_total,
            "recent_error_count": recent_errors,
        }
