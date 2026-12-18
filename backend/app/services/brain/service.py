import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.ai import AIModel
from app.models.backtesting import BacktestRun, BacktestTrade
from app.models.brain import BrainLink, BrainNode
from app.models.demo_trading import DemoTrade
from app.models.market_data import TradingSymbol
from app.models.signals import TradingSignal

# The Second Brain stores ONLY proven winners as WIN. A strategy/technique
# must clear all three evidence bars before it is saved into the brain.
WIN_MIN_TRADES = 30
WIN_MIN_EXPECTANCY_R = 0.0
WIN_MIN_PROFIT_FACTOR = 1.0
MODEL_HARVEST_MIN_TRADES = 50
# Minimum scenario-similarity score (0-100) for a past winning trade to be
# recalled as "the same scenario" for a new setup. Direction alone (35 pts)
# is deliberately below this bar.
RECALL_MIN_SCORE = 50

CORE_HUB_TITLE = "GoldAI Core"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def htf_trend_summary(candles_by_tf: dict[str, Any] | None) -> dict[str, int] | None:
    """Higher-timeframe trend signs {H1/H4/D1: +1/-1} from EMA21-vs-EMA50.

    Used identically by AI-mode scenario building, BRAIN_ONLY probing,
    recall scoring and demo-win harvesting, so every decider checks the
    same M15 (base) + H1/H4/D1 context. Missing/short series are omitted
    (neutral), never fabricated.
    """
    if not candles_by_tf:
        return None
    out: dict[str, int] = {}
    for tf in ("H1", "H4", "D1"):
        df = candles_by_tf.get(tf)
        if df is None or len(df) < 55 or "close" not in getattr(df, "columns", []):
            continue
        try:
            import pandas as pd

            closes = df["close"].to_numpy(dtype=float)
            ema21 = float(pd.Series(closes).ewm(span=21, adjust=False).mean().iloc[-1])
            ema50 = float(pd.Series(closes).ewm(span=50, adjust=False).mean().iloc[-1])
        except Exception:
            continue
        if ema21 != ema50:
            out[tf] = 1 if ema21 > ema50 else -1
    return out or None


def htf_trend_summary_db(
    db: Session, symbol_id: int, cutoff: datetime | None
) -> dict[str, int] | None:
    """HTF trend summary from stored candles as of ``cutoff`` (or None)."""
    if cutoff is None:
        return None
    try:
        from app.services.analysis.service import AnalysisService

        analysis = AnalysisService(db=db)
        candles = {
            tf: analysis.load_candles_df(
                symbol_id=symbol_id, timeframe=tf, end_utc=cutoff, limit=80
            )
            for tf in ("H1", "H4", "D1")
        }
        return htf_trend_summary(candles)
    except Exception:
        return None


def _dec_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def compute_strength(
    expectancy_r: float | None,
    profit_factor: float | None,
    win_rate: float | None,
    trade_count: int | None,
) -> float:
    """Node glow/size strength in [0.1, 1.0] derived from evidence quality."""
    if expectancy_r is None and profit_factor is None and win_rate is None:
        return 0.5
    score = 0.45
    if expectancy_r is not None:
        score += max(-0.25, min(0.30, expectancy_r * 0.6))
    if profit_factor is not None:
        score += max(-0.15, min(0.20, (profit_factor - 1.0) * 0.15))
    if trade_count is not None:
        score += min(0.10, trade_count / 2000.0)
    return round(max(0.1, min(1.0, score)), 4)


def win_gate_errors(
    kind: str,
    status: str,
    trade_count: int | None,
    expectancy_r: float | None,
    profit_factor: float | None,
) -> list[str]:
    """Return reasons a node may not be marked WIN (empty = gate passed)."""
    if status != "WIN" or kind in ("CONCEPT", "SOURCE", "TRADE"):
        return []
    errors: list[str] = []
    if trade_count is None or trade_count < WIN_MIN_TRADES:
        errors.append(f"needs at least {WIN_MIN_TRADES} trades of evidence (has {trade_count})")
    if expectancy_r is None or expectancy_r <= WIN_MIN_EXPECTANCY_R:
        errors.append(f"needs expectancy > {WIN_MIN_EXPECTANCY_R}R (has {expectancy_r}R)")
    if profit_factor is None or profit_factor < WIN_MIN_PROFIT_FACTOR:
        errors.append(
            f"needs profit factor >= {WIN_MIN_PROFIT_FACTOR} (has {profit_factor})"
        )
    return errors


def _evidence_key(
    expectancy_r: float | None,
    profit_factor: float | None,
    trade_count: int | None,
    win_rate: float | None = None,
) -> tuple[float, float, float, int]:
    """Comparable evidence strength; higher tuple = more chance of winning."""
    strength = compute_strength(expectancy_r, profit_factor, win_rate, trade_count)
    return (
        round(strength, 4),
        float(expectancy_r) if expectancy_r is not None else -1e9,
        float(profit_factor) if profit_factor is not None else -1.0,
        int(trade_count or 0),
    )


def _is_stronger(new_stats: dict[str, Any], node: BrainNode) -> bool:
    """True only when incoming evidence beats what is already saved."""
    new_key = _evidence_key(
        new_stats.get("expectancy_r"),
        new_stats.get("profit_factor"),
        new_stats.get("trade_count"),
        new_stats.get("win_rate"),
    )
    old_key = _evidence_key(
        _dec_or_none(node.ExpectancyR),
        _dec_or_none(node.ProfitFactor),
        node.TradeCount,
        _dec_or_none(node.WinRate),
    )
    # Stored Strength was computed at save time; use it as the first element
    # for the incumbent so a re-harvest of identical evidence never replaces.
    old_key = (round(float(node.Strength), 4), old_key[1], old_key[2], old_key[3])
    return new_key > old_key


def normalize_direction(value: Any) -> str | None:
    """Normalize BUY/LONG -> 'BUY', SELL/SHORT -> 'SELL'; else None."""
    text = str(value or "").strip().upper()
    if text in ("BUY", "LONG"):
        return "BUY"
    if text in ("SELL", "SHORT"):
        return "SELL"
    return None


