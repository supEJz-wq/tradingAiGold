from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.news import NewsEvent, NewsHeadline
from app.services.news.scoring import classify_bias, decay_weight, score_headline


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class NewsBiasService:
    """Compute an explainable multi-pillar XAU/USD News Bias snapshot (Phase 2)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def score_headlines(self, rescore_all: bool = False) -> dict[str, int]:
        stmt = select(NewsHeadline)
        if not rescore_all:
            stmt = stmt.where(NewsHeadline.ScoredBy == "UNSCORED")
        rows = list(self.db.scalars(stmt).all())
        for row in rows:
            res = score_headline(row.Title, row.Summary, source=row.Source)
            row.RelevanceScore = res.relevance_score
            row.SentimentScore = res.sentiment_score
            row.Bias = res.bias
            row.DecayHalfLifeMinutes = res.decay_half_life_minutes
            row.ScoredBy = res.scored_by
        if rows:
            self.db.commit()
        return {"scored_count": len(rows)}

    def get_current_bias(
        self,
        as_of_utc: datetime | None = None,
        lookback_hours: int = 72,
    ) -> dict[str, Any]:
        now = as_of_utc or _utc_now()
        cutoff = now - timedelta(hours=lookback_hours)

        # --- Pillar 1: Upcoming & recent macro calendar events ---
        next_high = self.db.scalar(
            select(NewsEvent)
            .where(NewsEvent.Impact == "HIGH", NewsEvent.EventTimeUTC >= now)
            .order_by(NewsEvent.EventTimeUTC.asc())
            .limit(1)
        )
        next_event_payload: dict[str, Any] | None = None
        pre_event_caution = False
        if next_high is not None:
            mins_until = int((next_high.EventTimeUTC - now).total_seconds() // 60)
            pre_event_caution = mins_until <= 120
            next_event_payload = {
                "title": next_high.Title,
                "event_time_utc": next_high.EventTimeUTC,
                "minutes_until": mins_until,
                "currency": next_high.Currency,
                "impact": next_high.Impact,
            }

        recent_events = list(
            self.db.scalars(
                select(NewsEvent)
                .where(
                    NewsEvent.EventTimeUTC <= now,
                    NewsEvent.EventTimeUTC >= now - timedelta(hours=12),
                    NewsEvent.SurpriseScore.is_not(None),
                )
                .order_by(NewsEvent.EventTimeUTC.desc())
            ).all()
        )
        macro_score = 0.0
        macro_weight = 0.0
        event_reasons: list[tuple[float, str]] = []
        for ev in recent_events:
            age_min = (now - ev.EventTimeUTC).total_seconds() / 60.0
            half_life = 720 if ev.Impact == "HIGH" else 240
            w = decay_weight(age_min, half_life) * (1.5 if ev.Impact == "HIGH" else 1.0)
            s = float(ev.SurpriseScore or 0.0)
            macro_score += s * w
            macro_weight += w
            if abs(s) >= 0.10:
                direction_txt = "Bullish Gold" if s > 0 else "Bearish Gold"
                event_reasons.append(
                    (abs(s * w), f"{ev.Title} surprise ({s:+.2f}) -> {direction_txt}")
                )
        macro_norm = (macro_score / macro_weight) if macro_weight > 0 else None

        # --- Pillars 2 & 3: Official Fed headlines vs Market/Gold headlines ---
        headlines = list(
            self.db.scalars(
                select(NewsHeadline)
                .where(
                    NewsHeadline.PublishedAtUTC <= now,
                    NewsHeadline.PublishedAtUTC >= cutoff,
                    NewsHeadline.RelevanceScore >= 0.20,
                )
                .order_by(NewsHeadline.PublishedAtUTC.desc())
            ).all()
        )

        fed_num = 0.0
        fed_den = 0.0
        mkt_num = 0.0
        mkt_den = 0.0
        headline_reasons: list[tuple[float, str]] = []

        for hl in headlines:
            age_min = (now - hl.PublishedAtUTC).total_seconds() / 60.0
            w = decay_weight(age_min, hl.DecayHalfLifeMinutes) * float(hl.RelevanceScore)
            s = float(hl.SentimentScore)
            if w < 0.02:
                continue
            if hl.Source in ("fed_monetary", "fed_speeches"):
                fed_num += s * w
                fed_den += w
            else:
                mkt_num += s * w
                mkt_den += w
            if abs(s) >= 0.18:
                label = "Bullish" if s > 0 else "Bearish"
                headline_reasons.append(
                    (abs(s * w), f"[{hl.Source}] {hl.Title[:90]} ({label}, {s:+.2f})")
                )

        fed_norm = (fed_num / fed_den) if fed_den > 0 else None
        mkt_norm = (mkt_num / mkt_den) if mkt_den > 0 else None

        # --- Combine pillars ---
        pillar_specs = [
            ("macro_events", "Macro Surprises", macro_norm, 2.0),
            ("fed_official", "Federal Reserve", fed_norm, 1.5),
            ("headlines", "Market & Gold Headlines", mkt_norm, 1.0),
        ]
        pillars: list[dict[str, Any]] = []
        total_num = 0.0
        total_den = 0.0
        active_directional: list[str] = []

        for key, label, val, weight in pillar_specs:
            if val is None:
                pillars.append({"pillar": key, "label": label, "score": None, "bias": "NEUTRAL"})
                continue
            b = classify_bias(val)
            pillars.append(
                {"pillar": key, "label": label, "score": round(val, 4), "bias": b}
            )
            total_num += val * weight
            total_den += weight
            if b in ("BUY", "SELL"):
                active_directional.append(b)

        combined = round(total_num / total_den, 4) if total_den > 0 else 0.0
        final_bias = classify_bias(combined)

        aligned_pillars = (
            sum(1 for b in active_directional if b == final_bias)
            if final_bias in ("BUY", "SELL")
            else 0
        )
        conflicting_pillars = (
            sum(1 for b in active_directional if b != final_bias)
            if final_bias in ("BUY", "SELL")
            else 0
        )

        # Downgrade when active pillars explicitly conflict.
        if conflicting_pillars > 0 and aligned_pillars == conflicting_pillars:
            final_bias = "NEUTRAL"
            confidence = 0.20
        elif final_bias == "NEUTRAL":
            confidence = round(min(0.45, abs(combined) * 1.5), 4)
        else:
            agreement_ratio = aligned_pillars / max(1, len(active_directional))
            confidence = round(
                min(1.0, abs(combined) * 0.8 + agreement_ratio * 0.35), 4
            )

        if pre_event_caution:
            mode = "PRE_EVENT_CAUTION"
        elif recent_events:
            mode = "POST_EVENT_SURPRISE"
        elif headlines:
            mode = "HEADLINE_DRIVEN"
        else:
            mode = "QUIET"

        ranked_reasons = sorted(
            event_reasons + headline_reasons, key=lambda item: item[0], reverse=True
        )
        reasons = [text for _, text in ranked_reasons[:5]]
        if not reasons and pre_event_caution and next_event_payload:
            reasons.append(
                f"Upcoming HIGH event: {next_event_payload['title']} "
                f"in {next_event_payload['minutes_until']} min."
            )

        return {
            "symbol": "XAUUSD",
            "as_of_utc": now,
            "bias": final_bias,
            "score": combined,
            "confidence": confidence,
            "mode": mode,
            "aligned_pillars": aligned_pillars,
            "total_active_pillars": len(active_directional),
            "pillars": pillars,
            "next_high_impact_event": next_event_payload,
            "reasons": reasons,
        }

