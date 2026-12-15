# Changelog

## [Unreleased]
- Added an **exact-fit entry confluence gate** (`signals.confluence_gate`, default ON): after the decider mode picks a direction, ten fundamentals/SMC-ICT checks (HTF trend, M15 trend, market structure, premium/discount location, liquidity sweep, FVG, RSI momentum, volatility regime, session, news bias) are scored against live candles. Any core check (HTF trend / structure / premium-discount) fighting the direction blocks the entry (`CONFLUENCE_FIGHT`), and fewer than 4 aligned checks blocks as `CONFLUENCE_WEAK` — entries are never force-fit. The verdict is recorded on every directional signal's eligibility note. Also seeded 41 fundamentals/SMC-ICT knowledge nodes into the Second Brain (`scripts/seed_fundamentals.py`).
- Threshold-sweep guard: a direction whose best validation LCB expectancy is non-positive is now disabled (threshold 0.99, `disabled: true` in sweep details) instead of shipping the least-bad losing threshold (e.g. s260's sell 0.35 @ −0.27R caused constant live SELL signals). Signals page now overrides monitor/evaluate thresholds to buy=0.40/sell=0.40 for the currently approved model, and monitor status exposes the active thresholds + MT5 sync flag.
- Exposed the previously hardcoded RiskEngine knobs in the risk config API + Settings page: `max_entry_drift_atr` (default 0.35), `max_spread_atr_ratio` (0.20), and `cooldown_minutes` (240) — same effective defaults until edited. Raising `max_entry_drift_atr` (bounds 0–2.0×ATR) lets late signals execute after faster moves instead of `ENTRY_DRIFT_TOO_HIGH` rejections.
- Removed the Demo Trading "Use Second Brain Memory" toggle: winning-trade recording is now automatic/always-on (reconcile and manual closes harvest unconditionally; `harvest_wins()` still only stores profitable trades). The decider mode in Signals is the only brain-related choice; the legacy demo learning toggle endpoint/setting remain for compatibility and are ignored.
- Added **unified signal decider modes** (`AI_ONLY` / `BRAIN_ONLY` / `BOTH`, stored in `signals.engine_mode`, `GET/POST /signals/mode`, 3-way selector on the Signals page): one choice now drives signal generation *and* the execution-time recheck in `execute_signal()`. `BRAIN_ONLY` decides direction from Second Brain memory alone — context scenario recall first, then an aggregate past-win evidence fallback (≥10 wins/direction, ≥10% average-evidence edge, else HOLD) — while AI probabilities are still recorded but never vote. Legacy `signals.use_second_brain` is mirrored and the old toggle endpoint maps to `BOTH`/`AI_ONLY`. Also: manual demo closes now auto-harvest into the brain (like reconcile closes), backtest-win sessions are parsed from stored rules for recall, and the Signals-page monitor start now syncs MT5 candles (`sync_from_mt5: true`).
- Added **execution-time Second Brain recheck + exact win details**: `execute_signal()` re-confirms with the brain (toggle ON) before building SL/TP/lot and blocks with 409 on failure; harvested win scenarios now store exact details (symbol, times/hold, SL/TP distances, R:R, lot, realized R/PnL, signal probabilities/note, point-in-time M15 indicator snapshot, core `fingerprint` + `exact_text`) for demo and backtest wins, and recall scoring adds fingerprint-exact = 100 plus indicator agreement.
- Added **Second Brain scenario recall**: harvested winning trades now store a structured entry `scenario` (direction, model, timeframe, session, prices, spread, signal probabilities, point-in-time news) in node `Notes`; `BrainService.find_similar_wins()` scores past WIN trades against the current setup (0-100, opposite direction excluded, `>=50` counts as same scenario) and `SignalEngineService` records the recall verdict (`RECALL n=…` / `RECALL_NONE`) on signals before eligibility when the Second Brain filter is ON. Legacy `news_memory` nodes are reconstructed for recall; `/second-brain` inspector shows the saved scenario.

## [Phase 12] - 2026-12-12
- Added `NewsEvent` (`NewsEvents`) and `NewsHeadline` (`NewsHeadlines`) models with Alembic migration `0010_phase12_news_tables`.
- Implemented free-source news & macro ingestion (`backend/app/services/news/rss.py`, `calendar_loader.py`, `service.py`) covering FOMC calendar CSV, Federal Reserve RSS, FXStreet RSS, Kitco RSS, and GDELT DOC 2.0 with per-source error isolation.
- Added 10-year FRED macro/cross-asset backfill (`CPIAUCSL`, `PCEPILFE`, `PAYEMS`, `UNRATE`, `ICSA`, `DFII10`, `DGS10`, `DTWEXBGS`) and post-event `XAU/USD` reaction study (`backend/app/services/news/history.py`, `scripts/backfill_news_history.py`).
- Implemented deterministic XAU/USD News Bias Engine (`scoring.py`, `bias.py`) and `/api/v1/news/*` endpoints (`events`, `headlines`, `refresh`, `score`, `bias`, `backfill`, `event-study`).
- Added `/news` (**News Bias**) page (`frontend/src/pages/NewsPage.jsx`) with bias summary, 3-pillar confirmation, upcoming events, scored headlines, and historical event study table.
- Integrated **Second Brain News Memory** on winning demo trades (`DURING_NEWS` / `CONFIRMS` links + structured `news_memory` inspector card) and opt-in **News Trading Gate** (`OFF`, `BLACKOUT_ONLY`, `CONFLUENCE_ONLY`, `BIAS_STRICT`) in Auto Demo Trading (`DemoTradingPage.jsx`, `SignalMonitor`).

## [Phase 11] - 2026-12-12
- Added **Second Brain** (`BrainNodes` / `BrainLinks`, migration `0009_phase11_second_brain`, `/second-brain` page, `/api/v1/brain/*` endpoints) with strict wins-only gating (`>=30` trades, expectancy `> 0R`, PF `>= 1.0`), batch-loaded `harvest_wins()`, organized category-cluster layout, full-screen view, and **Use Second Brain Memory** auto-recording toggle in Auto Demo Trading.

## [Unreleased] - 2026-12-07
- Fixed MT5 candle sync: `fetch_rates_range` now passes naive datetimes (MT5 returns partial data for timezone-aware ranges), and incremental sync imports the tail from the terminal's live buffer via `fetch_latest_rates` so recent bars are no longer missed.
- Added live candle streaming: `GET /api/v1/market-data/stream` WebSocket pushes the forming XAU/USD bar from MT5 (`fetch_live_bars`), `openMarketDataStream()` in the frontend API client, and `CandlestickChart` now updates the last bar in place with a LIVE indicator on the Market Analysis page.
- Raising the training candle cap to 200,000 so the full 5-year history is used.
- Added unit/WebSocket tests covering naive range queries, forming-bar handling, and the live stream (56/56 Pytest passing, Ruff, Pyright, ESLint, 7/7 Vitest, Vite build).

## [Unreleased] - 2026-12-05
- Added live training progress: `TrainingService.run_training_sync()` now commits a `RUNNING` session up front and updates it to `COMPLETED` or `FAILED` (with `ErrorMessage` and `CompletedAtUTC`).
- `TrainingPage.jsx` now polls sessions/models every 5 s and renders `RUNNING` (spinner), `COMPLETED`, and `FAILED` states plus the failure message.
- Added `test_training_session_is_marked_failed_with_error_message` and isolated the signals integration test from pre-existing active models (53/53 Pytest passing).

## [Phase 10] - 2026-12-05
- Optimized the frontend with route-level code splitting (`React.lazy` + `Suspense`) and Vite vendor chunking (`react`, `charts`), shrinking the initial bundle.
- Added `GZipMiddleware` to the FastAPI app for compressed API and static responses.
- Added `app.core.frontend.mount_frontend()` so a single FastAPI process serves the built React SPA with client-side-routing fallback, a path-traversal guard, and a `404` guard for unknown `/api/*` paths.
- Added `scripts/run_local.ps1` (build-if-needed + launch) and `docs/RELEASE.md` (release, backup, rollback, and verification runbook).
- Added Phase 10 unit tests (`P10-TC-02`, `P10-TC-03`) and bumped the release version to `1.4.0`.
- Verified `52/52` backend Pytest tests, 0 Ruff errors, 0 Pyright errors, `7/7` frontend Vitest tests, ESLint (0 errors), and Vite production build, and updated Phase 10 docs.

## [Phase 9] - 2026-11-30
- Fixed code-hygiene items (`pyrightconfig.json`, `backend/app/**/__init__.py`, `ingestion.py` `_fetch_chunked` guard, `migrations/env.py` duplicate import cleanup).
- Created demo-account-only `MT5DemoExecutionAdapter` (`trading/execution/mt5_demo_adapter.py`) enforcing `ACCOUNT_TRADE_MODE_DEMO`, mandatory SL/TP, dynamic filling mode, and explicit position closing.
- Added `DemoTrade` model (`backend/app/models/demo_trading.py`) and applied Alembic migration `0008_phase9_demo_trades`.
- Implemented `DemoExecutionService` and `/api/v1/demo-trading/*` endpoints gated by Phase 6 `RiskService.validate_trade()`, with duplicate prevention, reconciliation, disconnection recovery, and demo performance reporting.
- Wired `SignalMonitor.run_cycle()` to execute eligible `BUY`/`SELL` signals through `DemoExecutionService` + `RiskService` and reconcile open positions only when `auto_trading_enabled` is manually enabled and Emergency Stop is inactive, with automatic Emergency Stop activation if a non-demo MT5 account is ever detected.
- Wired live demo account telemetry, manual auto-trading confirmation toggle, controlled single-signal demo execution, open position explicit close, reconciliation, and execution history into `DemoTradingPage.jsx`.
- Verified `50/50` backend Pytest tests (including `P9-TC-01`..`P9-TC-10`), 0 Ruff errors, `7/7` frontend Vitest tests, ESLint (0 errors), and Vite production build (`7.80s`), and updated Phase 9 docs.

## [Phase 8] - 2026-11-30
- Added `ai/inference/predictor.py` (`SignalPredictor`) for thresholded 3-class `BUY`/`SELL`/`HOLD` probability inference.
- Added `TradingSignal` model (`backend/app/models/signals.py`) and applied Alembic migration `0007_phase8_trading_signals` with idempotent uniqueness on `(SymbolID, ModelID, DecisionTimeframe, CandleOpenTimeUTC)`.
- Implemented signal-only `SignalEngineService`, `SignalMonitor` background poller, and `/api/v1/signals/*` endpoints (zero order submission).
- Wired live signals, probability bars, forward-testing metrics, and monitor controls into `SignalsPage.jsx` and `DashboardPage.jsx`.
- Verified `44/44` backend Pytest tests, 0 Ruff errors, `7/7` frontend Vitest tests, ESLint (0 errors), and Vite production build (`5.97s`), and updated Phase 8 docs.

## [Phase 7] - 2026-11-30
- Added `lightweight-charts`, `recharts`, `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, and `jsdom` to `frontend/package.json`.
- Implemented dark trading-terminal shell (`TerminalLayout.jsx`), full Phase 1–6 FastAPI client (`services/api.js`), Lightweight Charts `CandlestickChart`, Recharts `EquityCurveChart`, and shared status/state panels.
- Implemented all 8 pages (`Dashboard`, `Market Analysis`, `AI Training Center`, `Backtesting`, `Signals`, `Demo Trading`, `Analytics`, `Settings`) with honest Phase 8/9 unavailability guards.
- Verified ESLint (0 errors), Vitest (`7/7` passing), Vite production build, and backend regression checks (`41/41` Pytest passing, 0 Ruff errors), and updated Phase 7 docs.

## [Phase 6] - 2026-11-30
- Created independent fail-closed risk engine and position sizer under `trading/risk/` (`models.py`, `position_sizing.py`, `engine.py`) enforcing all 14 mandatory pre-trade checks and permanent prohibitions on live trading, martingale, and grid averaging.
- Added `RiskEvent` model (`backend/app/models/risk.py`) and applied Alembic migration `0006_phase6_risk_management`.
- Implemented persistent `RiskService` (`backend/app/services/risk/service.py`) and `/api/v1/risk/*` endpoints (config, emergency stop trigger/reset, dry-run validation, and `RiskEvents` audit log).
- Added unit and `GoldAI_DB` integration safety tests (`P6-TC-01` through `P6-TC-10`; 41/41 tests passing, 0 Ruff errors) and `docs/RISK_MANAGEMENT.md`.

## [Phase 5] - 2026-11-29
- Created isolated strategy & event-driven backtesting engine under `trading/strategies/` and `trading/backtesting/` (next-bar open fills, spread/slippage/commission accounting, conservative SL-first tie-breaking, gap-past-SL fills, risk-capped lot sizing, cost sensitivity, and run comparison).
- Added `BacktestRun` and `BacktestTrade` models (`backend/app/models/backtesting.py`) and applied Alembic migration `0005_phase5_backtesting`.
- Added `BacktestService` and `/api/v1/backtests/*` endpoints (`run`, `list`, `compare`, `sensitivity`, `detail`, `trades`).
- Added Phase 5 unit, reproducibility, cost-sensitivity, and `GoldAI_DB` integration tests (29/29 passing, 0 Ruff errors) and `docs/BACKTESTING.md`.

## [Phase 4] - 2026-11-29
- Added `scikit-learn`, `xgboost`, and `joblib` dependencies to `backend/requirements.txt`.
- Extended `backend/app/models/ai.py` (`TrainingSession`, `AIModel`) and applied Alembic migration `0004_phase4_ai_training` (`TrainingSessions`, `AIModels`).
- Created `ai/labeling/` (`triple_barrier.py`), `ai/training/` (`splits.py`, `trainer.py`), `ai/evaluation/` (`metrics.py`), and `ai/registry/` (`artifact_store.py`).
- Implemented `TrainingService` and `/api/v1/training/*` & `/api/v1/models/*` endpoints (non-blocking background training and manual-only model approval/rejection).
- Added model labeling, split/embargo, multi-scope training, and `GoldAI_DB` integration tests (23/23 passing, 0 Ruff errors) and Phase 4 docs.

## [Phase 3] - 2026-11-13
- Created `ai/features/` (`indicators.py`, `structure.py`, `synchronizer.py`, `pipeline.py`) with strictly causal indicator, swing-structure, session, regime, and point-in-time `M15`/`H1`/`H4`/`D1` synchronization.
- Added `FeatureSet` model and applied Alembic migration `0003_phase3_feature_sets`.
- Added `/api/v1/analysis/summary` and `/api/v1/analysis/features` read-only endpoints.
- Added indicator, future-data leakage, and integration tests (18/18 passing) and updated Phase 3 docs.

## [Phase 2] - 2026-11-13
- Added `MetaTrader5` and `pandas` dependencies.
- Created Phase 2 SQLAlchemy models and applied Alembic migration `0002_phase2_market_data` (`Brokers`, `TradingSymbols`, `MarketCandles`, `MarketTicks`, `DataImports`, `DataQualityIssues`).
- Implemented demo-enforced `MT5Client`, `CandleValidator`, and idempotent `MarketDataIngestionService`.
- Added `/api/v1/market-data/*` read-only and manual sync endpoints.
- Added unit, data-quality, and integration tests (14/14 passing) and Phase 2 documentation.

## [Phase 1] - 2026-11-13
- Initialized Git repository, `.gitignore`, and `.env.example`.
- Set up Python 3.12 virtual environment and FastAPI backend with `/api/v1/health` and `/api/v1/health/db`.
- Configured structured console and rotating file logging (`storage/logs/goldai.log`).
- Created `GoldAI_DB` on local SQL Server and applied Alembic migration `0001_phase1_foundation` (`AppSettings`, `SystemLogs`).
- Initialized React + Vite + Tailwind CSS + ESLint frontend shell connected to backend health endpoints.
- Added Phase 1 unit and integration tests and documentation.