def session_of_utc(value: datetime | str | None) -> str | None:
    """Primary trading session for a UTC time (deterministic partition)."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    hour = value.hour
    if 0 <= hour < 7:
        return "Tokyo"
    if 7 <= hour < 13:
        return "London"
    if 13 <= hour < 21:
        return "NewYork"
    return "Sydney"


def _scenario_of_node(node: BrainNode) -> dict[str, Any]:
    """Best-effort structured scenario for a stored trade node.

    New harvests store ``scenario`` inside Notes JSON. Legacy demo-win nodes
    only carry ``news_memory`` + tags + free-text rules, so the scenario is
    reconstructed from those (direction from RulesText, news from Notes).
    """
    scenario: dict[str, Any] = {}
    try:
        parsed = json.loads(node.Notes or "{}")
    except (TypeError, ValueError):
        parsed = {}
    if isinstance(parsed, dict):
        if isinstance(parsed.get("scenario"), dict):
            scenario = dict(parsed["scenario"])
        elif parsed.get("type") == "news_memory":
            scenario = {
                "news": {
                    "bias": parsed.get("bias"),
                    "score": parsed.get("score"),
                    "confidence": parsed.get("confidence"),
                    "mode": parsed.get("mode"),
                    "aligned_pillars": parsed.get("aligned_pillars"),
                    "total_active_pillars": parsed.get("total_active_pillars"),
                    "reasons": parsed.get("reasons") or [],
                }
            }
    if not scenario.get("direction"):
        rules = node.RulesText or ""
        match = re.search(r"direction\s+(BUY|SELL|LONG|SHORT)", rules, re.IGNORECASE) or re.search(
            r"\b(BUY|SELL)\s+[\d.]+\s*->", rules
        )
        if match:
            scenario["direction"] = match.group(1).upper()
        elif node.Direction not in (None, "BOTH"):
            scenario["direction"] = node.Direction
    if not scenario.get("model_version"):
        match = re.search(r"from model\s+([^\s:]+)", node.RulesText or "")
        if match:
            scenario["model_version"] = match.group(1)
    if not scenario.get("timeframe") and node.Timeframe:
        scenario["timeframe"] = node.Timeframe
    if not scenario.get("timeframe") and node.SourceType == "BACKTEST":
        # All GoldAI backtests decide on M15 bars (build_multi_timeframe_
        # features is M15-indexed); run configs carry no timeframe key, so
        # older harvested nodes have none stored. Without this fallback
        # backtest wins can never reach the context-recall score bar
        # (direction 35 + session 10 + timeframe 5 = 50) in EITHER
        # direction — symmetric for BUY and SELL.
        scenario["timeframe"] = "M15"
    if not scenario.get("session") and node.Session:
        scenario["session"] = node.Session
    if not scenario.get("session"):
        # Backtest win rules carry the trade window, e.g.
        # "BUY 4767.28 -> 4779.05 ... (2026-04-10T14:45:00 to ...)".
        stamp = re.search(r"(\d{4}-\d{2}-\d{2})T(\d{2}):", node.RulesText or "")
        if stamp:
            scenario["session"] = session_of_utc(f"{stamp.group(1)}T{stamp.group(2)}:00:00")
    try:
        tags = json.loads(node.TagsJSON or "[]")
        scenario.setdefault("tags", tags if isinstance(tags, list) else [])
    except (TypeError, ValueError):
        scenario.setdefault("tags", [])
    return scenario


def scenario_fingerprint(scenario: dict[str, Any]) -> str:
    """Stable fingerprint of a scenario's exact core identity.

    Covers direction, timeframe, session, model and the news snapshot
    (bias/mode/pillars) — prices and indicators deliberately excluded, so
    the same scenario at a different price level still fingerprints equal.
    """
    news = scenario.get("news") or {}
    core = {
        "direction": normalize_direction(scenario.get("direction")),
        "timeframe": scenario.get("timeframe"),
        "session": scenario.get("session"),
        "model_version": scenario.get("model_version"),
        "news_bias": str(news.get("bias") or "").upper() or None,
        "news_mode": news.get("mode"),
        "aligned_pillars": news.get("aligned_pillars"),
        "total_active_pillars": news.get("total_active_pillars"),
    }
    canonical = json.dumps(core, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha1(canonical.encode()).hexdigest()[:16]


def score_scenario_match(current: dict[str, Any], stored: dict[str, Any]) -> int | None:
    """Similarity 0-100 of a current setup vs a stored winning scenario.

    Returns None when directions conflict (opposite past win is never a
    match), and 100 immediately when both fingerprints are present and
    equal (exact same core scenario). Weights: direction 35, news bias 20,
    news mode 10, pillars proximity 10, session 10, model 10, timeframe 5,
    plus up to 10 indicator agreement (trend direction / RSI proximity)
    and up to 9 higher-timeframe (H1/H4/D1) trend agreement, capped at 100.
    """
    cur_dir = normalize_direction(current.get("direction"))
    sto_dir = normalize_direction(stored.get("direction"))
    if cur_dir and sto_dir and cur_dir != sto_dir:
        return None
    cur_fp = current.get("fingerprint") or scenario_fingerprint(current)
    sto_fp = stored.get("fingerprint")
    if sto_fp and cur_fp and cur_fp == sto_fp and cur_dir and cur_dir == sto_dir:
        return 100
    score = 35 if cur_dir and cur_dir == sto_dir else 0

    cur_news = current.get("news") or {}
    sto_news = stored.get("news") or {}
    cur_bias = str(cur_news.get("bias") or "").upper()
    sto_bias = str(sto_news.get("bias") or "").upper()
    if cur_bias in ("BUY", "SELL") and cur_bias == sto_bias:
        score += 20
    if cur_news.get("mode") and cur_news.get("mode") == sto_news.get("mode"):
        score += 10
    cur_pillars = cur_news.get("aligned_pillars")
    sto_pillars = sto_news.get("aligned_pillars")
    if cur_pillars is not None and sto_pillars is not None:
        try:
            if abs(int(cur_pillars) - int(sto_pillars)) <= 1:
                score += 10
        except (TypeError, ValueError):
            pass
    if current.get("session") and current.get("session") == stored.get("session"):
        score += 10
    if current.get("model_version") and current.get("model_version") == stored.get(
        "model_version"
    ):
        score += 10
    if current.get("timeframe") and current.get("timeframe") == stored.get("timeframe"):
        score += 5

    cur_ind = current.get("indicators") or {}
    sto_ind = stored.get("indicators") or {}
    if cur_ind and sto_ind:
        # Trend direction agreeing with the trade direction.
        cur_trend = cur_ind.get("trend_dir")
        sto_trend = sto_ind.get("trend_dir")
        if cur_trend is not None and sto_trend is not None and cur_trend == sto_trend:
            score += 5
        cur_rsi = cur_ind.get("rsi_14")
        sto_rsi = sto_ind.get("rsi_14")
        if cur_rsi is not None and sto_rsi is not None:
            try:
                if abs(float(cur_rsi) - float(sto_rsi)) <= 10:
                    score += 3
            except (TypeError, ValueError):
                pass
        cur_ema_diff = cur_ind.get("ema_21_50_diff_atr")
        sto_ema_diff = sto_ind.get("ema_21_50_diff_atr")
        if cur_ema_diff is not None and sto_ema_diff is not None:
            try:
                if (float(cur_ema_diff) > 0) == (float(sto_ema_diff) > 0):
                    score += 2
            except (TypeError, ValueError):
                pass
    # Higher-timeframe trend agreement (H1/H4/D1 EMA21-vs-EMA50 signs):
    # +3 per timeframe both scenarios share, capped by the 100 ceiling.
    # Stored scenarios without HTF data (older harvests) stay neutral.
    cur_htf = current.get("htf") or {}
    sto_htf = stored.get("htf") or {}
    for tf in ("H1", "H4", "D1"):
        cur_sign, sto_sign = cur_htf.get(tf), sto_htf.get(tf)
        if cur_sign and sto_sign and int(cur_sign) == int(sto_sign):
            score += 3
    return min(score, 100)


class BrainService:
    """Second Brain knowledge-graph service: wins-only persistence + harvest."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # -- node CRUD ---------------------------------------------------------
    def _get_node(self, node_id: int) -> BrainNode:
        node = self.db.get(BrainNode, node_id)
        if node is None:
            raise LookupError(f"BrainNode {node_id} not found.")
        return node

    def create_node(self, payload: dict[str, Any]) -> BrainNode:
        kind = str(payload.get("kind") or "TECHNIQUE")
        status = str(payload.get("status") or "CANDIDATE")
        if kind in ("CONCEPT", "SOURCE"):
            status = "ACTIVE"
        title = str(payload["title"]).strip()

        # Unlimited growth, zero duplicates: re-saving the same strategy
        # replaces the saved node ONLY when the new evidence is stronger
        # (more chance of winning); otherwise the saved node is kept as-is.
        existing = self.db.scalar(select(BrainNode).where(BrainNode.Title == title))
        if existing is not None:
            incoming = {
                "expectancy_r": payload.get("expectancy_r"),
                "profit_factor": payload.get("profit_factor"),
                "trade_count": payload.get("trade_count"),
                "win_rate": payload.get("win_rate"),
            }
            if not _is_stronger(incoming, existing):
                return existing
            errors = win_gate_errors(
                kind,
                status,
                payload.get("trade_count"),
                payload.get("expectancy_r"),
                payload.get("profit_factor"),
            )
            if errors:
                raise ValueError(
                    "Only proven winners can be saved as WIN: " + "; ".join(errors) + "."
                )
            attr_map = {
                "direction": "Direction",
                "timeframe": "Timeframe",
                "session": "Session",
                "rules_text": "RulesText",
                "source_type": "SourceType",
                "source_ref": "SourceRef",
                "notes": "Notes",
                "trade_count": "TradeCount",
                "win_rate": "WinRate",
                "expectancy_r": "ExpectancyR",
                "profit_factor": "ProfitFactor",
                "net_return_r": "NetReturnR",
            }
            for key, attr in attr_map.items():
                if payload.get(key) is not None:
                    setattr(existing, attr, payload[key])
            if payload.get("tags") is not None:
                existing.TagsJSON = json.dumps(list(payload["tags"]))
            existing.Kind = kind
            existing.Status = status
            existing.Strength = compute_strength(
                payload.get("expectancy_r"),
                payload.get("profit_factor"),
                payload.get("win_rate"),
                payload.get("trade_count"),
            )
            existing.UpdatedAtUTC = _utc_now()
            self.db.commit()
            self.db.refresh(existing)
            return existing

        errors = win_gate_errors(
            kind,
            status,
            payload.get("trade_count"),
            payload.get("expectancy_r"),
            payload.get("profit_factor"),
        )
        if errors:
            raise ValueError(
                "Only proven winners can be saved as WIN: " + "; ".join(errors) + "."
            )

        strength = payload.get("strength")
        if strength is None:
            strength = compute_strength(
                payload.get("expectancy_r"),
                payload.get("profit_factor"),
                payload.get("win_rate"),
                payload.get("trade_count"),
            )
        node = BrainNode(
            Title=title,
            Kind=kind,
            Status=status,
            Direction=str(payload.get("direction") or "BOTH"),
            Timeframe=payload.get("timeframe"),
            Session=payload.get("session"),
            RulesText=payload.get("rules_text"),
            TagsJSON=json.dumps(list(payload.get("tags") or [])),
            SourceType=str(payload.get("source_type") or "MANUAL"),
            SourceRef=payload.get("source_ref"),
            TradeCount=payload.get("trade_count"),
            WinRate=payload.get("win_rate"),
            ExpectancyR=payload.get("expectancy_r"),
            ProfitFactor=payload.get("profit_factor"),
            NetReturnR=payload.get("net_return_r"),
            Strength=float(strength),
            PosX=payload.get("pos_x"),
            PosY=payload.get("pos_y"),
            Notes=payload.get("notes"),
        )
        self.db.add(node)
        self.db.commit()
        self.db.refresh(node)
        return node

    def update_node(self, node_id: int, payload: dict[str, Any]) -> BrainNode:
        node = self._get_node(node_id)
        cleaned = {k: v for k, v in payload.items() if v is not None}
        if "tags" in cleaned:
            cleaned["tags_json"] = json.dumps(list(cleaned.pop("tags")))
        if "title" in cleaned:
            title = str(cleaned["title"]).strip()
            clash = self.db.scalar(
                select(BrainNode).where(
                    BrainNode.Title == title, BrainNode.BrainNodeID != node_id
                )
            )
            if clash is not None:
                raise ValueError(f"A brain node titled '{title}' already exists.")
            cleaned["title"] = title

        merged_kind = str(cleaned.get("kind") or node.Kind)
        merged_status = str(cleaned.get("status") or node.Status)
        if merged_kind in ("CONCEPT", "SOURCE"):
            merged_status = "ACTIVE"
        errors = win_gate_errors(
            merged_kind,
            merged_status,
            cleaned.get("trade_count", node.TradeCount),
            cleaned.get("expectancy_r", _dec_or_none(node.ExpectancyR)),
            cleaned.get("profit_factor", _dec_or_none(node.ProfitFactor)),
        )
        if errors:
            raise ValueError(
                "Only proven winners can be saved as WIN: " + "; ".join(errors) + "."
            )

        field_map = {
            "title": "Title",
            "kind": "Kind",
            "direction": "Direction",
            "timeframe": "Timeframe",
            "session": "Session",
            "rules_text": "RulesText",
            "tags_json": "TagsJSON",
            "source_type": "SourceType",
            "source_ref": "SourceRef",
            "trade_count": "TradeCount",
            "win_rate": "WinRate",
            "expectancy_r": "ExpectancyR",
            "profit_factor": "ProfitFactor",
            "net_return_r": "NetReturnR",
            "strength": "Strength",
            "pos_x": "PosX",
            "pos_y": "PosY",
            "notes": "Notes",
        }
        for key, attr in field_map.items():
            if key in cleaned:
                setattr(node, attr, cleaned[key])
        node.Status = merged_status
        if "strength" not in cleaned and any(
            k in cleaned for k in ("expectancy_r", "profit_factor", "win_rate", "trade_count")
        ):
            node.Strength = compute_strength(
                _dec_or_none(node.ExpectancyR),
                _dec_or_none(node.ProfitFactor),
                _dec_or_none(node.WinRate),
                node.TradeCount,
            )
        node.UpdatedAtUTC = _utc_now()
        self.db.commit()
        self.db.refresh(node)
        return node

    def delete_node(self, node_id: int) -> None:
        node = self._get_node(node_id)
        self.db.execute(
            delete(BrainLink).where(
                (BrainLink.SourceNodeID == node_id) | (BrainLink.TargetNodeID == node_id)
            )
        )
        self.db.delete(node)
        self.db.commit()

    def set_position(self, node_id: int, pos_x: float, pos_y: float) -> BrainNode:
        node = self._get_node(node_id)
        node.PosX = float(pos_x)
        node.PosY = float(pos_y)
        node.UpdatedAtUTC = _utc_now()
        self.db.commit()
        self.db.refresh(node)
        return node

    # -- links -------------------------------------------------------------
    def create_link(
        self, source_node_id: int, target_node_id: int, relation: str, weight: float
    ) -> BrainLink:
        if source_node_id == target_node_id:
            raise ValueError("A brain node cannot link to itself.")
        self._get_node(source_node_id)
        self._get_node(target_node_id)
        existing = self.db.scalar(
            select(BrainLink).where(
                BrainLink.SourceNodeID == source_node_id,
                BrainLink.TargetNodeID == target_node_id,
                BrainLink.Relation == relation,
            )
        )
        if existing is not None:
            raise ValueError("This link already exists in the brain.")
        link = BrainLink(
            SourceNodeID=source_node_id,
            TargetNodeID=target_node_id,
            Relation=relation.upper().replace(" ", "_"),
            Weight=float(weight),
        )
        self.db.add(link)
        self.db.commit()
        self.db.refresh(link)
        return link

    def delete_link(self, link_id: int) -> None:
        link = self.db.get(BrainLink, link_id)
        if link is None:
            raise LookupError(f"BrainLink {link_id} not found.")
        self.db.delete(link)
        self.db.commit()

    # -- graph -------------------------------------------------------------
    def get_graph(self) -> dict[str, Any]:
        nodes = list(self.db.scalars(select(BrainNode).order_by(BrainNode.BrainNodeID)).all())
        links = list(self.db.scalars(select(BrainLink).order_by(BrainLink.BrainLinkID)).all())
        wins = [n for n in nodes if n.Status == "WIN" and n.Kind != "TRADE"]
        # Storage estimate: UTF-8 text payload + rough fixed-column/index
        # overhead per row (180B/node, 80B/link). Indicative, not page-exact.
        def _text_bytes(value: Any) -> int:
            return len(str(value).encode("utf-8")) if value else 0

        node_bytes = sum(
            180
            + _text_bytes(n.Title)
            + _text_bytes(n.RulesText)
            + _text_bytes(n.TagsJSON)
            + _text_bytes(n.SourceRef)
            + _text_bytes(n.Notes)
            for n in nodes
        )
        link_bytes = sum(80 + _text_bytes(link.Relation) for link in links)
        stats = {
            "node_count": len(nodes),
            "link_count": len(links),
            "storage_bytes_estimate": node_bytes + link_bytes,
            "avg_node_bytes_estimate": round(node_bytes / len(nodes)) if nodes else 0,
            "win_count": len(wins),
            "candidate_count": len([n for n in nodes if n.Status == "CANDIDATE"]),
            "winning_trade_count": len(
                [n for n in nodes if n.Kind == "TRADE" and n.Status == "WIN"]
            ),
            "best_expectancy_r": max(
                (_dec_or_none(n.ExpectancyR) or float("-inf") for n in wins),
                default=None,
            ),
        }
        if stats["best_expectancy_r"] is not None and stats["best_expectancy_r"] == float(
            "-inf"
        ):
            stats["best_expectancy_r"] = None
        return {"nodes": nodes, "links": links, "stats": stats}

    def _indicator_snapshot(
        self, symbol_id: int, timeframe: str, cutoff: datetime | None
    ) -> dict[str, Any] | None:
        """Exact M15 technical context as of ``cutoff`` (past candles only).

        Reconstructed point-in-time from stored candles up to the entry
        candle, so the saved scenario describes the market exactly as it
        looked at entry — never future candles. Returns None on any
        problem (harvest must never fail because of this detail).
        """
        if cutoff is None:
            return None
        try:
            import pandas as pd

            from ai.features.indicators import add_technical_indicators
            from app.services.analysis.service import AnalysisService

            df = AnalysisService(db=self.db).load_candles_df(
                symbol_id=symbol_id,
                timeframe=timeframe or "M15",
                end_utc=cutoff,
                limit=200,
            )
            if df is None or df.empty or len(df) < 50:
                return None
            last = add_technical_indicators(df).iloc[-1]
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
                if col not in last.index:
                    continue
                value = last[col]
                if value is None or (isinstance(value, float) and pd.isna(value)):
                    snapshot[col] = None
                elif col == "trend_dir":
                    snapshot[col] = int(value)
                else:
                    snapshot[col] = round(float(value), 4)
            snapshot["candle_close"] = float(last["close"])
            snapshot["as_of_utc"] = str(df.iloc[-1]["open_time_utc"])
            return snapshot
        except Exception:
            return None

    # -- scenario recall: "last time this scenario appeared, it won" ----
    def find_similar_wins(
        self,
        current_scenario: dict[str, Any],
        *,
        limit: int = 5,
        min_score: int = RECALL_MIN_SCORE,
    ) -> dict[str, Any]:
        """Recall past winning trades whose scenario resembles the current one.

        Scores every stored WIN trade node with :func:`score_scenario_match`
        and returns those at/above ``min_score``, best first, plus the
        average expectancy-R of the matches. Advisory only — callers decide
        whether/how to gate on the result.
        """
        matches: list[dict[str, Any]] = []
        trade_nodes = self.db.scalars(
            select(BrainNode).where(BrainNode.Status == "WIN", BrainNode.Kind == "TRADE")
        ).all()
        for node in trade_nodes:
            stored = _scenario_of_node(node)
            score = score_scenario_match(current_scenario, stored)
            if score is None or score < min_score:
                continue
            expectancy = _dec_or_none(node.ExpectancyR)
            if expectancy is None:
                expectancy = _dec_or_none(node.NetReturnR)
            matches.append(
                {
                    "brain_node_id": node.BrainNodeID,
                    "title": node.Title,
                    "source_ref": node.SourceRef,
                    "score": score,
                    "expectancy_r": expectancy,
                    "net_return_r": _dec_or_none(node.NetReturnR),
                    "direction": normalize_direction(stored.get("direction")),
                    "scenario": stored,
                }
            )
        matches.sort(
            key=lambda m: (-m["score"], -(m["expectancy_r"] or float("-inf")), m["title"])
        )
        scored_rs = [m["expectancy_r"] for m in matches if m["expectancy_r"] is not None]
        avg_r = round(sum(scored_rs) / len(scored_rs), 4) if scored_rs else None
        return {
            "found": len(matches) > 0,
            "match_count": len(matches),
            "min_score": min_score,
            "avg_expectancy_r": avg_r,
            "best_match": matches[0] if matches else None,
            "matches": matches[:limit],
        }

    # -- harvest proven winners from existing system evidence --------------
    def _find_by_source(self, source_type: str, source_ref: str) -> BrainNode | None:
        return self.db.scalar(
            select(BrainNode).where(
                BrainNode.SourceType == source_type,
                BrainNode.SourceRef == source_ref,
            )
        )

    def _ensure_node(
        self,
        *,
        title: str,
        kind: str,
        status: str,
        source_type: str,
        source_ref: str,
        stats: dict[str, Any],
        rules_text: str,
        node_cache: dict[tuple[str, str], BrainNode] | None = None,
        tags: list[str] | None = None,
        notes: str | None = None,
    ) -> tuple[BrainNode, str]:
        """Create a node, or replace an existing one ONLY if stronger.

        Returns ``(node, outcome)`` where outcome is ``"created"``,
        ``"updated"`` (incoming evidence beat the saved evidence), or
        ``"skipped_weaker"`` (same strategy already saved with equal/better
        evidence — the saved version is kept untouched).
        """
        key = (source_type, source_ref)
        if node_cache is not None:
            node = node_cache.get(key)
        else:
            node = self._find_by_source(source_type, source_ref)
        if node is None:
            node = BrainNode(
                Title=title,
                Kind=kind,
                Status=status,
                Direction="BOTH",
                RulesText=rules_text,
                TagsJSON=json.dumps(
                    tags if tags is not None else [source_type.lower(), "harvested"]
                ),
                SourceType=source_type,
                SourceRef=source_ref,
                Notes=notes,
                Strength=compute_strength(
                    stats.get("expectancy_r"),
                    stats.get("profit_factor"),
                    stats.get("win_rate"),
                    stats.get("trade_count"),
                ),
            )
            self.db.add(node)
            if node_cache is not None:
                node_cache[key] = node
            outcome = "created"
        elif _is_stronger(stats, node):
            node.Status = status
            if tags is not None:
                node.TagsJSON = json.dumps(tags)
            if notes is not None:
                node.Notes = notes
            outcome = "updated"
        else:
            return node, "skipped_weaker"
        node.TradeCount = stats.get("trade_count")
        node.WinRate = stats.get("win_rate")
        node.ExpectancyR = stats.get("expectancy_r")
        node.ProfitFactor = stats.get("profit_factor")
        node.NetReturnR = stats.get("net_return_r")
        node.RulesText = rules_text
        node.Strength = compute_strength(
            stats.get("expectancy_r"),
            stats.get("profit_factor"),
            stats.get("win_rate"),
            stats.get("trade_count"),
        )
        node.UpdatedAtUTC = _utc_now()
        if node_cache is None or node.BrainNodeID is None:
            self.db.flush()
        return node, outcome

    def _ensure_link(
        self,
        source_id: int,
        target_id: int,
        relation: str,
        link_cache: set[tuple[int, int, str]] | None = None,
    ) -> bool:
        key = (source_id, target_id, relation)
        if link_cache is not None:
            if key in link_cache:
                return False
        else:
            existing = self.db.scalar(
                select(BrainLink).where(
                    BrainLink.SourceNodeID == source_id,
                    BrainLink.TargetNodeID == target_id,
                    BrainLink.Relation == relation,
                )
            )
            if existing is not None:
                return False
        self.db.add(
            BrainLink(
                SourceNodeID=source_id, TargetNodeID=target_id, Relation=relation, Weight=1.0
            )
        )
        if link_cache is not None:
            link_cache.add(key)
        return True

    def harvest_wins(self) -> dict[str, Any]:
        """Import proven winners (models, backtests, winning trades) — unlimited.

        New winners are always added. Re-harvesting the same strategy only
        replaces the saved node when the new evidence is stronger (more
        chance of winning); equal/weaker evidence is counted as
        ``skipped_weaker`` and the saved version is kept untouched.
        """
        created_nodes = 0
        updated_nodes = 0
        skipped_weaker = 0
        created_links = 0
        winning_trades_created = 0
        details: list[dict[str, Any]] = []

        # Preload existing nodes and links once to avoid N+1 queries during harvest.
        node_cache: dict[tuple[str, str], BrainNode] = {
            (n.SourceType, n.SourceRef): n
            for n in self.db.scalars(select(BrainNode)).all()
            if n.SourceRef is not None
        }
        link_cache: set[tuple[int, int, str]] = {
            (row[0], row[1], row[2])
            for row in self.db.execute(
                select(BrainLink.SourceNodeID, BrainLink.TargetNodeID, BrainLink.Relation)
            ).all()
        }

        def tally(outcome: str) -> None:
            nonlocal created_nodes, updated_nodes, skipped_weaker
            if outcome == "created":
                created_nodes += 1
            elif outcome == "updated":
                updated_nodes += 1
            else:
                skipped_weaker += 1

        core, core_outcome = self._ensure_node(
            title=CORE_HUB_TITLE,
            kind="CONCEPT",
            status="ACTIVE",
            source_type="MANUAL",
            source_ref="goldai-core",
            stats={},
            rules_text="Central hub of the GoldAI Second Brain (XAU/USD M15).",
            node_cache=node_cache,
        )
        tally(core_outcome)

        models = list(self.db.scalars(select(AIModel)).all())
        for model in models:
            try:
                metrics = json.loads(model.MetricsJSON or "{}")
            except (TypeError, ValueError):
                continue
            thr = metrics.get("test_thresholded") or metrics.get("validation_thresholded") or {}
            expectancy = _dec_or_none(thr.get("expectancy_r"))
            pf = _dec_or_none(thr.get("profit_factor"))
            trades = thr.get("trade_count")
            if (
                expectancy is None
                or expectancy <= 0
                or pf is None
                or pf < 1.0
                or not isinstance(trades, int)
                or trades < MODEL_HARVEST_MIN_TRADES
            ):
                continue
            rules = (
                f"Trained model {model.ModelVersion} ({model.ModelType}/{model.FeatureScope}). "
                f"Validation/test thresholded expectancy {expectancy}R over {trades} trades, "
                f"profit factor {pf}. Learned by the triple-barrier classifier; "
                "see Training page for full metrics."
            )
            node, outcome = self._ensure_node(
                title=f"AI Model {model.ModelVersion}",
                kind="STRATEGY",
                status="WIN",
                source_type="MODEL",
                source_ref=model.ModelVersion,
                stats={
                    "trade_count": trades,
                    "win_rate": _dec_or_none(thr.get("win_rate")),
                    "expectancy_r": expectancy,
                    "profit_factor": pf,
                    "net_return_r": _dec_or_none(thr.get("net_return_r")),
                },
                rules_text=rules,
                node_cache=node_cache,
            )
            tally(outcome)
            if self._ensure_link(node.BrainNodeID, core.BrainNodeID, "TRADES_IN", link_cache):
                created_links += 1
            source_node, source_outcome = self._ensure_node(
                title=f"Evidence: {model.ModelVersion}",
                kind="SOURCE",
                status="ACTIVE",
                source_type="MODEL",
                source_ref=f"evidence-model-{model.ModelVersion}",
                stats={
                    "trade_count": trades,
                    "expectancy_r": expectancy,
                    "profit_factor": pf,
                },
                rules_text=f"Training evidence for model {model.ModelVersion}.",
                node_cache=node_cache,
            )
            tally(source_outcome)
            if self._ensure_link(
                node.BrainNodeID, source_node.BrainNodeID, "EVIDENCE_FROM", link_cache
            ):
                created_links += 1
            details.append(
                {
                    "source": "MODEL",
                    "ref": model.ModelVersion,
                    "created": outcome == "created",
                    "outcome": outcome,
                }
            )

        all_runs = list(self.db.scalars(select(BacktestRun)).all())
        runs_by_id: dict[int, BacktestRun] = {r.RunID: r for r in all_runs}
        runs = [r for r in all_runs if r.Status == "COMPLETED"]
        for run in runs:
            try:
                metrics = json.loads(run.MetricsJSON or "{}")
                config = json.loads(run.ConfigJSON or "{}")
            except (TypeError, ValueError):
                continue
            trades = metrics.get("trade_count")
            expectancy_money = _dec_or_none(metrics.get("expectancy"))
            pf = _dec_or_none(metrics.get("profit_factor"))
            if (
                expectancy_money is None
                or expectancy_money <= 0
                or pf is None
                or pf <= 1.0
                or not isinstance(trades, int)
                or trades < WIN_MIN_TRADES
            ):
                continue
            risk_per_trade = float(run.InitialBalance) * float(
                config.get("risk_per_trade_pct") or 0.0025
            )
            expectancy_r = round(expectancy_money / risk_per_trade, 4) if risk_per_trade else None
            if expectancy_r is None or expectancy_r <= 0:
                continue
            ref = f"backtest-{run.RunID}"
            rules = (
                f"Backtest run #{run.RunID} ({run.StrategyName}) finished profitable: "
                f"net return {metrics.get('net_return_pct')}%, profit factor {pf} over "
                f"{trades} trades. Expectancy in R derived from per-trade expectancy "
                "divided by initial risk budget."
            )
            node, outcome = self._ensure_node(
                title=f"Backtest #{run.RunID} {run.StrategyName}",
                kind="STRATEGY",
                status="WIN",
                source_type="BACKTEST",
                source_ref=ref,
                stats={
                    "trade_count": trades,
                    "win_rate": _dec_or_none(metrics.get("win_rate")),
                    "expectancy_r": expectancy_r,
                    "profit_factor": pf,
                    "net_return_r": None,
                },
                rules_text=rules,
                node_cache=node_cache,
            )
            tally(outcome)
            if self._ensure_link(node.BrainNodeID, core.BrainNodeID, "TRADES_IN", link_cache):
                created_links += 1
            details.append(
                {
                    "source": "BACKTEST",
                    "ref": ref,
                    "created": outcome == "created",
                    "outcome": outcome,
                }
            )

        # --- Winning demo trades: one satellite neuron per winning trade ---
        demo_closed = list(
            self.db.scalars(
                select(DemoTrade).where(
                    DemoTrade.ExecutionStatus == "CLOSED",
                    DemoTrade.RealizedPnL.is_not(None),
                )
            ).all()
        )
        demo_by_model: dict[str, list[DemoTrade]] = {}
        for trade in demo_closed:
            demo_by_model.setdefault(trade.ModelVersion or "unknown-model", []).append(trade)

        def _demo_trade_r(trade: DemoTrade) -> float | None:
            pnl = _dec_or_none(trade.RealizedPnL)
            if pnl is None:
                return None
            lots = _dec_or_none(trade.FilledLotSize) or _dec_or_none(trade.RequestedLotSize)
            entry = _dec_or_none(trade.RequestedPrice)
            stop = _dec_or_none(trade.StopLossPrice)
            if lots and entry and stop:
                risk_amt = abs(entry - stop) * lots * 100.0
                if risk_amt > 0:
                    return round(pnl / risk_amt, 4)
            return None

        for model_version, trades in demo_by_model.items():
            rs = [r for t in trades if (r := _demo_trade_r(t)) is not None]
            wins_r = [r for r in rs if r > 0]
            losses_r = [r for r in rs if r < 0]
            agg_expectancy = round(float(sum(rs) / len(rs)), 4) if rs else None
            agg_pf = (
                round(sum(wins_r) / abs(sum(losses_r)), 4)
                if wins_r and losses_r and sum(losses_r) != 0
                else None
            )
            agg_status = (
                "WIN"
                if win_gate_errors(
                    "STRATEGY", "WIN", len(trades), agg_expectancy, agg_pf
                )
                == []
                else "CANDIDATE"
            )
            hub, hub_outcome = self._ensure_node(
                title=f"Demo Model {model_version}",
                kind="STRATEGY",
                status=agg_status,
                source_type="FORWARD",
                source_ref=f"demo-model-{model_version}",
                stats={
                    "trade_count": len(trades),
                    "win_rate": round(len(wins_r) / len(rs), 4) if rs else None,
                    "expectancy_r": agg_expectancy,
                    "profit_factor": agg_pf,
                    "net_return_r": round(float(sum(rs)), 4) if rs else None,
                },
                rules_text=(
                    f"Forward demo performance of model {model_version}: "
                    f"{len(wins_r)} winning of {len(trades)} closed trades."
                ),
                node_cache=node_cache,
            )
            tally(hub_outcome)
            if self._ensure_link(hub.BrainNodeID, core.BrainNodeID, "TRADES_IN", link_cache):
                created_links += 1
            for trade in trades:
                pnl = _dec_or_none(trade.RealizedPnL)
                if pnl is None or pnl <= 0:
                    continue
                news_snap: dict[str, Any] | None = None
                try:
                    from app.services.news.bias import NewsBiasService

                    trade_time = trade.OpenedAtUTC or trade.CreatedAtUTC
                    news_snap = NewsBiasService(db=self.db).get_current_bias(
                        as_of_utc=trade_time, lookback_hours=72
                    )
                except Exception:
                    news_snap = None

                trade_tags = ["forward", "harvested", "win-trade"]
                trade_notes: str | None = None
                rules_lines = [
                    f"Winning demo trade #{trade.DemoTradeID} from model {model_version}: "
                    f"direction {trade.Direction}, realized PnL ${pnl:.2f}."
                ]
                news_theme_title: str | None = None
                news_theme_ref: str | None = None
                news_aligned = False

                if news_snap is not None:
                    n_bias = str(news_snap.get("bias") or "NEUTRAL")
                    n_score = float(news_snap.get("score") or 0.0)
                    n_conf = float(news_snap.get("confidence") or 0.0)
                    n_mode = str(news_snap.get("mode") or "QUIET")
                    n_reasons = list(news_snap.get("reasons") or [])
                    aligned_p = int(news_snap.get("aligned_pillars") or 0)
                    total_p = int(news_snap.get("total_active_pillars") or 0)

                    trade_tags.extend(["news", f"news-{n_bias.lower()}", n_mode.lower()])
                    if n_bias in ("BUY", "SELL"):
                        news_aligned = trade.Direction.upper() == n_bias
                        trade_tags.append("aligned" if news_aligned else "conflicting")

                    reasons_lower = " ".join(n_reasons).lower()
                    for kw in ("fomc", "cpi", "nfp", "pce", "ppi", "tariff", "fed"):
                        if kw in reasons_lower:
                            trade_tags.append(kw)

                    mode_labels = {
                        "PRE_EVENT_CAUTION": "News: Pre-Event Caution",
                        "POST_EVENT_SURPRISE": "News: Post-Event Surprise",
                        "HEADLINE_DRIVEN": "News: Headline Driven",
                        "QUIET": "News: Quiet Market",
                    }
                    news_theme_title = mode_labels.get(n_mode, "News: Quiet Market")
                    news_theme_ref = f"news-theme-{n_mode.lower()}"

                    rules_lines.append(
                        f"News at entry: {n_bias} (score {n_score:+.2f}, conf "
                        f"{int(n_conf * 100)}%, mode {n_mode}, pillars {aligned_p}/{total_p})."
                    )
                    if n_reasons:
                        rules_lines.append("Drivers: " + " | ".join(n_reasons[:3]))

                    trade_notes = json.dumps(
                        {
                            "type": "news_memory",
                            "as_of_utc": str(news_snap.get("as_of_utc")),
                            "bias": n_bias,
                            "score": n_score,
                            "confidence": n_conf,
                            "mode": n_mode,
                            "aligned_pillars": aligned_p,
                            "total_active_pillars": total_p,
                            "reasons": n_reasons[:5],
                            "next_high_impact_event": (
                                {
                                    "title": news_snap["next_high_impact_event"]["title"],
                                    "event_time_utc": str(
                                        news_snap["next_high_impact_event"]["event_time_utc"]
                                    ),
                                    "minutes_until": news_snap["next_high_impact_event"][
                                        "minutes_until"
                                    ],
                                }
                                if news_snap.get("next_high_impact_event")
                                else None
                            ),
                        }
                    )

                # Structured entry scenario so a future setup can be matched
                # against this win ("same scenario as last time").
                entry_time = trade.OpenedAtUTC or trade.CreatedAtUTC
                entry_signal = (
                    self.db.get(TradingSignal, trade.SignalID)
                    if trade.SignalID is not None
                    else None
                )
                symbol_row = self.db.get(TradingSymbol, trade.SymbolID)
                scenario_tf = (
                    entry_signal.DecisionTimeframe if entry_signal else "M15"
                )
                entry_price = _dec_or_none(trade.ExecutedPrice) or _dec_or_none(
                    trade.RequestedPrice
                )
                sl_price = _dec_or_none(trade.StopLossPrice)
                tp_price = _dec_or_none(trade.TakeProfitPrice)
                lot_size = _dec_or_none(trade.FilledLotSize) or _dec_or_none(
                    trade.RequestedLotSize
                )
                sl_distance = (
                    round(abs(entry_price - sl_price), 5)
                    if entry_price is not None and sl_price is not None
                    else None
                )
                tp_distance = (
                    round(abs(tp_price - entry_price), 5)
                    if entry_price is not None and tp_price is not None
                    else None
                )
                hold_minutes = None
                if entry_time is not None and trade.ClosedAtUTC is not None:
                    hold_minutes = round(
                        (trade.ClosedAtUTC - entry_time).total_seconds() / 60.0, 2
                    )
                scenario: dict[str, Any] = {
                    "direction": (trade.Direction or "").upper(),
                    "symbol": symbol_row.SymbolName if symbol_row else None,
                    "symbol_id": trade.SymbolID,
                    "model_version": trade.ModelVersion or model_version,
                    "timeframe": scenario_tf,
                    "session": session_of_utc(entry_time),
                    "hour_utc": entry_time.hour if entry_time else None,
                    "opened_at_utc": str(entry_time) if entry_time else None,
                    "closed_at_utc": str(trade.ClosedAtUTC)
                    if trade.ClosedAtUTC
                    else None,
                    "hold_minutes": hold_minutes,
                    "entry_price": entry_price,
                    "close_price": _dec_or_none(trade.ClosePrice),
                    "stop_loss_price": sl_price,
                    "take_profit_price": tp_price,
                    "sl_distance": sl_distance,
                    "tp_distance": tp_distance,
                    "risk_reward_ratio": round(tp_distance / sl_distance, 4)
                    if sl_distance and tp_distance is not None
                    else None,
                    "risk_amount": round(sl_distance * lot_size * 100.0, 4)
                    if sl_distance is not None and lot_size is not None
                    else None,
                    "lot_size": lot_size,
                    "realized_pnl": pnl,
                    "realized_r": _demo_trade_r(trade),
                    "spread_points": entry_signal.SpreadPoints if entry_signal else None,
                    "buy_probability": _dec_or_none(entry_signal.BuyProbability)
                    if entry_signal
                    else None,
                    "sell_probability": _dec_or_none(entry_signal.SellProbability)
                    if entry_signal
                    else None,
                    "hold_probability": _dec_or_none(entry_signal.HoldProbability)
                    if entry_signal
                    else None,
                    "reference_price": _dec_or_none(entry_signal.ReferencePrice)
                    if entry_signal
                    else None,
                    "signal_candle_open_utc": str(entry_signal.CandleOpenTimeUTC)
                    if entry_signal
                    else None,
                    "signal_risk_eligible": entry_signal.RiskEligible
                    if entry_signal
                    else None,
                    "signal_eligibility_note": entry_signal.EligibilityNote
                    if entry_signal
                    else None,
                    "indicators": self._indicator_snapshot(
                        trade.SymbolID,
                        scenario_tf,
                        entry_signal.CandleOpenTimeUTC if entry_signal else entry_time,
                    ),
                    "htf": htf_trend_summary_db(self.db, trade.SymbolID, entry_time),
                    "signal_id": trade.SignalID,
                    "demo_trade_id": trade.DemoTradeID,
                    "tags": sorted(set(trade_tags)),
                }
                if news_snap is not None:
                    scenario["news"] = {
                        "bias": str(news_snap.get("bias") or "NEUTRAL"),
                        "score": float(news_snap.get("score") or 0.0),
                        "confidence": float(news_snap.get("confidence") or 0.0),
                        "mode": str(news_snap.get("mode") or "QUIET"),
                        "aligned_pillars": int(news_snap.get("aligned_pillars") or 0),
                        "total_active_pillars": int(
                            news_snap.get("total_active_pillars") or 0
                        ),
                        "reasons": list(news_snap.get("reasons") or [])[:5],
                    }
                scenario["fingerprint"] = scenario_fingerprint(scenario)
                _news = scenario.get("news") or {}
                _ind = scenario.get("indicators") or {}
                _ap = _news.get("aligned_pillars", 0)
                _tp = _news.get("total_active_pillars", 0)
                scenario["exact_text"] = (
                    f"{scenario['direction']} {scenario.get('symbol') or 'XAUUSD'} "
                    f"{scenario_tf} {scenario.get('session') or '?'} "
                    f"{entry_time.strftime('%H:%M') if entry_time else '?'}UTC "
                    f"model={scenario['model_version']} entry={entry_price} "
                    f"SLdist={sl_distance} TPdist={tp_distance} "
                    f"RR={scenario.get('risk_reward_ratio')} lot={lot_size} "
                    f"spread={scenario.get('spread_points')} "
                    f"P(B/S/H)={scenario.get('buy_probability')}/"
                    f"{scenario.get('sell_probability')}/{scenario.get('hold_probability')} "
                    f"news={_news.get('bias', 'NEUTRAL')}/{_news.get('mode', 'QUIET')} "
                    f"pillars={_ap}/{_tp} "
                    f"RSI={_ind.get('rsi_14')} ATR={_ind.get('atr_14')} "
                    f"trend={_ind.get('trend_dir')} hold={hold_minutes}min "
                    f"R={scenario.get('realized_r')} fp={scenario['fingerprint']}"
                )
                rules_lines.append(f"Exact scenario: {scenario['exact_text']}")
                if trade_notes is not None:
                    try:
                        notes_payload = json.loads(trade_notes)
                        notes_payload["scenario"] = scenario
                        trade_notes = json.dumps(notes_payload)
                    except (TypeError, ValueError):
                        trade_notes = json.dumps(
                            {"type": "scenario_memory", "scenario": scenario}
                        )
                else:
                    trade_notes = json.dumps(
                        {"type": "scenario_memory", "scenario": scenario}
                    )

                trade_node, trade_outcome = self._ensure_node(
                    title=(
                        f"Win trade · Demo · {trade.DemoTradeID} · "
                        f"+${pnl:.2f}"
                    ),
                    kind="TRADE",
                    status="WIN",
                    source_type="FORWARD",
                    source_ref=f"demo-trade-{trade.DemoTradeID}",
                    stats={
                        "trade_count": 1,
                        "win_rate": 1.0,
                        "expectancy_r": _demo_trade_r(trade),
                        "profit_factor": None,
                        "net_return_r": _demo_trade_r(trade),
                    },
                    rules_text="\n".join(rules_lines),
                    node_cache=node_cache,
                    tags=sorted(set(trade_tags)),
                    notes=trade_notes,
                )
                tally(trade_outcome)
                if trade_outcome == "created":
                    winning_trades_created += 1
                if self._ensure_link(
                    trade_node.BrainNodeID, hub.BrainNodeID, "WIN_TRADE_OF", link_cache
                ):
                    created_links += 1

                if news_theme_title and news_theme_ref:
                    theme_node, theme_outcome = self._ensure_node(
                        title=news_theme_title,
                        kind="CONCEPT",
                        status="ACTIVE",
                        source_type="MANUAL",
                        source_ref=news_theme_ref,
                        stats={},
                        rules_text=f"Reusable news context hub: {news_theme_title}.",
                        node_cache=node_cache,
                    )
                    tally(theme_outcome)
                    if self._ensure_link(
                        theme_node.BrainNodeID, core.BrainNodeID, "TRADES_IN", link_cache
                    ):
                        created_links += 1
                    if self._ensure_link(
                        trade_node.BrainNodeID, theme_node.BrainNodeID, "DURING_NEWS", link_cache
                    ):
                        created_links += 1
                    if news_aligned and self._ensure_link(
                        trade_node.BrainNodeID, theme_node.BrainNodeID, "CONFIRMS", link_cache
                    ):
                        created_links += 1

        # --- Winning backtest trades: deduped satellites around run hubs ---
        bt_wins_query = (
            select(BacktestTrade)
            .where(BacktestTrade.NetPnL > 0)
            .order_by(BacktestTrade.RunID.asc(), BacktestTrade.TradeID.asc())
        )
        seen_signatures: set[str] = set()
        run_hub_cache: dict[int, BrainNode] = {}
        for bt in self.db.scalars(bt_wins_query).all():
            signature_src = (
                f"{bt.EntryTimeUTC.isoformat()}|{bt.ExitTimeUTC.isoformat()}|"
                f"{bt.Direction}|{bt.EntryPrice}|{bt.ExitPrice}"
            )
            signature = hashlib.sha1(signature_src.encode()).hexdigest()[:16]
            if signature in seen_signatures:
                continue
            seen_signatures.add(signature)

            hub = run_hub_cache.get(bt.RunID)
            if hub is None:
                hub = node_cache.get(("BACKTEST", f"backtest-{bt.RunID}"))
                if hub is None:
                    run_row = runs_by_id.get(bt.RunID)
                    run_name = run_row.StrategyName if run_row else "unknown"
                    hub, hub_outcome = self._ensure_node(
                        title=f"Backtest #{bt.RunID} {run_name}",
                        kind="STRATEGY",
                        status="CANDIDATE",
                        source_type="BACKTEST",
                        source_ref=f"backtest-{bt.RunID}",
                        stats={},
                        rules_text=(
                            f"Backtest run #{bt.RunID} ({run_name}): hub for its "
                            "winning trades (run overall did not pass the WIN gate)."
                        ),
                        node_cache=node_cache,
                    )
                    tally(hub_outcome)
                    if self._ensure_link(
                        hub.BrainNodeID, core.BrainNodeID, "TRADES_IN", link_cache
                    ):
                        created_links += 1
                run_hub_cache[bt.RunID] = hub

            pnl = _dec_or_none(bt.NetPnL) or 0.0
            bt_run = runs_by_id.get(bt.RunID)
            bt_symbol = (
                self.db.get(TradingSymbol, bt_run.SymbolID) if bt_run else None
            )
            bt_timeframe: Any = "M15"  # GoldAI backtests decide on M15 bars
            if bt_run is not None:
                try:
                    bt_timeframe = json.loads(bt_run.ConfigJSON or "{}").get("timeframe") or "M15"
                except (TypeError, ValueError):
                    bt_timeframe = "M15"
            bt_entry = _dec_or_none(bt.EntryPrice)
            bt_sl = _dec_or_none(bt.StopLossPrice)
            bt_tp = _dec_or_none(bt.TakeProfitPrice)
            bt_sl_dist = (
                round(abs(bt_entry - bt_sl), 5)
                if bt_entry is not None and bt_sl is not None
                else None
            )
            bt_tp_dist = (
                round(abs(bt_tp - bt_entry), 5)
                if bt_entry is not None and bt_tp is not None
                else None
            )
            bt_scenario: dict[str, Any] = {
                "direction": (bt.Direction or "").upper(),
                "symbol": bt_symbol.SymbolName if bt_symbol else None,
                "symbol_id": bt_run.SymbolID if bt_run else None,
                "strategy_name": bt_run.StrategyName if bt_run else None,
                "model_version": bt_run.StrategyName if bt_run else None,
                "timeframe": bt_timeframe,
                "session": session_of_utc(bt.EntryTimeUTC),
                "hour_utc": bt.EntryTimeUTC.hour if bt.EntryTimeUTC else None,
                "entry_time_utc": str(bt.EntryTimeUTC),
                "signal_time_utc": str(bt.SignalTimeUTC),
                "exit_time_utc": str(bt.ExitTimeUTC),
                "hold_minutes": round(
                    (bt.ExitTimeUTC - bt.EntryTimeUTC).total_seconds() / 60.0, 2
                )
                if bt.EntryTimeUTC and bt.ExitTimeUTC
                else None,
                "entry_price": bt_entry,
                "exit_price": _dec_or_none(bt.ExitPrice),
                "stop_loss_price": bt_sl,
                "take_profit_price": bt_tp,
                "sl_distance": bt_sl_dist,
                "tp_distance": bt_tp_dist,
                "risk_reward_ratio": round(bt_tp_dist / bt_sl_dist, 4)
                if bt_sl_dist and bt_tp_dist is not None
                else None,
                "lot_size": _dec_or_none(bt.LotSize),
                "exit_reason": bt.ExitReason,
                "gross_pnl": _dec_or_none(bt.GrossPnL),
                "spread_cost": _dec_or_none(bt.SpreadCost),
                "slippage_cost": _dec_or_none(bt.SlippageCost),
                "commission_cost": _dec_or_none(bt.CommissionCost),
                "net_pnl": pnl,
                "realized_pnl": pnl,
                "run_id": bt.RunID,
                "tags": ["backtest", "win-trade"],
            }
            bt_scenario["fingerprint"] = scenario_fingerprint(bt_scenario)
            bt_scenario["exact_text"] = (
                f"{bt_scenario['direction']} {bt_scenario.get('symbol') or 'XAUUSD'} "
                f"{bt_timeframe or '?'} {bt_scenario.get('session') or '?'} "
                f"{bt.EntryTimeUTC.strftime('%H:%M') if bt.EntryTimeUTC else '?'}UTC "
                f"strategy={bt_scenario.get('strategy_name')} entry={bt_entry} "
                f"exit={bt_scenario['exit_price']} SLdist={bt_sl_dist} "
                f"TPdist={bt_tp_dist} RR={bt_scenario.get('risk_reward_ratio')} "
                f"lot={bt_scenario.get('lot_size')} exit={bt.ExitReason} "
                f"hold={bt_scenario.get('hold_minutes')}min PnL={pnl:.2f} "
                f"fp={bt_scenario['fingerprint']}"
            )
            bt_notes = json.dumps({"type": "scenario_memory", "scenario": bt_scenario})
            trade_node, trade_outcome = self._ensure_node(
                title=(
                    f"Win trade · Backtest #{bt.RunID} · "
                    f"{bt.EntryTimeUTC.strftime('%Y-%m-%d %H:%M')} · +${pnl:.2f} · {signature[:6]}"
                ),
                kind="TRADE",
                status="WIN",
                source_type="BACKTEST",
                source_ref=f"btwin-{signature}",
                stats={
                    "trade_count": 1,
                    "win_rate": 1.0,
                    "expectancy_r": None,
                    "profit_factor": None,
                    "net_return_r": None,
                },
                rules_text=(
                    f"Winning backtest trade from run #{bt.RunID}: "
                    f"{bt.Direction} {float(bt.EntryPrice):.2f} -> "
                    f"{float(bt.ExitPrice):.2f}, net PnL ${pnl:.2f} "
                    f"({bt.EntryTimeUTC.isoformat()} to {bt.ExitTimeUTC.isoformat()}).\n"
                    f"Exact scenario: {bt_scenario['exact_text']}"
                ),
                node_cache=node_cache,
                notes=bt_notes,
            )
            tally(trade_outcome)
            if trade_outcome == "created":
                winning_trades_created += 1
            if self._ensure_link(
                trade_node.BrainNodeID, hub.BrainNodeID, "WIN_TRADE_OF", link_cache
            ):
                created_links += 1

        self.db.commit()
        return {
            "created_nodes": created_nodes,
            "updated_nodes": updated_nodes,
            "created_links": created_links,
            "details": details,
            "skipped_weaker": skipped_weaker,
            "winning_trades_created": winning_trades_created,
        }
