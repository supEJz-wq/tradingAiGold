import json
import logging
import re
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
from app.services.brain.service import (
    BrainService,
    _dec_or_none,
    _scenario_of_node,
    htf_trend_summary,
    htf_trend_summary_db,
    normalize_direction,
    scenario_fingerprint,
    session_of_utc,
)
from app.services.market_data.ingestion import MarketDataIngestionService
from app.services.risk.service import RiskService
from app.services.signals.confluence import evaluate_confluence, evaluate_knowledge_checks
from trading.risk.engine import is_market_open_utc

logger = logging.getLogger(__name__)

KEY_SIGNALS_SECOND_BRAIN = "signals.use_second_brain"
KEY_ENGINE_MODE = "signals.engine_mode"
KEY_CONFLUENCE_GATE = "signals.confluence_gate"

#: Signal engine modes — the single source of truth for which decider
#: (AI model, Second Brain, or both) drives signal generation *and* the
#: execution-time recheck. ``signals.use_second_brain`` is kept as a legacy
#: mirror (true unless AI_ONLY) so older readers keep working.
ENGINE_MODES = ("AI_ONLY", "BRAIN_ONLY", "BOTH")

#: BRAIN_ONLY aggregate fallback: a direction needs at least this many
#: evidence-bearing past wins, and its average evidence must beat the
#: opposite direction by at least this relative margin, otherwise HOLD.
BRAIN_ONLY_MIN_WINS = 10
BRAIN_ONLY_MIN_EDGE = 0.10


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dec(value: float, places: int) -> Decimal:
    return Decimal(f"{value:.{places}f}")


