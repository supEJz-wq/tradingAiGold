"""Load bundled macroeconomic calendar CSVs (e.g. fomc_calendar.csv) into NewsEvent rows."""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class RawMacroEvent:
    event_key: str
    event_time_utc: datetime
    currency: str
    title: str
    impact: str
    source: str


def compute_event_key(source: str, event_time_utc: datetime, title: str) -> str:
    payload = f"{source}|{event_time_utc.isoformat()}|{title.strip().lower()}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _parse_iso_utc(raw: str) -> datetime | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        return None


def load_fomc_calendar_csv(csv_path: Path) -> list[RawMacroEvent]:
    """Read storage/external/fomc_calendar.csv (supports flexible header names)."""
    if not csv_path.exists():
        return []
    events: list[RawMacroEvent] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            raw_time = (
                row.get("event_time_utc")
                or row.get("decision_utc")
                or row.get("utc_time")
                or row.get("date_utc")
                or row.get("timestamp_utc")
                or ""
            )
            dt = _parse_iso_utc(raw_time)
            if dt is None:
                continue
            title = (
                (row.get("title") or row.get("event") or "FOMC Rate Decision").strip()[:250]
            )
            impact = (row.get("impact") or "HIGH").strip().upper()[:16]
            currency = (row.get("currency") or "USD").strip().upper()[:10]
            events.append(
                RawMacroEvent(
                    event_key=compute_event_key("fomc_csv", dt, title),
                    event_time_utc=dt,
                    currency=currency,
                    title=title,
                    impact=impact,
                    source="fomc_csv",
                )
            )
    return events

