"""Free, no-API-key RSS and GDELT news fetchers/parsers for XAU/USD macro context.

All fetchers degrade gracefully (returning empty list + error string) so
network errors, HTTP 403, or malformed XML never break the backend.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

USER_AGENT = "GoldAI-NewsIngest/1.0 (+local-research)"

RSS_FEEDS: list[dict[str, str]] = [
    {
        "source": "fed_monetary",
        "url": "https://www.federalreserve.gov/feeds/press_monetary.xml",
    },
    {
        "source": "fed_speeches",
        "url": "https://www.federalreserve.gov/feeds/speeches.xml",
    },
    {
        "source": "kitco_gold",
        "url": "https://www.kitco.com/rss/KitcoNews.xml",
    },
    {
        "source": "fxstreet_news",
        "url": "https://www.fxstreet.com/rss/news",
    },
]

GDELT_DOC_URL = (
    "https://api.gdeltproject.org/api/v2/doc/doc"
    "?query=(gold+OR+xauusd+OR+%22federal+reserve%22+OR+inflation+OR+tariff)"
    "&mode=ArtList&maxrecords=30&format=json&sourcelang=english&sort=DateDesc"
)

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class RawHeadline:
    url_hash: str
    published_at_utc: datetime
    title: str
    summary: str | None
    url: str
    source: str


def compute_url_hash(url: str) -> str:
    return hashlib.sha1(url.strip().encode("utf-8")).hexdigest()


def clean_text(raw: str | None, max_len: int = 1000) -> str | None:
    if not raw:
        return None
    text = html.unescape(_TAG_RE.sub(" ", raw))
    text = _WS_RE.sub(" ", text).strip()
    if not text:
        return None
    return text[:max_len]


def parse_timestamp_utc(raw: str | None, fallback: datetime | None = None) -> datetime:
    """Parse RFC-2822, ISO-8601, or GDELT compact timestamps into naive UTC."""
    default = fallback or datetime.now(timezone.utc).replace(tzinfo=None)
    if not raw:
        return default
    text = raw.strip()
    # GDELT format: YYYYMMDDTHHMMSSZ
    if re.fullmatch(r"\d{8}T\d{6}Z", text):
        try:
            return datetime.strptime(text, "%Y%m%dT%H%M%SZ")
        except ValueError:
            return default
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except (TypeError, ValueError):
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        return default


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(elem: ET.Element, *names: str) -> str | None:
    wanted = {n.lower() for n in names}
    for child in elem:
        if _local_name(child.tag) in wanted:
            if child.text and child.text.strip():
                return child.text.strip()
            href = child.attrib.get("href")
            if href and href.strip():
                return href.strip()
    return None


def parse_rss_xml(xml_bytes: bytes, source: str, limit: int = 50) -> list[RawHeadline]:
    """Parse either RSS 2.0 (<item>) or Atom (<entry>) XML into RawHeadline rows."""
    root = ET.fromstring(xml_bytes)
    results: list[RawHeadline] = []
    seen: set[str] = set()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    for elem in root.iter():
        tag = _local_name(elem.tag)
        if tag not in ("item", "entry"):
            continue
        title = clean_text(_child_text(elem, "title"), max_len=400)
        url = _child_text(elem, "link", "id")
        if not title or not url:
            continue
        url = url.strip()[:1000]
        url_hash = compute_url_hash(url)
        if url_hash in seen:
            continue
        seen.add(url_hash)
        summary = clean_text(
            _child_text(elem, "description", "summary", "content"), max_len=1000
        )
        pub_raw = _child_text(elem, "pubDate", "published", "updated", "date")
        published_at = parse_timestamp_utc(pub_raw, fallback=now_utc)
        results.append(
            RawHeadline(
                url_hash=url_hash,
                published_at_utc=published_at,
                title=title,
                summary=summary,
                url=url,
                source=source,
            )
        )
        if len(results) >= limit:
            break
    return results


def parse_gdelt_json(payload: dict[str, Any], limit: int = 30) -> list[RawHeadline]:
    """Parse GDELT DOC 2.0 ArtList JSON response."""
    articles = payload.get("articles") or []
    results: list[RawHeadline] = []
    seen: set[str] = set()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    for item in articles:
        if not isinstance(item, dict):
            continue
        title = clean_text(str(item.get("title") or ""), max_len=400)
        url = str(item.get("url") or "").strip()[:1000]
        if not title or not url:
            continue
        url_hash = compute_url_hash(url)
        if url_hash in seen:
            continue
        seen.add(url_hash)
        domain = str(item.get("domain") or "").strip()
        summary = clean_text(f"Source domain: {domain}" if domain else None, max_len=400)
        published_at = parse_timestamp_utc(item.get("seendate"), fallback=now_utc)
        results.append(
            RawHeadline(
                url_hash=url_hash,
                published_at_utc=published_at,
                title=title,
                summary=summary,
                url=url,
                source="gdelt",
            )
        )
        if len(results) >= limit:
            break
    return results


def fetch_url_bytes(url: str, timeout_seconds: float = 10.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
        return resp.read()


def fetch_rss_feed(source: str, url: str, timeout_seconds: float = 10.0) -> list[RawHeadline]:
    raw = fetch_url_bytes(url, timeout_seconds=timeout_seconds)
    return parse_rss_xml(raw, source=source)


def fetch_gdelt_headlines(timeout_seconds: float = 10.0) -> list[RawHeadline]:
    raw = fetch_url_bytes(GDELT_DOC_URL, timeout_seconds=timeout_seconds)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    return parse_gdelt_json(data)

