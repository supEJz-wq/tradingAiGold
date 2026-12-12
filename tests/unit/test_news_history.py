from datetime import datetime

import pandas as pd

from app.models.news import NewsEvent
from app.services.news.history import (
    build_macro_events_from_fred,
    compute_event_reactions,
    parse_fred_csv,
)


def test_parse_fred_csv_skips_missing_dots():
    csv_text = (
        "observation_date,CPIAUCSL\n"
        "2024-01-01,309.685\n"
        "2024-02-01,.\n"
        "2024-03-01,312.230\n"
    )
    obs = parse_fred_csv(csv_text)
    assert len(obs) == 2
    assert obs[0].obs_date == datetime(2024, 1, 1)
    assert obs[1].value == 312.230


def test_build_macro_events_from_fred_uses_previous_baseline():
    csv_text = (
        "observation_date,CPIAUCSL\n"
        "2024-01-01,100.0\n"
        "2024-02-01,100.2\n"
        "2024-03-01,100.8\n"
    )
    obs = parse_fred_csv(csv_text)
    events = build_macro_events_from_fred("CPIAUCSL", obs)
    assert len(events) == 1
    # Hotter MoM CPI (0.6% vs 0.2%) -> BEARISH gold (SELL).
    assert events[0]["bias"] == "SELL"
    assert events[0]["forecast"] is None
    assert events[0]["surprise_score"] < 0


def test_compute_event_reactions_uses_only_post_event_candles():
    ev = NewsEvent(
        NewsEventID=1,
        EventKey="k1",
        EventTimeUTC=datetime(2026, 1, 10, 13, 30),
        Currency="USD",
        Title="US CPI (FRED Monthly)",
        Impact="HIGH",
        Bias="BUY",
        SurpriseScore=0.4,
        Source="fred_csv",
    )
    candles = pd.DataFrame(
        {
            "open_time_utc": pd.to_datetime(
                [
                    "2026-01-10T12:00:00",  # before event (ignored)
                    "2026-01-10T14:00:00",  # entry after event: 2000
                    "2026-01-10T15:00:00",  # +1h: 2010
                    "2026-01-10T18:00:00",  # +4h: 2020 (+1.0%)
                ]
            ),
            "close": [1950.0, 2000.0, 2010.0, 2020.0],
        }
    )
    reactions = compute_event_reactions([ev], candles)
    assert len(reactions) == 1
    assert reactions[0]["ret_4h_pct"] == 1.0
    assert reactions[0]["aligned_hit"] is True

