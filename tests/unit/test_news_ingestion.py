from datetime import datetime
from pathlib import Path

from app.services.news.calendar_loader import load_fomc_calendar_csv
from app.services.news.rss import (
    compute_url_hash,
    parse_gdelt_json,
    parse_rss_xml,
    parse_timestamp_utc,
)


def test_parse_rss_2_xml_dedups_and_strips_html():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Test Feed</title>
        <item>
          <title>Gold rallies &amp; hits highs</title>
          <link>https://example.com/gold-1</link>
          <description>&lt;p&gt;Cooler CPI boosts XAU/USD.&lt;/p&gt;</description>
          <pubDate>Fri, 12 Dec 2026 12:30:00 +0000</pubDate>
        </item>
        <item>
          <title>Duplicate URL should be skipped</title>
          <link>https://example.com/gold-1</link>
          <pubDate>Fri, 12 Dec 2026 12:31:00 +0000</pubDate>
        </item>
      </channel>
    </rss>"""
    items = parse_rss_xml(xml, source="kitco_gold")
    assert len(items) == 1
    assert items[0].title == "Gold rallies & hits highs"
    assert items[0].summary == "Cooler CPI boosts XAU/USD."
    assert items[0].url_hash == compute_url_hash("https://example.com/gold-1")
    assert items[0].published_at_utc == datetime(2026, 12, 12, 12, 30, 0)


def test_parse_atom_xml_reads_href_link():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Fed statement released</title>
        <link href="https://www.federalreserve.gov/newsevents/pressreleases/test.htm" />
        <summary>Policy rate unchanged.</summary>
        <updated>2026-12-10T19:00:00Z</updated>
      </entry>
    </feed>"""
    items = parse_rss_xml(xml, source="fed_monetary")
    assert len(items) == 1
    assert items[0].url.endswith("test.htm")
    assert items[0].published_at_utc == datetime(2026, 12, 10, 19, 0, 0)


def test_parse_gdelt_json_handles_compact_timestamp():
    payload = {
        "articles": [
            {
                "title": "Gold climbs amid tariff uncertainty",
                "url": "https://news.example/tariffs",
                "seendate": "20261212T101500Z",
                "domain": "news.example",
            },
            {"title": "Missing URL skipped", "url": ""},
        ]
    }
    items = parse_gdelt_json(payload)
    assert len(items) == 1
    assert items[0].source == "gdelt"
    assert items[0].published_at_utc == datetime(2026, 12, 12, 10, 15, 0)
    assert parse_timestamp_utc("20261212T101500Z") == datetime(2026, 12, 12, 10, 15, 0)


def test_load_fomc_calendar_csv(tmp_path: Path):
    csv_file = tmp_path / "fomc_calendar.csv"
    csv_file.write_text(
        "event_time_utc,title,impact,currency\n"
        "2026-12-10T19:00:00Z,FOMC Rate Decision,HIGH,USD\n"
        "bad-date,Skip Me,HIGH,USD\n",
        encoding="utf-8",
    )
    events = load_fomc_calendar_csv(csv_file)
    assert len(events) == 1
    assert events[0].title == "FOMC Rate Decision"
    assert events[0].event_time_utc == datetime(2026, 12, 10, 19, 0, 0)

