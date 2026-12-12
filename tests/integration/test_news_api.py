from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database.session import engine, get_db
from app.main import app
from app.models.news import NewsEvent, NewsHeadline
from app.services.execution.service import DemoExecutionService
from app.services.news.rss import compute_url_hash


def test_news_phase1_endpoints_and_idempotent_refresh_on_goldai_db():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    try:
        # Refresh without remote network calls imports bundled FOMC CSV idempotently.
        r1 = client.post("/api/v1/news/refresh?fetch_remote=false")
        assert r1.status_code == 200, r1.text
        data1 = r1.json()
        assert "sources" in data1
        assert data1["sources"][0]["source"] == "fomc_csv"

        r2 = client.post("/api/v1/news/refresh?fetch_remote=false")
        assert r2.status_code == 200, r2.text
        assert r2.json()["events_created"] == 0

        events_res = client.get("/api/v1/news/events?limit=20")
        assert events_res.status_code == 200

        # Insert a headline and confirm GET /news/headlines returns it.
        url = "https://example.com/phase1-news-test"
        db.add(
            NewsHeadline(
                URLHash=compute_url_hash(url),
                PublishedAtUTC=datetime.now(timezone.utc).replace(tzinfo=None),
                FetchedAtUTC=datetime.now(timezone.utc).replace(tzinfo=None),
                Title="Phase 1 test headline",
                Summary="Test summary",
                URL=url,
                Source="kitco_gold",
                RelevanceScore=0.0,
                SentimentScore=0.0,
                Bias="NEUTRAL",
                DecayHalfLifeMinutes=120,
                ScoredBy="UNSCORED",
            )
        )
        db.flush()

        hl_res = client.get("/api/v1/news/headlines?source=kitco_gold&limit=10")
        assert hl_res.status_code == 200
        assert any(h["url"] == url for h in hl_res.json())

        # Phase 2: score unscored headlines and read /news/bias snapshot.
        score_res = client.post("/api/v1/news/score?rescore_all=false")
        assert score_res.status_code == 200, score_res.text
        assert score_res.json()["scored_count"] >= 1

        bias_res = client.get("/api/v1/news/bias?lookback_hours=72")
        assert bias_res.status_code == 200, bias_res.text
        bias = bias_res.json()
        assert bias["symbol"] == "XAUUSD"
        assert bias["bias"] in ("BUY", "SELL", "NEUTRAL")
        assert "pillars" in bias and len(bias["pillars"]) == 3

        # Phase 4: News trading gate modes on DemoExecutionService & API.
        mode_res = client.post("/api/v1/demo-trading/news-mode", json={"mode": "CONFLUENCE_ONLY"})
        assert mode_res.status_code == 200, mode_res.text
        assert mode_res.json()["news_trading_mode"] == "CONFLUENCE_ONLY"

        exec_svc = DemoExecutionService(db=db)
        # Future timestamp isolates the gate test from real historical NewsEvents in GoldAI_DB.
        now = datetime(2099, 1, 1, 12, 0, 0)
        bull_url = "https://example.com/gate-bullish"
        db.add(
            NewsHeadline(
                URLHash=compute_url_hash(bull_url),
                PublishedAtUTC=now - timedelta(minutes=10),
                FetchedAtUTC=now - timedelta(minutes=8),
                Title="Cooler CPI lifts Fed rate cut bets, gold rallies",
                Summary="Weaker dollar supports XAU/USD.",
                URL=bull_url,
                Source="fxstreet_news",
                RelevanceScore=0.95,
                SentimentScore=0.80,
                Bias="BUY",
                DecayHalfLifeMinutes=120,
                ScoredBy="RULES",
            )
        )
        db.flush()

        allowed_buy, _ = exec_svc.evaluate_news_gate("BUY", now_utc=now)
        allowed_sell, sell_reason = exec_svc.evaluate_news_gate("SELL", now_utc=now)
        assert allowed_buy is True
        assert allowed_sell is False
        assert "conflict" in sell_reason.lower()

        exec_svc.set_news_trading_mode("BLACKOUT_ONLY")
        db.add(
            NewsEvent(
                EventKey="gate-test-high-1",
                EventTimeUTC=now + timedelta(minutes=10),
                Currency="USD",
                Title="US CPI Test Release",
                Impact="HIGH",
                Bias="NEUTRAL",
                Source="test",
                CreatedAtUTC=now,
                UpdatedAtUTC=now,
            )
        )
        db.flush()
        allowed_blackout, blackout_reason = exec_svc.evaluate_news_gate("BUY", now_utc=now)
        assert allowed_blackout is False
        assert "blackout" in blackout_reason.lower() or "high impact" in blackout_reason.lower()

        # Phase 1.5: Offline backfill & event-study endpoints.
        bf_res = client.post("/api/v1/news/backfill?years=10&fetch_fred=false&fetch_cot=false")
        assert bf_res.status_code == 200, bf_res.text
        assert bf_res.json()["years"] == 10

        study_res = client.get("/api/v1/news/event-study?seed_brain=false")
        assert study_res.status_code == 200, study_res.text
        assert "studied_events" in study_res.json()
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()

