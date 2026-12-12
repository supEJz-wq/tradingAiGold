from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.news import NewsEvent, NewsHeadline
from app.services.news.calendar_loader import load_fomc_calendar_csv
from app.services.news.rss import (
    RSS_FEEDS,
    RawHeadline,
    fetch_gdelt_headlines,
    fetch_rss_feed,
)

logger = logging.getLogger(__name__)

DEFAULT_FOMC_CSV = (
    Path(__file__).resolve().parents[4] / "storage" / "external" / "fomc_calendar.csv"
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class NewsIngestionService:
    """Phase 1 news ingestion and storage service (zero trading impact)."""

    def __init__(self, db: Session, fomc_csv_path: Path | None = None) -> None:
        self.db = db
        self.fomc_csv_path = fomc_csv_path or DEFAULT_FOMC_CSV

    def _upsert_headlines(
        self, items: list[RawHeadline], existing_hashes: set[str]
    ) -> tuple[int, int]:
        created = 0
        skipped = 0
        now_utc = _utc_now()
        for item in items:
            if item.url_hash in existing_hashes:
                skipped += 1
                continue
            existing_hashes.add(item.url_hash)
            self.db.add(
                NewsHeadline(
                    URLHash=item.url_hash,
                    PublishedAtUTC=item.published_at_utc,
                    FetchedAtUTC=now_utc,
                    Title=item.title,
                    Summary=item.summary,
                    URL=item.url,
                    Source=item.source,
                    RelevanceScore=0.0,
                    SentimentScore=0.0,
                    Bias="NEUTRAL",
                    DecayHalfLifeMinutes=120,
                    ScoredBy="UNSCORED",
                )
            )
            created += 1
        return created, skipped

    def import_fomc_calendar(self) -> dict[str, Any]:
        raw_events = load_fomc_calendar_csv(self.fomc_csv_path)
        existing_keys: set[str] = {
            row[0] for row in self.db.execute(select(NewsEvent.EventKey)).all()
        }
        created = 0
        skipped = 0
        now_utc = _utc_now()
        for ev in raw_events:
            if ev.event_key in existing_keys:
                skipped += 1
                continue
            existing_keys.add(ev.event_key)
            self.db.add(
                NewsEvent(
                    EventKey=ev.event_key,
                    EventTimeUTC=ev.event_time_utc,
                    Currency=ev.currency,
                    Title=ev.title,
                    Impact=ev.impact,
                    Bias="NEUTRAL",
                    Source=ev.source,
                    CreatedAtUTC=now_utc,
                    UpdatedAtUTC=now_utc,
                )
            )
            created += 1
        return {
            "source": "fomc_csv",
            "ok": True,
            "fetched": len(raw_events),
            "created": created,
            "skipped": skipped,
            "error": None,
        }

    def refresh_all(
        self, fetch_remote: bool = True, timeout_seconds: float = 10.0
    ) -> dict[str, Any]:
        """Import bundled FOMC calendar and optionally fetch live RSS/GDELT headlines."""
        sources: list[dict[str, Any]] = []
        fomc_res = self.import_fomc_calendar()
        sources.append(fomc_res)
        events_created = fomc_res["created"]
        events_skipped = fomc_res["skipped"]

        headlines_created = 0
        headlines_skipped = 0

        if fetch_remote:
            existing_hashes: set[str] = {
                row[0] for row in self.db.execute(select(NewsHeadline.URLHash)).all()
            }
            for feed in RSS_FEEDS:
                src = feed["source"]
                try:
                    items = fetch_rss_feed(src, feed["url"], timeout_seconds=timeout_seconds)
                    created, skipped = self._upsert_headlines(items, existing_hashes)
                    headlines_created += created
                    headlines_skipped += skipped
                    sources.append(
                        {
                            "source": src,
                            "ok": True,
                            "fetched": len(items),
                            "created": created,
                            "skipped": skipped,
                            "error": None,
                        }
                    )
                except Exception as exc:
                    logger.warning("News RSS fetch failed for %s: %s", src, exc)
                    sources.append(
                        {
                            "source": src,
                            "ok": False,
                            "fetched": 0,
                            "created": 0,
                            "skipped": 0,
                            "error": str(exc)[:300],
                        }
                    )
            try:
                gdelt_items = fetch_gdelt_headlines(timeout_seconds=timeout_seconds)
                created, skipped = self._upsert_headlines(gdelt_items, existing_hashes)
                headlines_created += created
                headlines_skipped += skipped
                sources.append(
                    {
                        "source": "gdelt",
                        "ok": True,
                        "fetched": len(gdelt_items),
                        "created": created,
                        "skipped": skipped,
                        "error": None,
                    }
                )
            except Exception as exc:
                logger.warning("News GDELT fetch failed: %s", exc)
                sources.append(
                    {
                        "source": "gdelt",
                        "ok": False,
                        "fetched": 0,
                        "created": 0,
                        "skipped": 0,
                        "error": str(exc)[:300],
                    }
                )

        self.db.commit()

        # Phase 2: deterministically score newly ingested headlines.
        from app.services.news.bias import NewsBiasService

        scored = NewsBiasService(db=self.db).score_headlines(rescore_all=False)
        return {
            "events_created": events_created,
            "events_skipped": events_skipped,
            "headlines_created": headlines_created,
            "headlines_skipped": headlines_skipped,
            "headlines_scored": scored["scored_count"],
            "sources": sources,
        }

    def list_events(
        self, upcoming_only: bool = False, impact: str | None = None, limit: int = 100
    ) -> list[NewsEvent]:
        stmt = select(NewsEvent)
        if upcoming_only:
            stmt = stmt.where(NewsEvent.EventTimeUTC >= _utc_now())
        if impact:
            stmt = stmt.where(NewsEvent.Impact == impact.upper())
        stmt = stmt.order_by(NewsEvent.EventTimeUTC.asc()).limit(limit)
        return list(self.db.scalars(stmt).all())

    def list_headlines(self, source: str | None = None, limit: int = 100) -> list[NewsHeadline]:
        stmt = select(NewsHeadline)
        if source:
            stmt = stmt.where(NewsHeadline.Source == source)
        stmt = stmt.order_by(NewsHeadline.PublishedAtUTC.desc()).limit(limit)
        return list(self.db.scalars(stmt).all())
