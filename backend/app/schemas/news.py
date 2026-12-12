from datetime import datetime

from pydantic import BaseModel


class NewsEventResponse(BaseModel):
    news_event_id: int
    event_key: str
    event_time_utc: datetime
    currency: str
    title: str
    impact: str
    forecast: float | None = None
    previous: float | None = None
    actual: float | None = None
    surprise_score: float | None = None
    bias: str
    source: str
    created_at_utc: datetime
    updated_at_utc: datetime


class NewsHeadlineResponse(BaseModel):
    headline_id: int
    url_hash: str
    published_at_utc: datetime
    fetched_at_utc: datetime
    title: str
    summary: str | None = None
    url: str
    source: str
    relevance_score: float
    sentiment_score: float
    bias: str
    decay_half_life_minutes: int
    scored_by: str


class NewsSourceStatus(BaseModel):
    source: str
    ok: bool
    fetched: int = 0
    created: int = 0
    skipped: int = 0
    error: str | None = None


class NewsRefreshResponse(BaseModel):
    events_created: int
    events_skipped: int
    headlines_created: int
    headlines_skipped: int
    headlines_scored: int = 0
    sources: list[NewsSourceStatus]


class NewsPillarScore(BaseModel):
    pillar: str
    label: str
    score: float | None = None
    bias: str


class NewsUpcomingEvent(BaseModel):
    title: str
    event_time_utc: datetime
    minutes_until: int
    currency: str
    impact: str


class NewsBiasResponse(BaseModel):
    symbol: str
    as_of_utc: datetime
    bias: str
    score: float
    confidence: float
    mode: str
    aligned_pillars: int
    total_active_pillars: int
    pillars: list[NewsPillarScore]
    next_high_impact_event: NewsUpcomingEvent | None = None
    reasons: list[str]


class NewsScoreResponse(BaseModel):
    scored_count: int


class NewsBackfillResponse(BaseModel):
    years: int
    events_created: int
    events_skipped: int
    sources: list[NewsSourceStatus]


class EventStudyGroup(BaseModel):
    title: str
    bias: str
    event_count: int
    win_rate_4h: float | None = None
    avg_return_4h_pct: float | None = None
    expectancy_r_4h: float | None = None
    profit_factor_4h: float | None = None


class NewsEventStudyResponse(BaseModel):
    studied_events: int
    timeframe: str | None = None
    groups: list[EventStudyGroup]
    seeded_nodes: int

