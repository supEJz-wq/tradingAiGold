from datetime import timedelta

import pandas as pd

from app.services.external_data.calendar import (
    FOMC_DECISION_DATES,
    fomc_decision_times_utc,
    hours_since_last_fomc,
    hours_to_next_fomc,
    parse_bls_ics,
)
from app.services.external_data.cot import align_cot_to_bars


def test_fomc_calendar_has_eight_decisions_per_year():
    years = [d.year for d in FOMC_DECISION_DATES]
    for year in range(2022, 2028):
        assert years.count(year) == 8
    assert FOMC_DECISION_DATES == tuple(sorted(FOMC_DECISION_DATES))


def test_fomc_decision_times_dst_conversion():
    times = fomc_decision_times_utc()
    by_date = dict(zip(FOMC_DECISION_DATES, times, strict=True))
    # January decision: EST (UTC-5) -> 19:00 UTC. July decision: EDT (UTC-4) -> 18:00 UTC.
    assert by_date[FOMC_DECISION_DATES[0]].hour == 19
    july_2022 = next(t for d, t in by_date.items() if d.year == 2022 and d.month == 7)
    assert july_2022.hour == 18


def test_hours_around_fomc_decision():
    ts = fomc_decision_times_utc()[0]
    assert hours_to_next_fomc(ts - timedelta(hours=2)) == 2.0
    assert hours_since_last_fomc(ts + timedelta(hours=3)) == 3.0
    assert hours_since_last_fomc(ts - timedelta(hours=1)) == float("inf")


def test_align_cot_respects_publication_lag():
    cot = pd.DataFrame(
        {
            "available_from": pd.to_datetime(["2026-01-09", "2026-01-16"]),
            "mm_net": [100.0, 200.0],
            "mm_net_pct52": [0.5, 0.9],
            "mm_net_chg4": [10.0, 100.0],
        }
    )
    bars = pd.Series(pd.to_datetime(["2026-01-08 12:00", "2026-01-10 12:00", "2026-01-20 12:00"]))
    aligned = align_cot_to_bars(bars, cot)
    assert pd.isna(aligned.loc[0, "cot_net"])  # before first publication
    assert aligned.loc[1, "cot_net"] == 100.0
    assert aligned.loc[2, "cot_pct52"] == 0.9


def test_parse_bls_ics_filters_high_impact_releases():
    ics = "\n".join(
        [
            "BEGIN:VEVENT",
            "DTSTART:20261210T133000Z",
            "SUMMARY:Consumer Price Index - December 10, 2026 08:30 AM",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "DTSTART:20261215T190000Z",
            "SUMMARY:Some minor BLS release",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "DTSTART:20261218T133000Z",
            "SUMMARY:Producer Price Index - December 18, 2026",
            "END:VEVENT",
        ]
    )
    events = parse_bls_ics(ics)
    assert len(events) == 2
    assert events[0]["DTSTART"] == "20261210T133000Z"
