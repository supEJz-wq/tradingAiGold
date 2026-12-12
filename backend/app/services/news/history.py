"""Phase 1.5: 10-year historical macro/news backfill & post-event XAU/USD reaction study.

Uses free, no-key public endpoints:
- FRED graph CSV (`fred.stlouisfed.org/graph/fredgraph.csv?id=...`)
- Existing CFTC Disaggregated Gold COT (`app.services.external_data.cot`)
- Existing `NewsEvents` + `MarketCandles` in `GoldAI_DB`

Strictly obeys no-lookahead: all event reactions are measured strictly at
timestamps >= `EventTimeUTC`.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.market_data import MarketCandle, TradingSymbol
from app.models.news import NewsEvent
from app.services.brain.service import CORE_HUB_TITLE, BrainService, win_gate_errors
from app.services.external_data.cot import build_cot_series, save_cot_series
from app.services.news.calendar_loader import compute_event_key
from app.services.news.scoring import score_macro_surprise

logger = logging.getLogger(__name__)

FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}&cosd={start_date}"
DEFAULT_EXTERNAL_DIR = Path(__file__).resolve().parents[4] / "storage" / "external"
USER_AGENT = "GoldAI-NewsHistory/1.0 (+local-research)"

# Macro release series converted into historical NewsEvents (actual vs previous).
FRED_MACRO_EVENTS: dict[str, dict[str, str]] = {
    "CPIAUCSL": {"title": "US CPI (FRED Monthly)", "impact": "HIGH", "mode": "pct_change"},
    "PCEPILFE": {"title": "US Core PCE (FRED Monthly)", "impact": "HIGH", "mode": "pct_change"},
    "PAYEMS": {"title": "US Nonfarm Payrolls (FRED Monthly)", "impact": "HIGH", "mode": "diff"},
    "UNRATE": {"title": "US Unemployment Rate (FRED Monthly)", "impact": "HIGH", "mode": "level"},
    "ICSA": {
        "title": "US Initial Jobless Claims (FRED Weekly)",
        "impact": "MEDIUM",
        "mode": "level",
    },
}

# Cross-asset daily confirmation series stored to CSV for study/analysis.
FRED_CROSS_ASSET: dict[str, str] = {
    "DFII10": "US 10Y Real Yield",
    "DGS10": "US 10Y Treasury Yield",
    "DTWEXBGS": "Broad USD Index",
}


@dataclass(frozen=True)
class FredObservation:
    obs_date: datetime
    value: float


def parse_fred_csv(csv_text: str) -> list[FredObservation]:
    """Parse FRED `fredgraph.csv` output, skipping missing '.' rows."""
    rows: list[FredObservation] = []
    reader = csv.reader(io.StringIO(csv_text))
    header = next(reader, None)
    if not header or len(header) < 2:
        return rows
    for row in reader:
        if len(row) < 2:
            continue
        raw_date, raw_val = row[0].strip(), row[1].strip()
        if not raw_date or raw_val in ("", "."):
            continue
        try:
            dt = datetime.strptime(raw_date, "%Y-%m-%d")
            val = float(raw_val)
        except ValueError:
            continue
        rows.append(FredObservation(obs_date=dt, value=val))
    return rows


def fetch_fred_series_csv(
    series_id: str,
    start_date: str = "2016-01-01",
    timeout_seconds: float = 15.0,
) -> list[FredObservation]:
    url = FRED_CSV_URL.format(series_id=series_id, start_date=start_date)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    return parse_fred_csv(text)


def build_macro_events_from_fred(
    series_id: str, observations: list[FredObservation]
) -> list[dict[str, Any]]:
    """Convert ordered FRED observations into historical macro event dicts."""
    spec = FRED_MACRO_EVENTS.get(series_id)
    if not spec or len(observations) < 2:
        return []

    ordered = sorted(observations, key=lambda o: o.obs_date)
    events: list[dict[str, Any]] = []
    prev_metric: float | None = None

    for idx in range(1, len(ordered)):
        prev_obs = ordered[idx - 1]
        cur_obs = ordered[idx]
        if spec["mode"] == "pct_change":
            if prev_obs.value == 0:
                continue
            metric = round(((cur_obs.value - prev_obs.value) / abs(prev_obs.value)) * 100.0, 4)
        elif spec["mode"] == "diff":
            metric = round(cur_obs.value - prev_obs.value, 4)
        else:
            metric = round(cur_obs.value, 4)

        if prev_metric is None:
            prev_metric = metric
            continue

        # Conservative publication timestamp: 13:30 UTC on observation date
        # (monthly macro series are published after month-end, so add 14 days for monthly).
        lag_days = 5 if series_id == "ICSA" else 14
        event_time = cur_obs.obs_date + timedelta(days=lag_days, hours=13, minutes=30)
        surprise, bias = score_macro_surprise(
            spec["title"], actual=metric, forecast=None, previous=prev_metric
        )
        events.append(
            {
                "event_key": compute_event_key(f"fred_{series_id}", event_time, spec["title"]),
                "event_time_utc": event_time,
                "currency": "USD",
                "title": spec["title"],
                "impact": spec["impact"],
                "actual": metric,
                "previous": prev_metric,
                "forecast": None,
                "surprise_score": surprise,
                "bias": bias,
                "source": "fred_csv",
            }
        )
        prev_metric = metric

    return events


def compute_event_reactions(
    events: list[NewsEvent],
    candles_df: pd.DataFrame,
) -> list[dict[str, Any]]:
    """Compute post-event XAU/USD returns at +1h, +4h, +24h strictly after EventTimeUTC."""
    if candles_df.empty or not events:
        return []

    df = candles_df.sort_values("open_time_utc").reset_index(drop=True)
    times = df["open_time_utc"].to_numpy()
    closes = df["close"].to_numpy(dtype=float)

    reactions: list[dict[str, Any]] = []
    for ev in events:
        ev_ts = pd.Timestamp(ev.EventTimeUTC).to_datetime64()
        idx = int(times.searchsorted(ev_ts, side="left"))
        if idx >= len(times):
            continue
        # Require a bar within 24h of the event so distant gaps aren't mismatched.
        bar_ts = pd.Timestamp(times[idx]).to_pydatetime()
        if (bar_ts - ev.EventTimeUTC).total_seconds() > 86400:
            continue

        entry_price = closes[idx]
        if entry_price <= 0:
            continue

        def _ret_after(hours: int) -> float | None:
            target = pd.Timestamp(ev.EventTimeUTC + timedelta(hours=hours)).to_datetime64()
            j = int(times.searchsorted(target, side="left"))
            if j >= len(times):
                return None
            after_ts = pd.Timestamp(times[j]).to_pydatetime()
            if (after_ts - (ev.EventTimeUTC + timedelta(hours=hours))).total_seconds() > 86400:
                return None
            return round(((closes[j] - entry_price) / entry_price) * 100.0, 4)

        ret_1h = _ret_after(1)
        ret_4h = _ret_after(4)
        ret_24h = _ret_after(24)
        if ret_4h is None and ret_24h is None:
            continue

        ref_ret = ret_4h if ret_4h is not None else ret_24h
        hit: bool | None = None
        if ev.Bias == "BUY" and ref_ret is not None:
            hit = bool(ref_ret > 0)
        elif ev.Bias == "SELL" and ref_ret is not None:
            hit = bool(ref_ret < 0)

        reactions.append(
            {
                "news_event_id": ev.NewsEventID,
                "title": ev.Title,
                "event_time_utc": ev.EventTimeUTC,
                "bias": ev.Bias,
                "surprise_score": ev.SurpriseScore,
                "ret_1h_pct": ret_1h,
                "ret_4h_pct": ret_4h,
                "ret_24h_pct": ret_24h,
                "aligned_hit": hit,
            }
        )
    return reactions


class NewsHistoryService:
    """10-year historical macro backfill & post-event XAU/USD reaction study."""

    def __init__(self, db: Session, external_dir: Path | None = None) -> None:
        self.db = db
        self.external_dir = external_dir or DEFAULT_EXTERNAL_DIR

    def backfill_10y(
        self,
        years: int = 10,
        fetch_fred: bool = True,
        fetch_cot: bool = True,
        timeout_seconds: float = 15.0,
    ) -> dict[str, Any]:
        """Backfill up to 10 years of FRED macro events, cross-asset CSVs, and CFTC COT."""
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        start_year = now_utc.year - years
        start_date = f"{start_year}-01-01"

        existing_keys: set[str] = {
            row[0] for row in self.db.execute(select(NewsEvent.EventKey)).all()
        }
        events_created = 0
        events_skipped = 0
        sources: list[dict[str, Any]] = []

        if fetch_fred:
            macro_dir = self.external_dir / "macro"
            macro_dir.mkdir(parents=True, exist_ok=True)

            for series_id in list(FRED_MACRO_EVENTS) + list(FRED_CROSS_ASSET):
                try:
                    obs = fetch_fred_series_csv(
                        series_id, start_date=start_date, timeout_seconds=timeout_seconds
                    )
                    # Save raw series CSV for offline inspection/features.
                    csv_out = macro_dir / f"fred_{series_id}.csv"
                    with csv_out.open("w", encoding="utf-8", newline="") as handle:
                        writer = csv.writer(handle)
                        writer.writerow(["date", "value"])
                        for item in obs:
                            writer.writerow([item.obs_date.strftime("%Y-%m-%d"), item.value])

                    created_here = 0
                    skipped_here = 0
                    if series_id in FRED_MACRO_EVENTS:
                        ev_dicts = build_macro_events_from_fred(series_id, obs)
                        for ev in ev_dicts:
                            if ev["event_key"] in existing_keys:
                                skipped_here += 1
                                continue
                            existing_keys.add(ev["event_key"])
                            self.db.add(
                                NewsEvent(
                                    EventKey=ev["event_key"],
                                    EventTimeUTC=ev["event_time_utc"],
                                    Currency=ev["currency"],
                                    Title=ev["title"],
                                    Impact=ev["impact"],
                                    Forecast=ev["forecast"],
                                    Previous=ev["previous"],
                                    Actual=ev["actual"],
                                    SurpriseScore=ev["surprise_score"],
                                    Bias=ev["bias"],
                                    Source=ev["source"],
                                    CreatedAtUTC=now_utc,
                                    UpdatedAtUTC=now_utc,
                                )
                            )
                            created_here += 1
                        events_created += created_here
                        events_skipped += skipped_here

                    sources.append(
                        {
                            "source": f"fred_{series_id}",
                            "ok": True,
                            "fetched": len(obs),
                            "created": created_here,
                            "skipped": skipped_here,
                            "error": None,
                        }
                    )
                except Exception as exc:
                    logger.warning("FRED backfill failed for %s: %s", series_id, exc)
                    sources.append(
                        {
                            "source": f"fred_{series_id}",
                            "ok": False,
                            "fetched": 0,
                            "created": 0,
                            "skipped": 0,
                            "error": str(exc)[:300],
                        }
                    )

        if fetch_cot:
            try:
                cot_df = build_cot_series(range(start_year, now_utc.year + 1))
                cot_path = save_cot_series(cot_df, self.external_dir / "cot_gold_10y.csv")
                sources.append(
                    {
                        "source": "cftc_cot_10y",
                        "ok": True,
                        "fetched": len(cot_df),
                        "created": len(cot_df),
                        "skipped": 0,
                        "error": f"Saved {cot_path.name}",
                    }
                )
            except Exception as exc:
                logger.warning("10y COT backfill failed: %s", exc)
                sources.append(
                    {
                        "source": "cftc_cot_10y",
                        "ok": False,
                        "fetched": 0,
                        "created": 0,
                        "skipped": 0,
                        "error": str(exc)[:300],
                    }
                )

        self.db.commit()
        return {
            "years": years,
            "events_created": events_created,
            "events_skipped": events_skipped,
            "sources": sources,
        }

    def run_event_study(self, seed_brain: bool = True) -> dict[str, Any]:
        """Measure post-event XAU/USD returns and optionally seed Second Brain."""
        symbol = self.db.scalar(
            select(TradingSymbol).where(TradingSymbol.SymbolName.like("XAU%")).limit(1)
        )
        if symbol is None:
            symbol = self.db.scalar(select(TradingSymbol).limit(1))
        if symbol is None:
            return {"studied_events": 0, "timeframe": None, "groups": [], "seeded_nodes": 0}

        # Prefer M15; fall back to H1 or D1 if wider history is needed.
        tf_used = None
        candles_df = pd.DataFrame()
        for tf in ("H1", "M15", "D1"):
            rows = list(
                self.db.execute(
                    select(MarketCandle.OpenTimeUTC, MarketCandle.ClosePrice)
                    .where(
                        MarketCandle.SymbolID == symbol.SymbolID,
                        MarketCandle.Timeframe == tf,
                    )
                    .order_by(MarketCandle.OpenTimeUTC.asc())
                ).all()
            )
            if rows:
                tf_used = tf
                candles_df = pd.DataFrame(rows, columns=["open_time_utc", "close"])
                break

        if candles_df.empty:
            return {"studied_events": 0, "timeframe": None, "groups": [], "seeded_nodes": 0}

        events = list(
            self.db.scalars(
                select(NewsEvent)
                .where(NewsEvent.Bias.in_(("BUY", "SELL")))
                .order_by(NewsEvent.EventTimeUTC.asc())
            ).all()
        )
        reactions = compute_event_reactions(events, candles_df)

        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for r in reactions:
            grouped.setdefault((r["title"], r["bias"]), []).append(r)

        summary_groups: list[dict[str, Any]] = []
        seeded_nodes = 0
        brain = BrainService(db=self.db) if seed_brain else None
        study_hub = None
        core_hub = None
        if brain is not None:
            core_hub, _ = brain._ensure_node(
                title=CORE_HUB_TITLE,
                kind="CONCEPT",
                status="ACTIVE",
                source_type="MANUAL",
                source_ref="goldai-core",
                stats={},
                rules_text="Central hub of the GoldAI Second Brain (XAU/USD M15).",
            )
            study_hub, _ = brain._ensure_node(
                title="News: Historical Event Study",
                kind="CONCEPT",
                status="ACTIVE",
                source_type="MANUAL",
                source_ref="news-event-study-hub",
                stats={},
                rules_text="10-year FRED macro post-release XAU/USD reaction study hub.",
                tags=["news", "event-study"],
            )
            brain._ensure_link(study_hub.BrainNodeID, core_hub.BrainNodeID, "TRADES_IN")

        for (title, bias), items in sorted(grouped.items()):
            cnt = len(items)
            hits = [i["aligned_hit"] for i in items if i["aligned_hit"] is not None]
            win_rate = round(sum(1 for h in hits if h) / len(hits), 4) if hits else None
            rets_4h = [i["ret_4h_pct"] for i in items if i["ret_4h_pct"] is not None]
            avg_4h = round(sum(rets_4h) / len(rets_4h), 4) if rets_4h else None
            # Signed R proxy normalized by 0.50% typical 4h XAUUSD move.
            signed_rs = [
                (r if bias == "BUY" else -r) / 0.50 for r in rets_4h
            ]
            pos_r = [x for x in signed_rs if x > 0]
            neg_r = [x for x in signed_rs if x < 0]
            expectancy_r = round(sum(signed_rs) / len(signed_rs), 4) if signed_rs else None
            pf = (
                round(sum(pos_r) / abs(sum(neg_r)), 4)
                if pos_r and neg_r and sum(neg_r) != 0
                else None
            )

            group_info = {
                "title": title,
                "bias": bias,
                "event_count": cnt,
                "win_rate_4h": win_rate,
                "avg_return_4h_pct": avg_4h,
                "expectancy_r_4h": expectancy_r,
                "profit_factor_4h": pf,
            }
            summary_groups.append(group_info)

            if brain is not None and cnt >= 5:
                status = (
                    "WIN"
                    if win_gate_errors("STRATEGY", "WIN", cnt, expectancy_r, pf) == []
                    else "CANDIDATE"
                )
                study_key = compute_event_key("study", datetime(2026, 1, 1), f"{title}|{bias}")
                ref = f"event-study-{study_key[:16]}"
                study_node, _ = brain._ensure_node(
                    title=f"Event Study: {title} ({bias})",
                    kind="STRATEGY",
                    status=status,
                    source_type="BACKTEST",
                    source_ref=ref,
                    stats={
                        "trade_count": cnt,
                        "win_rate": win_rate,
                        "expectancy_r": expectancy_r,
                        "profit_factor": pf,
                        "net_return_r": round(sum(signed_rs), 4) if signed_rs else None,
                    },
                    rules_text=(
                        f"Historical event study ({tf_used} candles, actual vs previous): "
                        f"{title} with {bias} bias across {cnt} releases; "
                        f"4h hit rate {win_rate}, avg 4h return {avg_4h}%."
                    ),
                    tags=["news", "event-study", f"news-{bias.lower()}"],
                    notes=json.dumps(group_info),
                )
                if study_hub is not None:
                    brain._ensure_link(study_node.BrainNodeID, study_hub.BrainNodeID, "TRADES_IN")
                if status == "WIN" and core_hub is not None:
                    brain._ensure_link(study_node.BrainNodeID, core_hub.BrainNodeID, "CONFIRMS")
                seeded_nodes += 1

        if brain is not None and seeded_nodes > 0:
            self.db.commit()

        return {
            "studied_events": len(reactions),
            "timeframe": tf_used,
            "groups": summary_groups,
            "seeded_nodes": seeded_nodes,
        }
