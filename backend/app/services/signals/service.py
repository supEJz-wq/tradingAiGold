import json
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select, true
from sqlalchemy.orm import Session

from ai.features.pipeline import build_multi_timeframe_features
from ai.inference.predictor import SignalPredictor
from ai.registry.artifact_store import load_model_bundle
from app.models.ai import AIModel
from app.models.brain import BrainNode
from app.models.market_data import MarketCandle
from app.models.signals import TradingSignal
from app.models.system import AppSetting, SystemLog
from app.services.analysis.service import TIMEFRAMES, AnalysisService
from app.services.market_data.ingestion import MarketDataIngestionService
from app.services.risk.service import RiskService
from trading.risk.engine import is_market_open_utc

logger = logging.getLogger(__name__)

KEY_SIGNALS_SECOND_BRAIN = "signals.use_second_brain"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dec(value: float, places: int) -> Decimal:
    return Decimal(f"{value:.{places}f}")


class SignalEngineService:
    """Signal-only real-time M15 AI inference service (zero order submission)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def is_second_brain_enabled(self) -> bool:
        row = self.db.scalar(
            select(AppSetting).where(AppSetting.SettingKey == KEY_SIGNALS_SECOND_BRAIN)
        )
        return bool(row and (row.SettingValue or "").strip().lower() == "true")

    def get_second_brain_status(self) -> dict[str, Any]:
        wins = list(
            self.db.scalars(
                select(BrainNode)
                .where(BrainNode.Status == "WIN", BrainNode.Kind != "TRADE")
                .order_by(BrainNode.ExpectancyR.desc())
            ).all()
        )
        best_exp = max(
            (float(w.ExpectancyR) for w in wins if w.ExpectancyR is not None),
            default=None,
        )
        return {
            "enabled": self.is_second_brain_enabled(),
            "win_strategy_count": len(wins),
            "best_expectancy_r": best_exp,
            "matching_win_strategies": [w.Title for w in wins[:5]],
        }

    def set_second_brain_enabled(self, enabled: bool) -> dict[str, Any]:
        row = self.db.scalar(
            select(AppSetting).where(AppSetting.SettingKey == KEY_SIGNALS_SECOND_BRAIN)
        )
        val = "true" if enabled else "false"
        if row is None:
            self.db.add(
                AppSetting(
                    SettingKey=KEY_SIGNALS_SECOND_BRAIN,
                    SettingValue=val,
                    Description="Require Second Brain WIN strategy confirmation on signals",
                )
            )
        else:
            row.SettingValue = val
            row.UpdatedAtUTC = _utc_now()
        self._log_system_event(
            "INFO",
            f"Signal Engine Second Brain filter {'enabled' if enabled else 'disabled'}.",
            {"enabled": enabled},
        )
        self.db.commit()
        return self.get_second_brain_status()

    def _check_second_brain_confirmation(self, direction: str) -> tuple[bool, str]:
        """Check if at least one proven WIN strategy in Second Brain supports direction."""
        sig_dir = direction.strip().upper()
        brain_dir = "LONG" if sig_dir == "BUY" else "SHORT"
        wins = list(
            self.db.scalars(
                select(BrainNode)
                .where(BrainNode.Status == "WIN", BrainNode.Kind != "TRADE")
                .order_by(BrainNode.ExpectancyR.desc())
            ).all()
        )
        matched: list[BrainNode] = []
        for w in wins:
            node_dir = (w.Direction or "BOTH").upper()
            title_upper = w.Title.upper()
            if "(BUY)" in title_upper and sig_dir != "BUY":
                continue
            if "(SELL)" in title_upper and sig_dir != "SELL":
                continue
            if node_dir in ("BOTH", brain_dir, sig_dir):
                matched.append(w)

        if not matched:
            return False, "SECOND_BRAIN_NO_WIN_MATCH"
        top = matched[0]
        exp_txt = f"{float(top.ExpectancyR):.2f}R" if top.ExpectancyR is not None else "WIN"
        return True, f"SECOND_BRAIN_CONFIRMED ({top.Title[:45]} · {exp_txt})"

    def _log_system_event(
        self,
        level: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.db.add(
            SystemLog(
                Level=level,
                Source="SignalEngine",
                Message=message,
                Details=json.dumps(details) if details else None,
                CreatedAtUTC=_utc_now(),
            )
        )

    def get_active_approved_model(self) -> AIModel:
        model = self.db.scalar(
            select(AIModel).where(
                AIModel.ApprovalStatus == "APPROVED",
                AIModel.IsActive == true(),
            )
        )
        if model is None:
            self._log_system_event(
                "ERROR",
                "Signal evaluation blocked: no manually approved active AIModel found.",
            )
            self.db.commit()
            raise ValueError(
                "No manually approved active AI model is available for signal generation."
            )
        return model

    def evaluate_latest(
        self,
        symbol_id: int,
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
        max_candle_age_minutes: int = 30,
        sync_from_mt5: bool = False,
        now_utc: datetime | None = None,
    ) -> tuple[bool, TradingSignal]:
        """Evaluate the latest completed M15 candle and persist signal idempotently."""
        eval_now = now_utc or _utc_now()

        if sync_from_mt5:
            try:
                MarketDataIngestionService(db=self.db).sync_from_mt5(
                    timeframes=list(TIMEFRAMES),
                    incremental=True,
                )
            except Exception as exc:
                self._log_system_event(
                    "WARNING",
                    f"MT5 incremental sync before signal evaluation failed: {exc}",
                    {"symbol_id": symbol_id},
                )
                self.db.commit()

        model_row = self.get_active_approved_model()
        try:
            bundle = load_model_bundle(model_row.ArtifactPath)
        except Exception as exc:
            self._log_system_event(
                "ERROR",
                f"Failed to load model artifact {model_row.ModelVersion}: {exc}",
                {"model_id": model_row.ModelID},
            )
            self.db.commit()
            raise ValueError(f"Failed to load model artifact: {exc}") from exc

        analysis = AnalysisService(db=self.db)
        candles_by_tf = {
            tf: analysis.load_candles_df(symbol_id=symbol_id, timeframe=tf, limit=1500)
            for tf in TIMEFRAMES
        }
        mtf_df = build_multi_timeframe_features(candles_by_tf)
        if mtf_df.empty:
            self._log_system_event(
                "ERROR",
                f"No M15 candles available for symbol_id={symbol_id}.",
                {"symbol_id": symbol_id},
            )
            self.db.commit()
            raise ValueError(f"No M15 candles available for symbol_id={symbol_id}.")

        pred = SignalPredictor(
            bundle=bundle,
            buy_threshold=buy_threshold,
            sell_threshold=sell_threshold,
        ).predict_latest(mtf_df)

        existing = self.db.scalar(
            select(TradingSignal).where(
                TradingSignal.SymbolID == symbol_id,
                TradingSignal.ModelID == model_row.ModelID,
                TradingSignal.DecisionTimeframe == "M15",
                TradingSignal.CandleOpenTimeUTC == pred.candle_open_time_utc,
            )
        )
        if existing is not None:
            return False, existing

        # Eligibility & freshness filters (read-only assessment; never submits orders)
        blockers: list[str] = []
        candle_age_min = (eval_now - pred.decision_time_utc).total_seconds() / 60.0
        if candle_age_min > max_candle_age_minutes:
            blockers.append(
                f"STALE_MARKET_DATA ({candle_age_min:.1f}m > {max_candle_age_minutes}m)"
            )
            self._log_system_event(
                "WARNING",
                "Stale market data detected during M15 signal evaluation.",
                {"symbol_id": symbol_id, "candle_age_minutes": round(candle_age_min, 2)},
            )

        risk_svc = RiskService(db=self.db)
        risk_cfg = risk_svc.get_config()
        if pred.spread_points < 0 or pred.spread_points > risk_cfg.max_spread_points:
            blockers.append(
                f"SPREAD_TOO_HIGH ({pred.spread_points} > {risk_cfg.max_spread_points})"
            )

        if not is_market_open_utc(eval_now):
            blockers.append("MARKET_CLOSED")

        stop_status = risk_svc.get_emergency_stop_status()
        if stop_status.get("active"):
            blockers.append("EMERGENCY_STOP_ACTIVE")

        brain_note: str | None = None
        if pred.final_signal in ("BUY", "SELL") and self.is_second_brain_enabled():
            brain_ok, brain_msg = self._check_second_brain_confirmation(pred.final_signal)
            if not brain_ok:
                blockers.append(brain_msg)
            else:
                brain_note = brain_msg

        if pred.final_signal == "HOLD":
            risk_eligible = False
            signal_status = "GENERATED"
            note = "; ".join(blockers) if blockers else "HOLD_SIGNAL"
        else:
            risk_eligible = len(blockers) == 0
            signal_status = "GENERATED" if risk_eligible else "BLOCKED_INELIGIBLE"
            if blockers:
                note = "; ".join(blockers)
            elif brain_note:
                note = f"ELIGIBLE; {brain_note}"
            else:
                note = "ELIGIBLE"

        signal_row = TradingSignal(
            SymbolID=symbol_id,
            ModelID=model_row.ModelID,
            ModelVersion=model_row.ModelVersion,
            DecisionTimeframe="M15",
            CandleOpenTimeUTC=pred.candle_open_time_utc,
            PredictionTimeUTC=eval_now,
            ReferencePrice=_dec(pred.reference_price, 5),
            SpreadPoints=pred.spread_points,
            BuyProbability=_dec(pred.buy_probability, 6),
            SellProbability=_dec(pred.sell_probability, 6),
            HoldProbability=_dec(pred.hold_probability, 6),
            FinalSignal=pred.final_signal,
            SignalStatus=signal_status,
            RiskEligible=risk_eligible,
            EligibilityNote=note[:500] if note else None,
        )
        self.db.add(signal_row)
        self.db.commit()
        return True, signal_row

    def get_latest_signal(self, symbol_id: int | None = None) -> TradingSignal | None:
        stmt = select(TradingSignal)
        if symbol_id is not None:
            stmt = stmt.where(TradingSignal.SymbolID == symbol_id)
        stmt = stmt.order_by(
            TradingSignal.CandleOpenTimeUTC.desc(),
            TradingSignal.SignalID.desc(),
        ).limit(1)
        return self.db.scalar(stmt)

    def list_signals(
        self,
        symbol_id: int | None = None,
        limit: int = 100,
    ) -> list[TradingSignal]:
        stmt = select(TradingSignal)
        if symbol_id is not None:
            stmt = stmt.where(TradingSignal.SymbolID == symbol_id)
        stmt = stmt.order_by(
            TradingSignal.CandleOpenTimeUTC.desc(),
            TradingSignal.SignalID.desc(),
        ).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_forward_report(
        self,
        symbol_id: int,
        max_candle_age_minutes: int = 30,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        eval_now = now_utc or _utc_now()
        signals = self.list_signals(symbol_id=symbol_id, limit=500)
        total = len(signals)
        buy_count = sum(1 for s in signals if s.FinalSignal == "BUY")
        sell_count = sum(1 for s in signals if s.FinalSignal == "SELL")
        hold_count = sum(1 for s in signals if s.FinalSignal == "HOLD")
        eligible_count = sum(1 for s in signals if s.RiskEligible)
        ineligible_count = total - eligible_count

        latest_candle = self.db.scalar(
            select(MarketCandle.OpenTimeUTC)
            .where(MarketCandle.SymbolID == symbol_id, MarketCandle.Timeframe == "M15")
            .order_by(MarketCandle.OpenTimeUTC.desc())
            .limit(1)
        )
        if latest_candle is not None:
            candle_close = latest_candle + timedelta(minutes=15)
            age_min = round((eval_now - candle_close).total_seconds() / 60.0, 2)
            data_fresh = age_min <= max_candle_age_minutes
        else:
            age_min = None
            data_fresh = False

        recent_errors = len(
            self.db.scalars(
                select(SystemLog.LogID)
                .where(SystemLog.Source == "SignalEngine", SystemLog.Level == "ERROR")
                .limit(100)
            ).all()
        )

        return {
            "symbol_id": symbol_id,
            "total_signals": total,
            "buy_count": buy_count,
            "sell_count": sell_count,
            "hold_count": hold_count,
            "eligible_count": eligible_count,
            "ineligible_count": ineligible_count,
            "eligibility_rate": round(eligible_count / total, 4) if total > 0 else 0.0,
            "avg_buy_probability": (
                round(sum(float(s.BuyProbability) for s in signals) / total, 4)
                if total > 0
                else 0.0
            ),
            "avg_sell_probability": (
                round(sum(float(s.SellProbability) for s in signals) / total, 4)
                if total > 0
                else 0.0
            ),
            "avg_hold_probability": (
                round(sum(float(s.HoldProbability) for s in signals) / total, 4)
                if total > 0
                else 0.0
            ),
            "latest_signal_time_utc": signals[0].PredictionTimeUTC if signals else None,
            "latest_candle_age_minutes": age_min,
            "data_fresh": data_fresh,
            "recent_error_count": recent_errors,
        }
