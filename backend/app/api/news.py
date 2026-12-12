from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.news import NewsEvent, NewsHeadline
from app.schemas.news import (
    EventStudyGroup,
    NewsBackfillResponse,
    NewsBiasResponse,
    NewsEventResponse,
    NewsEventStudyResponse,
    NewsHeadlineResponse,
    NewsRefreshResponse,
    NewsScoreResponse,
    NewsSourceStatus,
)
from app.services.news.bias import NewsBiasService
from app.services.news.history import NewsHistoryService
from app.services.news.service import NewsIngestionService

router = APIRouter(prefix="/news", tags=["News"])


def _event_response(ev: NewsEvent) -> NewsEventResponse:
    return NewsEventResponse(
        news_event_id=ev.NewsEventID,
        event_key=ev.EventKey,
        event_time_utc=ev.EventTimeUTC,
        currency=ev.Currency,
        title=ev.Title,
        impact=ev.Impact,
        forecast=ev.Forecast,
        previous=ev.Previous,
        actual=ev.Actual,
        surprise_score=ev.SurpriseScore,
        bias=ev.Bias,
        source=ev.Source,
        created_at_utc=ev.CreatedAtUTC,
        updated_at_utc=ev.UpdatedAtUTC,
    )


def _headline_response(row: NewsHeadline) -> NewsHeadlineResponse:
    return NewsHeadlineResponse(
        headline_id=row.HeadlineID,
        url_hash=row.URLHash,
        published_at_utc=row.PublishedAtUTC,
        fetched_at_utc=row.FetchedAtUTC,
        title=row.Title,
        summary=row.Summary,
        url=row.URL,
        source=row.Source,
        relevance_score=row.RelevanceScore,
        sentiment_score=row.SentimentScore,
        bias=row.Bias,
        decay_half_life_minutes=row.DecayHalfLifeMinutes,
        scored_by=row.ScoredBy,
    )


@router.get("/events", response_model=list[NewsEventResponse])
def list_news_events(
    upcoming_only: bool = Query(default=False),
    impact: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[NewsEventResponse]:
    rows = NewsIngestionService(db=db).list_events(
        upcoming_only=upcoming_only,
        impact=impact,
        limit=limit,
    )
    return [_event_response(r) for r in rows]


@router.get("/headlines", response_model=list[NewsHeadlineResponse])
def list_news_headlines(
    source: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[NewsHeadlineResponse]:
    rows = NewsIngestionService(db=db).list_headlines(source=source, limit=limit)
    return [_headline_response(r) for r in rows]


@router.post("/refresh", response_model=NewsRefreshResponse)
def refresh_news(
    fetch_remote: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> NewsRefreshResponse:
    result = NewsIngestionService(db=db).refresh_all(fetch_remote=fetch_remote)
    return NewsRefreshResponse(
        events_created=result["events_created"],
        events_skipped=result["events_skipped"],
        headlines_created=result["headlines_created"],
        headlines_skipped=result["headlines_skipped"],
        headlines_scored=result.get("headlines_scored", 0),
        sources=[NewsSourceStatus(**s) for s in result["sources"]],
    )


@router.post("/score", response_model=NewsScoreResponse)
def score_news_headlines(
    rescore_all: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> NewsScoreResponse:
    result = NewsBiasService(db=db).score_headlines(rescore_all=rescore_all)
    return NewsScoreResponse(**result)


@router.get("/bias", response_model=NewsBiasResponse)
def get_news_bias(
    lookback_hours: int = Query(default=72, ge=1, le=720),
    db: Session = Depends(get_db),
) -> NewsBiasResponse:
    snapshot = NewsBiasService(db=db).get_current_bias(lookback_hours=lookback_hours)
    return NewsBiasResponse(**snapshot)


@router.post("/backfill", response_model=NewsBackfillResponse)
def backfill_news_history(
    years: int = Query(default=10, ge=1, le=20),
    fetch_fred: bool = Query(default=True),
    fetch_cot: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> NewsBackfillResponse:
    result = NewsHistoryService(db=db).backfill_10y(
        years=years, fetch_fred=fetch_fred, fetch_cot=fetch_cot
    )
    return NewsBackfillResponse(
        years=result["years"],
        events_created=result["events_created"],
        events_skipped=result["events_skipped"],
        sources=[NewsSourceStatus(**s) for s in result["sources"]],
    )


@router.get("/event-study", response_model=NewsEventStudyResponse)
def get_news_event_study(
    seed_brain: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> NewsEventStudyResponse:
    result = NewsHistoryService(db=db).run_event_study(seed_brain=seed_brain)
    return NewsEventStudyResponse(
        studied_events=result["studied_events"],
        timeframe=result["timeframe"],
        groups=[EventStudyGroup(**g) for g in result["groups"]],
        seeded_nodes=result["seeded_nodes"],
    )

