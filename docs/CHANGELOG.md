# Changelog

## [Phase 9] - 2026-11-30
- Fixed code-hygiene items (`pyrightconfig.json`, `backend/app/**/__init__.py`, `ingestion.py` `_fetch_chunked` guard, `migrations/env.py` duplicate import cleanup).
- Created demo-account-only `MT5DemoExecutionAdapter` (`trading/execution/mt5_demo_adapter.py`) enforcing `ACCOUNT_TRADE_MODE_DEMO`, mandatory SL/TP, dynamic filling mode, and explicit position closing.
- Added `DemoTrade` model (`backend/app/models/demo_trading.py`) and applied Alembic migration `0008_phase9_demo_trades`.
- Implemented `DemoExecutionService` and `/api/v1/demo-trading/*` endpoints gated by Phase 6 `RiskService.validate_trade()`, with duplicate prevention, reconciliation, disconnection recovery, and demo performance reporting.
- Wired live demo account telemetry, manual auto-trading confirmation toggle, open position explicit close, reconciliation, and execution history into `DemoTradingPage.jsx`.
- Verified `48/48` backend Pytest tests, 0 Ruff errors, `7/7` frontend Vitest tests, ESLint (0 errors), and Vite production build (`5.09s`), and updated Phase 9 docs.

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