class SignalEngineService:
    """Signal-only real-time M15 AI inference service (zero order submission)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _legacy_second_brain_enabled(self) -> bool:
        row = self.db.scalar(
            select(AppSetting).where(AppSetting.SettingKey == KEY_SIGNALS_SECOND_BRAIN)
        )
        return bool(row and (row.SettingValue or "").strip().lower() == "true")

    def get_engine_mode(self) -> str:
        """Current decider mode: AI_ONLY, BRAIN_ONLY, or BOTH.

        Reads ``signals.engine_mode``; when unset, derives from the legacy
        ``signals.use_second_brain`` toggle (true -> BOTH, else AI_ONLY) so
        existing installations keep their previous behaviour.
        """
        row = self.db.scalar(
            select(AppSetting).where(AppSetting.SettingKey == KEY_ENGINE_MODE)
        )
        mode = (row.SettingValue or "").strip().upper() if row else ""
        if mode in ENGINE_MODES:
            return mode
        return "BOTH" if self._legacy_second_brain_enabled() else "AI_ONLY"

    def is_second_brain_enabled(self) -> bool:
        """True when the Second Brain participates in decisions (BRAIN_ONLY/BOTH)."""
        return self.get_engine_mode() in ("BRAIN_ONLY", "BOTH")

    def _confluence_gate_enabled(self) -> bool:
        """Exact-fit entry gate (fundamentals/SMC-ICT checks). Default ON.

        Set ``signals.confluence_gate=false`` to bypass (decider modes then
        behave exactly as before this gate existed).
        """
        row = self.db.scalar(
            select(AppSetting).where(AppSetting.SettingKey == KEY_CONFLUENCE_GATE)
        )
        if row is None:
            return True
        return (row.SettingValue or "").strip().lower() != "false"

    def _current_news_bias(self, as_of: datetime) -> str | None:
        try:
            from app.services.news.bias import NewsBiasService

            snap = NewsBiasService(db=self.db).get_current_bias(as_of_utc=as_of)
            return str(snap.get("bias") or "NEUTRAL")
        except Exception:
            return None

    def _upsert_setting(self, key: str, value: str, description: str) -> None:
        row = self.db.scalar(select(AppSetting).where(AppSetting.SettingKey == key))
        if row is None:
            self.db.add(
                AppSetting(SettingKey=key, SettingValue=value, Description=description)
            )
        else:
            row.SettingValue = value
            row.UpdatedAtUTC = _utc_now()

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
        recall_trade_count = len(
            list(
                self.db.scalars(
                    select(BrainNode).where(
                        BrainNode.Status == "WIN", BrainNode.Kind == "TRADE"
                    )
                ).all()
            )
        )
        mode = self.get_engine_mode()
        return {
            "mode": mode,
            "enabled": mode != "AI_ONLY",
            "win_strategy_count": len(wins),
            "best_expectancy_r": best_exp,
            "matching_win_strategies": [w.Title for w in wins[:5]],
            "recall_trade_count": recall_trade_count,
        }

    def set_engine_mode(self, mode: str) -> dict[str, Any]:
        """Set the decider mode everywhere it is read (signals + execution).

        Writes ``signals.engine_mode`` and mirrors it into the legacy
        ``signals.use_second_brain`` key (true unless AI_ONLY).
        """
        normalized = str(mode or "").strip().upper()
        if normalized not in ENGINE_MODES:
            raise ValueError(
                f"Invalid engine mode '{mode}'. Expected one of: {', '.join(ENGINE_MODES)}."
            )
        self._upsert_setting(
            KEY_ENGINE_MODE,
            normalized,
            "Signal decider mode: AI_ONLY, BRAIN_ONLY, or BOTH",
        )
        self._upsert_setting(
            KEY_SIGNALS_SECOND_BRAIN,
            "true" if normalized != "AI_ONLY" else "false",
            "Legacy mirror of signals.engine_mode (Second Brain participates unless AI_ONLY)",
        )
        self._log_system_event(
            "INFO",
            f"Signal Engine mode set to {normalized}.",
            {"mode": normalized},
        )
        self.db.commit()
        return self.get_second_brain_status()

    def set_second_brain_enabled(self, enabled: bool) -> dict[str, Any]:
        """Legacy toggle kept for compatibility: on -> BOTH, off -> AI_ONLY."""
        return self.set_engine_mode("BOTH" if enabled else "AI_ONLY")

    def _best_win_strategy(self, direction: str) -> BrainNode | None:
        """Highest-expectancy proven WIN strategy supporting ``direction``."""
        sig_dir = direction.strip().upper()
        brain_dir = "LONG" if sig_dir == "BUY" else "SHORT"
        wins = list(
            self.db.scalars(
                select(BrainNode)
                .where(BrainNode.Status == "WIN", BrainNode.Kind != "TRADE")
                .order_by(BrainNode.ExpectancyR.desc())
            ).all()
        )
        for w in wins:
            node_dir = (w.Direction or "BOTH").upper()
            title_upper = w.Title.upper()
            if "(BUY)" in title_upper and sig_dir != "BUY":
                continue
            if "(SELL)" in title_upper and sig_dir != "SELL":
                continue
            if node_dir in ("BOTH", brain_dir, sig_dir):
                return w
        return None

    def _check_second_brain_confirmation(self, direction: str) -> tuple[bool, str]:
        """Check if at least one proven WIN strategy in Second Brain supports direction."""
        top = self._best_win_strategy(direction)
        if top is None:
            return False, "SECOND_BRAIN_NO_WIN_MATCH"
        exp_txt = f"{float(top.ExpectancyR):.2f}R" if top.ExpectancyR is not None else "WIN"
        return True, f"SECOND_BRAIN_CONFIRMED ({top.Title[:45]} · {exp_txt})"

    @staticmethod
    def _indicators_from_row(row: Any) -> dict[str, Any] | None:
        """Exact technical snapshot from a feature row (M15 indicator cols)."""
        if row is None:
            return None
        snapshot: dict[str, Any] = {}
        for col in (
            "ema_9",
            "ema_21",
            "ema_50",
            "rsi_14",
            "atr_14",
            "trend_dir",
            "ema_21_50_diff_atr",
            "ema50_dist_atr",
            "momentum_14_atr",
            "adx_14",
            "bollinger_pct_b",
        ):
            try:
                value = row[col] if col in row else None
            except Exception:
                value = None
            if value is None:
                snapshot[col] = None
                continue
            try:
                fvalue = float(value)
            except (TypeError, ValueError):
                snapshot[col] = None
                continue
            if fvalue != fvalue:  # NaN
                snapshot[col] = None
            elif col == "trend_dir":
                snapshot[col] = int(fvalue)
            else:
                snapshot[col] = round(fvalue, 4)
        return snapshot if any(v is not None for v in snapshot.values()) else None

    def _build_current_scenario(
        self,
        pred: Any,
        model_version: str,
        indicators: dict[str, Any] | None = None,
        htf: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Structured scenario of the setup being evaluated, for brain recall.

        Mirrors the ``scenario`` saved on harvested winning trades so past
        and current setups can be scored against each other.
        """
        scenario: dict[str, Any] = {
            "direction": pred.final_signal,
            "model_version": model_version,
            "timeframe": "M15",
            "session": session_of_utc(pred.decision_time_utc),
            "hour_utc": pred.decision_time_utc.hour,
            "spread_points": pred.spread_points,
            "buy_probability": float(pred.buy_probability),
            "sell_probability": float(pred.sell_probability),
            "hold_probability": float(pred.hold_probability),
            "reference_price": float(pred.reference_price),
            "candle_open_time_utc": str(pred.candle_open_time_utc),
            "indicators": indicators,
            "htf": htf,
        }
        try:
            from app.services.news.bias import NewsBiasService

            snap = NewsBiasService(db=self.db).get_current_bias(
                as_of_utc=pred.decision_time_utc
            )
            scenario["news"] = {
                "bias": str(snap.get("bias") or "NEUTRAL"),
                "score": float(snap.get("score") or 0.0),
                "confidence": float(snap.get("confidence") or 0.0),
                "mode": str(snap.get("mode") or "QUIET"),
                "aligned_pillars": int(snap.get("aligned_pillars") or 0),
                "total_active_pillars": int(snap.get("total_active_pillars") or 0),
                "reasons": list(snap.get("reasons") or [])[:5],
            }
        except Exception:
            scenario["news"] = None
        scenario["fingerprint"] = scenario_fingerprint(scenario)
        return scenario

    def _scenario_from_stored_signal(self, signal: TradingSignal) -> dict[str, Any]:
        """Rebuild the exact scenario of an already-stored signal row.

        Used by execution-time brain rechecks: everything comes from the
        persisted signal (probabilities, spread, timeframe, times), with
        the news snapshot reconstructed as of the signal's prediction
        time. Indicators are not stored on the signal row, so they stay
        None here — scoring handles that gracefully.
        """
        tf = signal.DecisionTimeframe or "M15"
        tf_minutes = 15
        try:
            tf_minutes = int(str(tf).rstrip("MmHh")) or 15
            if str(tf).upper().endswith("H"):
                tf_minutes *= 60
        except (TypeError, ValueError):
            tf_minutes = 15
        decision_time = signal.CandleOpenTimeUTC + timedelta(minutes=tf_minutes)
        scenario: dict[str, Any] = {
            "direction": signal.FinalSignal,
            "model_version": signal.ModelVersion,
            "timeframe": tf,
            "session": session_of_utc(decision_time),
            "hour_utc": decision_time.hour,
            "spread_points": signal.SpreadPoints,
            "buy_probability": float(signal.BuyProbability),
            "sell_probability": float(signal.SellProbability),
            "hold_probability": float(signal.HoldProbability),
            "reference_price": float(signal.ReferencePrice),
            "candle_open_time_utc": str(signal.CandleOpenTimeUTC),
            "prediction_time_utc": str(signal.PredictionTimeUTC),
            "indicators": None,
            "signal_id": signal.SignalID,
        }
        try:
            from app.services.news.bias import NewsBiasService

            snap = NewsBiasService(db=self.db).get_current_bias(
                as_of_utc=signal.PredictionTimeUTC or decision_time
            )
            scenario["news"] = {
                "bias": str(snap.get("bias") or "NEUTRAL"),
                "score": float(snap.get("score") or 0.0),
                "confidence": float(snap.get("confidence") or 0.0),
                "mode": str(snap.get("mode") or "QUIET"),
                "aligned_pillars": int(snap.get("aligned_pillars") or 0),
                "total_active_pillars": int(snap.get("total_active_pillars") or 0),
                "reasons": list(snap.get("reasons") or [])[:5],
            }
        except Exception:
            scenario["news"] = None
        # HTF trend context as of decision time (same summary the brain
        # probe uses at signal time), so execution recheck sees H1/H4/D1.
        scenario["htf"] = htf_trend_summary_db(self.db, signal.SymbolID, decision_time)
        scenario["fingerprint"] = scenario_fingerprint(scenario)
        return scenario

    def _recall_similar_wins(
        self, scenario: dict[str, Any], min_score: int = 50
    ) -> dict[str, Any]:
        """Recall past winning trades with a similar scenario (advisory)."""
        try:
            return BrainService(db=self.db).find_similar_wins(scenario, min_score=min_score)
        except Exception as exc:
            logger.warning("Second Brain scenario recall failed: %s", exc)
            return {
                "found": False,
                "match_count": 0,
                "avg_expectancy_r": None,
                "best_match": None,
                "matches": [],
                "error": str(exc),
            }

    def _brain_only_decision(
        self,
        base_scenario: dict[str, Any],
        candles_by_tf: dict[str, Any] | None = None,
        mtf_df: Any | None = None,
        decision_time: datetime | None = None,
    ) -> tuple[str | None, str, dict[str, Any]]:
        """Decide BUY/SELL/HOLD from Second Brain memory alone (no AI vote).

        1. Context recall + execution plan: probe both directions with the
           current scenario in two tiers — strong matches (score >= 60,
           e.g. demo wins with full scenarios) and weak matches (score
           >= 50: direction + session + timeframe, the ceiling for older
           backtest wins), symmetrically for BUY and SELL; each side's
           effective recall is its strong match if any, else its weak one.
           Both directions are then scored as a plan (tier, best score,
           avg R, best WIN-strategy expectancy); directions fighting the
           HTF trend majority are eliminated first (no fighting —
           confluence would block them anyway), and the highest-scoring
           survivor is the plan. If every candidate fights the HTF trend,
           the plan is HOLD (no fit). The loser and its rejection reason
           are recorded in the note.
        2. Aggregate fallback (older stored wins carry direction only, so
           they can never reach a context score): per direction, average
           the evidence of past winning trades (R when stored, else the
           PnL parsed from the win title — backtest wins are stored in $).
           A direction needs >= ``BRAIN_ONLY_MIN_WINS`` evidence wins and
           must beat the opposite average by >= ``BRAIN_ONLY_MIN_EDGE``
           relative, otherwise HOLD (no trustworthy brain edge).
        """
        def _probe_at(min_score: int) -> dict[str, dict[str, Any]]:
            tier: dict[str, dict[str, Any]] = {}
            for direction in ("BUY", "SELL"):
                scenario = dict(base_scenario)
                scenario["direction"] = direction
                scenario["fingerprint"] = scenario_fingerprint(scenario)
                tier[direction] = self._recall_similar_wins(scenario, min_score=min_score)
            return tier

        # Probe both tiers per direction: the effective recall for a side is
        # its strong (>=60) match if any, else its weak (>=50) match. This
        # lets the plan compare a strong-but-HTF-fighting context on one
        # side against a weak-but-aligned context on the other.
        probes_60 = _probe_at(60)
        probes_50 = _probe_at(50)
        probes: dict[str, dict[str, Any]] = {}
        tier_rank: dict[str, int] = {}
        for direction in ("BUY", "SELL"):
            if probes_60[direction].get("found"):
                probes[direction] = probes_60[direction]
                tier_rank[direction] = 2
            elif probes_50[direction].get("found"):
                probes[direction] = probes_50[direction]
                tier_rank[direction] = 1
            else:
                probes[direction] = probes_50[direction]
                tier_rank[direction] = 0

        def _probe_key(direction: str) -> tuple[int, float]:
            recall = probes[direction]
            best = recall.get("best_match") or {}
            avg = recall.get("avg_expectancy_r")
            return (int(best.get("score") or 0), float(avg) if avg is not None else 0.0)

        found = [
            d
            for d in ("BUY", "SELL")
            if probes[d].get("found") and probes[d].get("best_match")
        ]
        details: dict[str, Any] = {"context": probes}
        if found:
            # --- Execution plan: no fighting, best fit in this situation wins.
            htf_values = [
                int(v) for v in ((base_scenario.get("htf") or {}).values()) if v
            ]
            htf_majority = (
                1 if sum(htf_values) > 0 else (-1 if sum(htf_values) < 0 else 0)
            )

            def _htf_fights(side: str) -> bool:
                if htf_majority == 0:
                    return False
                want = 1 if side == "BUY" else -1
                return htf_majority == -want

            def _strat_exp(side: str) -> float | None:
                top = self._best_win_strategy(side)
                if top is None or top.ExpectancyR is None:
                    return None
                return float(top.ExpectancyR)

            # Extended knowledge checks (OTE, RSI divergence, ADX strength,
            # IPDA range, PO3 phase) — applied only when candles are
            # available; otherwise neutral (execution recheck path).
            ext_checks: dict[str, dict[str, int]] = {}
            if candles_by_tf is not None:
                if decision_time is None:
                    try:
                        decision_time = datetime.fromisoformat(
                            str(base_scenario.get("candle_open_time_utc")).replace(
                                "Z", "+00:00"
                            )
                        ).replace(tzinfo=None) + timedelta(minutes=15)
                    except (TypeError, ValueError):
                        decision_time = _utc_now()
                for side in ("BUY", "SELL"):
                    ext_checks[side] = evaluate_knowledge_checks(
                        side, candles_by_tf, mtf_df, htf_majority, decision_time
                    )
            ext_net = {
                side: sum(ext_checks.get(side, {}).values()) for side in ("BUY", "SELL")
            }

            def _plan_key(side: str) -> tuple[int, int, float, float, int]:
                score, avg = _probe_key(side)
                strat = _strat_exp(side)
                return (
                    tier_rank.get(side, 0),
                    score,
                    avg,
                    strat if strat is not None else float("-inf"),
                    ext_net.get(side, 0),
                )

            candidates = [d for d in found if not _htf_fights(d)]
            if not candidates:
                details["plan"] = {
                    "winner": None,
                    "reason": "all_context_matches_fight_htf",
                    "htf_majority": htf_majority,
                }
                return (
                    None,
                    f"BRAIN_ONLY_NO_FIT (all context matches fight HTF trend: {found})",
                    details,
                )
            ranked = sorted(candidates, key=_plan_key, reverse=True)
            if len(ranked) == 2 and _plan_key(ranked[0]) == _plan_key(ranked[1]):
                return None, "BRAIN_ONLY_AMBIGUOUS (context recall tied both directions)", details
            winner = ranked[0]
            loser = "SELL" if winner == "BUY" else "BUY"
            if loser not in found:
                loser_reason = "no_ctx"
            elif _htf_fights(loser):
                loser_reason = "htf_fight"
            elif _plan_key(loser)[:2] < _plan_key(winner)[:2]:
                loser_reason = "lower_score"
            elif _plan_key(loser)[4] < _plan_key(winner)[4]:
                loser_reason = "lower_knowledge_fit"
            else:
                loser_reason = "lower_avgR_or_strat"
            recall = probes[winner]
            best = recall["best_match"]
            avg_txt = (
                f"{float(recall['avg_expectancy_r']):+.2f}R"
                if recall.get("avg_expectancy_r") is not None
                else "n/a"
            )
            strat_exp = _strat_exp(winner)
            strat_txt = f"{strat_exp:+.2f}R" if strat_exp is not None else "n/a"
            tier_txt = 60 if tier_rank.get(winner, 0) >= 2 else 50
            details["plan"] = {
                "winner": winner,
                "loser": loser,
                "loser_reason": loser_reason,
                "htf_majority": htf_majority,
                "strategy_expectancy_r": {
                    side: _strat_exp(side) for side in ("BUY", "SELL")
                },
                "extended_knowledge": ext_checks,
                "knowledge_applied": [
                    "win-trade context recall (tier/score/avgR)",
                    "win-strategy expectancy",
                    "htf trend (H1/H4/D1)",
                    "knowledge checks: OTE/divergence/ADX/IPDA/PO3",
                    "knowledge checks: OB/breaker/supply-demand/rejection",
                    "knowledge checks: turtle-soup/displacement/inducement",
                    "knowledge checks: 2022-model sequence, unicorn overlap",
                    "breakeven stop management (+1R, monitor cycle)",
                ],
                "knowledge_not_applicable": [
                    "SMT divergence (needs correlated-pair feed)",
                    "scaling-in/out & pyramiding (single-bracket execution)",
                    "trailing beyond breakeven (TP fixed at 1.5R)",
                    "quarterly & macro-time exact windows (text-only)",
                ],
            }
            ext_txt = ""
            if ext_checks:
                w_ext = ext_checks.get(winner, {})
                ext_txt = (
                    f" EXT OTE{w_ext.get('OTE_ZONE', 0):+d} DIV{w_ext.get('RSI_DIVERGENCE', 0):+d}"
                    f" ADX{w_ext.get('ADX_STRENGTH', 0):+d} IPDA{w_ext.get('IPDA_RANGE', 0):+d}"
                    f" PO3{w_ext.get('PO3_PHASE', 0):+d}"
                    f" OB{w_ext.get('ORDER_BLOCK', 0):+d} BRK{w_ext.get('BREAKER', 0):+d}"
                    f" SD{w_ext.get('SUPPLY_DEMAND', 0):+d} REJ{w_ext.get('REJECTION', 0):+d}"
                    f" TS{w_ext.get('TURTLE_SOUP', 0):+d} DSP{w_ext.get('DISPLACEMENT', 0):+d}"
                    f" IND{w_ext.get('INDUCEMENT', 0):+d} M22{w_ext.get('MODEL_2022', 0):+d}"
                    f" UNI{w_ext.get('UNICORN', 0):+d}"
                )
            note = (
                f"BRAIN_ONLY_CTX {winner} (recall n={recall['match_count']} "
                f"best={str(best['title'])[:30]} ({best['score']}/100, avg {avg_txt}))"
                f" · BRAIN_PLAN {winner} (tier>={tier_txt} strat={strat_txt} "
                f"htf={'OK' if not _htf_fights(winner) else 'FIGHT'}"
                f" | {loser} rejected:{loser_reason}){ext_txt}"
            )
            return winner, note, details

        evidence: dict[str, list[float]] = {"BUY": [], "SELL": []}
        win_nodes = self.db.scalars(
            select(BrainNode).where(BrainNode.Status == "WIN", BrainNode.Kind == "TRADE")
        ).all()
        for node in win_nodes:
            direction = normalize_direction(_scenario_of_node(node).get("direction"))
            if direction not in evidence:
                continue
            value = _dec_or_none(node.ExpectancyR)
            if value is None:
                value = _dec_or_none(node.NetReturnR)
            if value is None:
                match = re.search(r"([+-])\$([\d.]+)", node.Title or "")
                if match:
                    value = float(match.group(2)) * (1.0 if match.group(1) == "+" else -1.0)
            if value is not None:
                evidence[direction].append(float(value))

        def _avg(direction: str) -> float | None:
            values = evidence[direction]
            return round(sum(values) / len(values), 4) if values else None

        aggregates = {
            d: {"n": len(evidence[d]), "avg": _avg(d)} for d in ("BUY", "SELL")
        }
        details["aggregate"] = aggregates
        summary = (
            f"BUY n={aggregates['BUY']['n']} avg={aggregates['BUY']['avg']} "
            f"vs SELL n={aggregates['SELL']['n']} avg={aggregates['SELL']['avg']}"
        )
        eligible = [
            d
            for d in ("BUY", "SELL")
            if aggregates[d]["n"] >= BRAIN_ONLY_MIN_WINS
            and aggregates[d]["avg"] is not None
            and aggregates[d]["avg"] > 0
        ]
        if len(eligible) == 2:
            winner = max(eligible, key=lambda d: float(aggregates[d]["avg"]))  # type: ignore[arg-type]
            loser = "SELL" if winner == "BUY" else "BUY"
            winner_avg = float(aggregates[winner]["avg"])  # type: ignore[arg-type]
            loser_avg = float(aggregates[loser]["avg"])  # type: ignore[arg-type]
            if winner_avg >= loser_avg * (1.0 + BRAIN_ONLY_MIN_EDGE):
                return winner, f"BRAIN_ONLY_AGG {winner} ({summary})", details
            return None, f"BRAIN_ONLY_AMBIGUOUS ({summary})", details
        if len(eligible) == 1:
            return eligible[0], f"BRAIN_ONLY_AGG {eligible[0]} ({summary})", details
        return None, f"BRAIN_ONLY_NO_MATCH ({summary})", details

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

        # Decider mode (single source of truth, also honoured at execution):
        #  AI_ONLY    - AI predictor alone decides (probabilities/thresholds).
        #  BRAIN_ONLY - Second Brain memory alone decides the direction;
        #               AI probabilities are still recorded on the signal
        #               for transparency but never vote on direction.
        #  BOTH       - AI decides, Second Brain WIN confirmation gates it.
        engine_mode = self.get_engine_mode()
        brain_note: str | None = None
        final_signal = pred.final_signal
        # Higher-timeframe context (H1/H4/D1 trend signs) feeds the brain
        # scenario in BRAIN_ONLY and BOTH recall, so every decider checks
        # the same M15 + HTF picture (AI already gets HTF via features).
        htf_summary = htf_trend_summary(candles_by_tf)
        if engine_mode == "BRAIN_ONLY":
            brain_dir, brain_note, _brain_details = self._brain_only_decision(
                self._build_current_scenario(
                    pred,
                    model_row.ModelVersion,
                    indicators=self._indicators_from_row(
                        mtf_df.iloc[-1] if not mtf_df.empty else None
                    ),
                    htf=htf_summary,
                ),
                candles_by_tf=candles_by_tf,
                mtf_df=mtf_df,
                decision_time=pred.decision_time_utc,
            )
            final_signal = brain_dir or "HOLD"
        elif pred.final_signal in ("BUY", "SELL") and engine_mode == "BOTH":
            brain_ok, brain_msg = self._check_second_brain_confirmation(pred.final_signal)
            if not brain_ok:
                blockers.append(brain_msg)
            else:
                brain_note = brain_msg
                # Scenario recall: has this setup won before? Advisory —
                # recorded on the signal, never blocks on its own (a new
                # scenario legitimately has no past win yet).
                recall = self._recall_similar_wins(
                    self._build_current_scenario(
                        pred,
                        model_row.ModelVersion,
                        indicators=self._indicators_from_row(
                            mtf_df.iloc[-1] if not mtf_df.empty else None
                        ),
                        htf=htf_summary,
                    )
                )
                if recall.get("found") and recall.get("best_match"):
                    best = recall["best_match"]
                    avg_txt = (
                        f"{float(recall['avg_expectancy_r']):+.2f}R"
                        if recall.get("avg_expectancy_r") is not None
                        else "n/a"
                    )
                    brain_note += (
                        f" · RECALL n={recall['match_count']} "
                        f"best={str(best['title'])[:30]} ({best['score']}/100, avg {avg_txt})"
                    )
                else:
                    brain_note += " · RECALL_NONE"

        # Exact-fit confluence gate (all modes): the fundamentals/SMC-ICT
        # checks must align with the decided direction — any core check
        # fighting, or too few aligned checks, blocks the entry instead of
        # force-fitting a trade. Verdict is always recorded on the signal.
        confluence_note: str | None = None
        if final_signal in ("BUY", "SELL") and self._confluence_gate_enabled():
            conf = evaluate_confluence(
                final_signal,
                candles_by_tf,
                mtf_df,
                self._current_news_bias(pred.decision_time_utc),
                pred.decision_time_utc,
            )
            confluence_note = conf.note
            if conf.verdict != "OK":
                blockers.append(conf.note)

        if final_signal == "HOLD":
            risk_eligible = False
            signal_status = "GENERATED"
            note_parts = list(blockers) + ([brain_note] if brain_note else [])
            note = "; ".join(note_parts) if note_parts else "HOLD_SIGNAL"
        else:
            risk_eligible = len(blockers) == 0
            signal_status = "GENERATED" if risk_eligible else "BLOCKED_INELIGIBLE"
            if blockers:
                note = "; ".join(blockers)
            else:
                eligible_parts = [
                    p for p in (brain_note, confluence_note) if p
                ]
                note = (
                    f"ELIGIBLE; {'; '.join(eligible_parts)}"
                    if eligible_parts
                    else "ELIGIBLE"
                )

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
            FinalSignal=final_signal,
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
