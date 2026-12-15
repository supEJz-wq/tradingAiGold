import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import engine, get_db
from app.main import app
from app.models.ai import AIModel, FeatureSet, TrainingSession
from app.models.backtesting import BacktestRun, BacktestTrade
from app.models.demo_trading import DemoTrade
from app.models.market_data import TradingSymbol
from app.models.news import NewsHeadline
from app.services.news.rss import compute_url_hash


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def test_second_brain_wins_only_gate_graph_and_harvest_on_goldai_db():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")

    try:
        graph = client.get("/api/v1/brain/graph")
        assert graph.status_code == 200
        assert "nodes" in graph.json() and "stats" in graph.json()
        assert graph.json()["stats"]["storage_bytes_estimate"] > 0
        assert graph.json()["stats"]["avg_node_bytes_estimate"] > 0

        # Wins-only gate: no evidence -> WIN is rejected.
        rejected = client.post(
            "/api/v1/brain/nodes",
            json={
                "title": f"Unproven idea {stamp}",
                "kind": "TECHNIQUE",
                "status": "WIN",
                "trade_count": 3,
                "expectancy_r": -0.4,
                "profit_factor": 0.7,
            },
        )
        assert rejected.status_code == 400
        assert "Only proven winners" in rejected.json()["detail"]

        # Proven winner saves into the brain.
        created = client.post(
            "/api/v1/brain/nodes",
            json={
                "title": f"London pullback {stamp}",
                "kind": "TECHNIQUE",
                "status": "WIN",
                "direction": "LONG",
                "timeframe": "M15",
                "session": "London",
                "rules_text": "Buy first M15 pullback to EMA21 in London with RSI 45-55.",
                "trade_count": 240,
                "win_rate": 0.52,
                "expectancy_r": 0.31,
                "profit_factor": 1.42,
                "source_type": "BACKTEST",
                "source_ref": f"manual-{stamp}",
            },
        )
        assert created.status_code == 201, created.text
        win_id = created.json()["brain_node_id"]

        candidate = client.post(
            "/api/v1/brain/nodes",
            json={
                "title": f"NY breakout idea {stamp}",
                "kind": "TECHNIQUE",
                "status": "CANDIDATE",
            },
        )
        assert candidate.status_code == 201, candidate.text
        cand_id = candidate.json()["brain_node_id"]

        link = client.post(
            "/api/v1/brain/links",
            json={
                "source_node_id": win_id,
                "target_node_id": cand_id,
                "relation": "COMBINES_WITH",
            },
        )
        assert link.status_code == 201, link.text
        link_id = link.json()["brain_link_id"]

        duplicate = client.post(
            "/api/v1/brain/links",
            json={
                "source_node_id": win_id,
                "target_node_id": cand_id,
                "relation": "COMBINES_WITH",
            },
        )
        assert duplicate.status_code == 400

        positioned = client.put(
            f"/api/v1/brain/nodes/{win_id}/position", json={"pos_x": 321.0, "pos_y": 222.0}
        )
        assert positioned.status_code == 200
        assert positioned.json()["pos_x"] == 321.0

        # Same strategy re-saved: weaker/equal evidence never duplicates or
        # replaces; only stronger evidence (more chance of winning) replaces.
        weaker = client.post(
            "/api/v1/brain/nodes",
            json={
                "title": f"London pullback {stamp}",
                "kind": "TECHNIQUE",
                "status": "WIN",
                "trade_count": 240,
                "win_rate": 0.52,
                "expectancy_r": 0.10,
                "profit_factor": 1.42,
                "source_type": "BACKTEST",
                "source_ref": f"manual-{stamp}",
            },
        )
        assert weaker.status_code == 201, weaker.text
        assert weaker.json()["brain_node_id"] == win_id
        assert weaker.json()["expectancy_r"] == 0.31  # kept saved stronger version

        stronger = client.post(
            "/api/v1/brain/nodes",
            json={
                "title": f"London pullback {stamp}",
                "kind": "TECHNIQUE",
                "status": "WIN",
                "trade_count": 480,
                "win_rate": 0.55,
                "expectancy_r": 0.55,
                "profit_factor": 1.9,
                "source_type": "BACKTEST",
                "source_ref": f"manual-{stamp}",
            },
        )
        assert stronger.status_code == 201, stronger.text
        assert stronger.json()["brain_node_id"] == win_id
        assert stronger.json()["expectancy_r"] == 0.55  # replaced: stronger evidence

        graph = client.get("/api/v1/brain/graph")
        titles = {n["title"] for n in graph.json()["nodes"]}
        assert f"London pullback {stamp}" in titles
        assert graph.json()["stats"]["win_count"] >= 1

        # Harvest: only the profitable backtest (and winning model) are saved.
        symbol = db.scalar(select(TradingSymbol).limit(1))
        if symbol is not None:
            win_run = BacktestRun(
                SymbolID=symbol.SymbolID,
                StrategyName=f"brain_test_winner_{stamp}",
                DatasetVersion="brain-test",
                StartUTC=_now(),
                EndUTC=_now(),
                InitialBalance=Decimal("10000"),
                FinalBalance=Decimal("11200"),
                ConfigJSON=json.dumps({"risk_per_trade_pct": 0.0025}),
                MetricsJSON=json.dumps(
                    {
                        "trade_count": 180,
                        "win_rate": 0.5,
                        "expectancy": 6.5,
                        "profit_factor": 1.6,
                        "net_return_pct": 12.0,
                    }
                ),
                EquityCurveJSON="[]",
                Status="COMPLETED",
            )
            db.add(win_run)
            lose_run = BacktestRun(
                SymbolID=symbol.SymbolID,
                StrategyName=f"brain_test_loser_{stamp}",
                DatasetVersion="brain-test",
                StartUTC=_now(),
                EndUTC=_now(),
                InitialBalance=Decimal("10000"),
                FinalBalance=Decimal("9000"),
                ConfigJSON=json.dumps({"risk_per_trade_pct": 0.0025}),
                MetricsJSON=json.dumps(
                    {
                        "trade_count": 190,
                        "win_rate": 0.4,
                        "expectancy": -5.0,
                        "profit_factor": 0.8,
                        "net_return_pct": -10.0,
                    }
                ),
                EquityCurveJSON="[]",
                Status="COMPLETED",
            )
            db.add(lose_run)
            db.flush()
            trade_time = _now()
            # Unique price/time signature so this test never collides with prior harvests.
            unique_offset = Decimal(str((int(stamp[-6:]) % 500) + 1)) / Decimal("100")
            db.add(
                BacktestTrade(
                    RunID=win_run.RunID,
                    Direction="BUY",
                    SignalTimeUTC=trade_time - timedelta(minutes=15),
                    EntryTimeUTC=trade_time,
                    ExitTimeUTC=trade_time + timedelta(minutes=30),
                    EntryPrice=Decimal("2600.00000") + unique_offset,
                    ExitPrice=Decimal("2612.00000") + unique_offset,
                    StopLossPrice=Decimal("2595.00000") + unique_offset,
                    TakeProfitPrice=Decimal("2615.00000") + unique_offset,
                    LotSize=Decimal("0.0500"),
                    SpreadCost=Decimal("0.5000"),
                    SlippageCost=Decimal("0.1000"),
                    CommissionCost=Decimal("0.3500"),
                    GrossPnL=Decimal("60.0000"),
                    NetPnL=Decimal("59.0500"),
                    ExitReason="TAKE_PROFIT",
                )
            )
            db.flush()

            feature_set = FeatureSet(
                Version=f"brain-test-{stamp}", FeatureListJSON="[]"
            )
            db.add(feature_set)
            db.flush()
            session_row = TrainingSession(
                SymbolID=symbol.SymbolID,
                FeatureSetID=feature_set.FeatureSetID,
                ModelType="xgboost",
                FeatureScope="MTF",
                DatasetVersion="brain-test",
                TrainStartUTC=_now(),
                TrainEndUTC=_now(),
                ValStartUTC=_now(),
                ValEndUTC=_now(),
                TestStartUTC=_now(),
                TestEndUTC=_now(),
                HyperparametersJSON="{}",
                MetricsJSON=json.dumps(
                    {
                        "test_thresholded": {
                            "trade_count": 320,
                            "win_rate": 0.47,
                            "expectancy_r": 0.22,
                            "profit_factor": 1.35,
                            "net_return_r": 70.4,
                        }
                    }
                ),
                Status="COMPLETED",
            )
            db.add(session_row)
            db.flush()
            model_row = AIModel(
                SessionID=session_row.SessionID,
                FeatureSetID=feature_set.FeatureSetID,
                ModelName=f"Brain Test Model {stamp}",
                ModelVersion=f"brain_test_model_{stamp}",
                ModelType="xgboost",
                FeatureScope="MTF",
                ArtifactPath="/tmp/brain-test.joblib",
                MetricsJSON=session_row.MetricsJSON,
                ApprovalStatus="APPROVED",
                IsActive=False,
            )
            db.add(model_row)
            db.commit()

            harvested = client.post("/api/v1/brain/harvest")
            assert harvested.status_code == 200, harvested.text
            payload = harvested.json()
            assert any(
                d["source"] == "BACKTEST" and d["ref"] == f"backtest-{win_run.RunID}"
                for d in payload["details"]
            )
            assert not any(
                d["source"] == "BACKTEST" and d["ref"] == f"backtest-{lose_run.RunID}"
                for d in payload["details"]
            )

            graph = client.get("/api/v1/brain/graph")
            by_title = {n["title"]: n for n in graph.json()["nodes"]}
            bt_node = by_title[f"Backtest #{win_run.RunID} brain_test_winner_{stamp}"]
            assert bt_node["status"] == "WIN"
            assert bt_node["expectancy_r"] > 0
            model_node = by_title[f"AI Model brain_test_model_{stamp}"]
            assert model_node["status"] == "WIN"
            assert model_node["expectancy_r"] == 0.22

            # Winning trades are harvested as TRADE satellites and counted.
            assert payload["winning_trades_created"] >= 1
            graph = client.get("/api/v1/brain/graph")
            assert graph.json()["stats"]["winning_trade_count"] >= 1

            # Harvest is idempotent: same strategies are skipped (not weaker
            # replacements, no duplicates, no new trade satellites).
            again = client.post("/api/v1/brain/harvest")
            assert again.status_code == 200
            refs = {d["ref"]: d["created"] for d in again.json()["details"]}
            assert refs.get(f"backtest-{win_run.RunID}") is False
            assert again.json()["winning_trades_created"] == 0
            assert again.json()["updated_nodes"] == 0
            assert again.json()["skipped_weaker"] >= 1

            # Winning demo trade memorizes point-in-time news context + DURING_NEWS/CONFIRMS links.
            entry_time = _now()
            hl_url = f"https://example.com/news-memory-{stamp}"
            db.add(
                NewsHeadline(
                    URLHash=compute_url_hash(hl_url),
                    PublishedAtUTC=entry_time - timedelta(minutes=20),
                    FetchedAtUTC=entry_time - timedelta(minutes=15),
                    Title="Gold rallies on cooler US CPI and dovish Fed expectations",
                    Summary="Weaker dollar lifts XAU/USD.",
                    URL=hl_url,
                    Source="fxstreet_news",
                    RelevanceScore=0.90,
                    SentimentScore=0.75,
                    Bias="BUY",
                    DecayHalfLifeMinutes=120,
                    ScoredBy="RULES",
                )
            )
            demo_trade = DemoTrade(
                SymbolID=symbol.SymbolID,
                ModelVersion=f"news_mem_model_{stamp}",
                IdempotencyKey=f"news-mem-{stamp}",
                Direction="BUY",
                RequestedLotSize=Decimal("0.0500"),
                FilledLotSize=Decimal("0.0500"),
                RequestedPrice=Decimal("2600.00000"),
                ExecutedPrice=Decimal("2600.00000"),
                StopLossPrice=Decimal("2595.00000"),
                TakeProfitPrice=Decimal("2610.00000"),
                ClosePrice=Decimal("2608.00000"),
                RealizedPnL=Decimal("40.0000"),
                ExecutionStatus="CLOSED",
                ReconciliationStatus="RECONCILED",
                OpenedAtUTC=entry_time,
                ClosedAtUTC=entry_time + timedelta(minutes=15),
            )
            db.add(demo_trade)
            db.flush()

            mem_harvest = client.post("/api/v1/brain/harvest")
            assert mem_harvest.status_code == 200, mem_harvest.text
            mem_graph = client.get("/api/v1/brain/graph").json()
            demo_node = next(
                n
                for n in mem_graph["nodes"]
                if n["source_ref"] == f"demo-trade-{demo_trade.DemoTradeID}"
            )
            assert demo_node["notes"] is not None
            notes_data = json.loads(demo_node["notes"])
            assert notes_data["type"] == "news_memory"
            assert notes_data["bias"] == "BUY"
            # Structured scenario snapshot for future recall matching.
            assert notes_data["scenario"]["direction"] == "BUY"
            assert notes_data["scenario"]["timeframe"] == "M15"
            assert notes_data["scenario"]["session"] is not None
            assert notes_data["scenario"]["news"]["bias"] == "BUY"
            assert notes_data["scenario"]["model_version"].startswith("news_mem_model_")
            # Exact entry details saved with the win.
            assert notes_data["scenario"]["symbol"] == symbol.SymbolName
            assert notes_data["scenario"]["realized_r"] == 1.6
            assert notes_data["scenario"]["realized_pnl"] == 40.0
            assert notes_data["scenario"]["sl_distance"] == 5.0
            assert notes_data["scenario"]["tp_distance"] == 10.0
            assert notes_data["scenario"]["risk_reward_ratio"] == 2.0
            assert notes_data["scenario"]["lot_size"] == 0.05
            assert notes_data["scenario"]["hold_minutes"] == 15.0
            assert notes_data["scenario"]["entry_price"] == 2600.0
            assert "indicators" in notes_data["scenario"]
            assert len(notes_data["scenario"]["fingerprint"]) == 16
            assert "BUY" in notes_data["scenario"]["exact_text"]
            assert "aligned" in demo_node["tags"]
            assert any(
                link["source_node_id"] == demo_node["brain_node_id"]
                and link["relation"] == "DURING_NEWS"
                for link in mem_graph["links"]
            )
            assert any(
                link["source_node_id"] == demo_node["brain_node_id"]
                and link["relation"] == "CONFIRMS"
                for link in mem_graph["links"]
            )

        deleted_link = client.delete(f"/api/v1/brain/links/{link_id}")
        assert deleted_link.status_code == 204

        deleted = client.delete(f"/api/v1/brain/nodes/{cand_id}")
        assert deleted.status_code == 204
        graph = client.get("/api/v1/brain/graph")
        assert all(n["brain_node_id"] != cand_id for n in graph.json()["nodes"])
    finally:
        app.dependency_overrides.clear()
        db.close()
        transaction.rollback()
        connection.close()
