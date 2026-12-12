"""US high-impact event calendar (FOMC decisions; BLS ICS for CPI/NFP/PPI).

FOMC decision dates below are the second day of each scheduled two-day meeting,
cross-checked against the Federal Reserve's meeting calendars page
(https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm). Decisions are
announced at 14:00 America/New_York. BLS publishes only upcoming release dates;
its ICS feed (https://www.bls.gov/schedule/news_release/bls.ics) is parsed for
forward-looking CPI / Employment Situation / PPI events.
"""

import bisect
import urllib.request
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    )
}

FOMC_DECISION_DATES: tuple[date, ...] = (
    # 2022
    date(2022, 1, 26), date(2022, 3, 16), date(2022, 5, 4), date(2022, 6, 15),
    date(2022, 7, 27), date(2022, 9, 21), date(2022, 11, 2), date(2022, 12, 14),
    # 2023
    date(2023, 2, 1), date(2023, 3, 22), date(2023, 5, 3), date(2023, 6, 14),
    date(2023, 7, 26), date(2023, 9, 20), date(2023, 11, 1), date(2023, 12, 13),
    # 2024
    date(2024, 1, 31), date(2024, 3, 20), date(2024, 5, 1), date(2024, 6, 12),
    date(2024, 7, 31), date(2024, 9, 18), date(2024, 11, 7), date(2024, 12, 18),
    # 2025
    date(2025, 1, 29), date(2025, 3, 19), date(2025, 5, 7), date(2025, 6, 18),
    date(2025, 7, 30), date(2025, 9, 17), date(2025, 10, 29), date(2025, 12, 10),
    # 2026
    date(2026, 1, 28), date(2026, 3, 18), date(2026, 4, 29), date(2026, 6, 17),
    date(2026, 7, 29), date(2026, 9, 16), date(2026, 10, 28), date(2026, 12, 9),
    # 2027 (scheduled; second day of each two-day meeting)
    date(2027, 1, 27), date(2027, 3, 17), date(2027, 4, 28), date(2027, 6, 9),
    date(2027, 7, 28), date(2027, 9, 15), date(2027, 10, 27), date(2027, 11, 17),
)

FOMC_DECISION_HOUR_ET = 14


def fomc_decision_times_utc() -> list[datetime]:
    """FOMC decision timestamps as naive UTC datetimes (14:00 ET, DST-aware)."""
    times = []
    for day in FOMC_DECISION_DATES:
        local = datetime.combine(day, time(hour=FOMC_DECISION_HOUR_ET), tzinfo=ET)
        times.append(local.astimezone(timezone.utc).replace(tzinfo=None))
    return times


_FOMC_TIMES = fomc_decision_times_utc()


def hours_to_next_fomc(ts: datetime) -> float:
    """Hours from ``ts`` (naive UTC) until the next FOMC decision (inf if none known)."""
    idx = bisect.bisect_left(_FOMC_TIMES, ts)
    if idx >= len(_FOMC_TIMES):
        return float("inf")
    return (_FOMC_TIMES[idx] - ts).total_seconds() / 3600.0


def hours_since_last_fomc(ts: datetime) -> float:
    """Hours since the most recent FOMC decision (inf if none known)."""
    idx = bisect.bisect_right(_FOMC_TIMES, ts) - 1
    if idx < 0:
        return float("inf")
    return (ts - _FOMC_TIMES[idx]).total_seconds() / 3600.0


def parse_bls_ics(text: str) -> list[dict[str, str]]:
    """Parse CPI / Employment Situation / PPI events out of BLS ICS text."""
    keywords = ("Consumer Price", "CPI", "Employment Situation", "Producer Price")
    events: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current:
            summary = current.get("SUMMARY", "")
            if any(k in summary for k in keywords):
                events.append(current)
            current = {}
        elif ":" in line:
            key, value = line.split(":", 1)
            current[key.strip()] = value.strip()
    return events


def fetch_bls_ics_events(timeout: int = 60) -> list[dict[str, str]]:
    """Download and parse upcoming BLS releases from the ICS feed.

    Note: bls.gov may return HTTP 403 to automated clients from some hosts;
    callers should treat failures as "forward calendar unavailable".
    """
    req = urllib.request.Request(
        "https://www.bls.gov/schedule/news_release/bls.ics", headers=_HEADERS
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    return parse_bls_ics(text)
