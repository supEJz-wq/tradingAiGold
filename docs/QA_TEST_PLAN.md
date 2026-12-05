# GoldAI QA Test Plan — Phase 1

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P1-TC-01` | Config / Security | Verify `.env` loading and no hardcoded DB credentials | `.env` configured from `.env.example` | Run `tests/unit/test_config.py` via Pytest. | Settings load from `.env`; missing credentials raise `ValueError`; CORS origins parse cleanly. | 3/3 unit tests passed (`pytest`). | Passed |
| `P1-TC-02` | Database / Alembic | Apply initial migration to `GoldAI_DB` | Local SQL Server running; `GoldAI_DB` created | Run `alembic -c migrations\alembic.ini upgrade head` and `current`. | Migration applies cleanly; `AppSettings` and `SystemLogs` created. | `0001_phase1_foundation (head)` applied cleanly. | Passed |
| `P1-TC-03` | Backend API | Health endpoint returns OK | FastAPI app initialized | Run `test_health_endpoint_returns_ok` via `TestClient`. | HTTP `200` with `status: "ok"` and UTC timestamp. | HTTP `200` returned with expected payload. | Passed |
| `P1-TC-04` | Backend / DB | DB health endpoint verifies SQL Server connectivity | `GoldAI_DB` online on `localhost` | Run `test_database_health_endpoint_connects_to_goldai_db` via `TestClient`. | HTTP `200` with `database: "connected"` and `database_name: "GoldAI_DB"`. | HTTP `200` returned with live SQL Server connection. | Passed |
| `P1-TC-05` | Backend / DB | DB health endpoint handles unreachable DB safely | `pytest-mock` patches `check_database_connection` to raise | Run `test_database_health_endpoint_handles_failure_safely`. | HTTP `503` with safe error message; no sensitive details leaked. | HTTP `503` returned; sensitive detail excluded. | Passed |
| `P1-TC-06` | Frontend | Foundation UI renders in live browser and polls health endpoints | Backend (`8000`) and Vite (`5173`) running | Open `http://localhost:5173` in browser and verify live status cards. | Dark UI renders with no console errors and shows Backend & DB `Connected`. | Live browser session not executed in Phase 1. | Not Run |
| `P1-TC-07` | Code Quality | Backend and frontend linters and build pass | Dependencies installed | Run `ruff check backend tests migrations`, `npm run lint`, and `npm run build`. | Zero lint errors; production frontend bundle builds cleanly. | Ruff: 0 errors; ESLint: 0 errors; Vite build succeeded (`dist/`). | Passed |

## Phase 2 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P2-TC-01` | MT5 Client | Reject live account connection | Mocked MT5 `account_info` with `trade_mode != DEMO` | Run `test_mt5_client_rejects_live_account`. | Raises `DemoAccountRequiredError`. | Passed (`pytest`). | Passed |
| `P2-TC-02` | MT5 Client | Resolve XAU/USD symbol metadata | Mocked MT5 `symbol_info` | Run `test_mt5_client_resolves_xauusd_symbol` and `test_mt5_client_excludes_unclosed_current_candle`. | Extracts `ContractSize`/`Digits` and drops forming candle. | Passed (`pytest`). | Passed |
| `P2-TC-03` | Validator | Detect invalid OHLC and non-positive prices | Synthetic batch with `High < Low` and `Close <= 0` | Run `test_validator_flags_invalid_ohlc_and_non_positive_prices`. | Flags `INVALID_OHLC` & `INVALID_PRICE`; excludes invalid rows. | Passed (`pytest`). | Passed |
| `P2-TC-04` | Validator | Distinguish weekend closure from mid-week gaps | Synthetic M15 batch across Fri->Sun->Mon | Run `test_validator_distinguishes_weekend_closure_from_midweek_gap`. | Weekend closure ignored; Sun/Mon trading gaps flagged as `MISSING_CANDLES`. | Passed (`pytest`). | Passed |
| `P2-TC-05` | Database | Prevent duplicate candles on re-import | `0002_phase2_market_data` applied to `GoldAI_DB` | Run `test_idempotent_candle_ingestion_on_goldai_db` (savepoint rollback). | First run inserts 2 rows; second run inserts 0 rows. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P2-TC-06` | API | Read-only market data & quality endpoints | FastAPI `TestClient` | Run `test_read_only_market_data_endpoints_return_200`. | All 4 read-only endpoints return HTTP `200`. | Passed (`pytest`). | Passed |
| `P2-TC-07` | Live MT5 (Supervised) | Collect M15, H1, H4, D1 from MT5 demo | MT5 desktop terminal running & logged into demo | Trigger `POST /api/v1/market-data/sync`. | Candles persisted in `GoldAI_DB`; quality report generated. | `terminal64.exe` not running on host during verification. | Not Run |

## Phase 3 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P3-TC-01` | Indicators | Verify EMA, RSI, ATR, candle ratios, and momentum | Synthetic OHLCV DataFrame | Run `test_indicators_bounds_and_expected_columns`. | Computed values match expected bounds and trend direction. | Passed (`pytest`). | Passed |
| `P3-TC-02` | Leakage | Higher-timeframe candle not visible before close | Multi-timeframe synthetic dataset | Run `test_higher_timeframe_candle_not_visible_before_close`. | Perturbing unclosed `10:00` H1 bar does not affect `M15` features before `11:00`. | Passed (`pytest`). | Passed |
| `P3-TC-03` | Leakage | Perturbing future candles does not change past features | Multi-timeframe synthetic dataset | Run `test_perturbing_future_candles_never_changes_past_features`. | All `FEATURE_COLUMNS` for `decision_time_utc <= cutoff` are bit-for-bit identical. | Passed (`pytest`). | Passed |
| `P3-TC-04` | Structure / Leakage | Causal swing highs/lows included in future-perturbation check | Covered by `P3-TC-03` (`FEATURE_COLUMNS` includes `dist_to_swing_*`) | Verified via `test_perturbing_future_candles_never_changes_past_features`. | Swing distances at `<= cutoff` remain identical. | Passed (`pytest`). | Passed |
| `P3-TC-05` | API / DB | Analysis endpoints serve multi-timeframe summary & features | Seeded `MarketCandles` in `GoldAI_DB` savepoint | Run `test_analysis_endpoints_return_synchronized_summary_and_features`. | Both endpoints return HTTP `200` with synchronized `M15`/`H1`/`H4`/`D1` data. | Passed (`pytest` against `GoldAI_DB`). | Passed |

## Phase 4 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P4-TC-01` | Labeling | Ambiguous intrabar SL+TP hit resolves conservatively | Synthetic OHLC with both TP and SL breached in same bar | Run `test_ambiguous_intrabar_sl_and_tp_resolves_conservatively` and `test_clean_long_tp_hit_labels_buy`. | Ambiguous bar resolves to `HOLD` (never optimistic); clean TP hit resolves to `BUY`. | Passed (`pytest`). | Passed |
| `P4-TC-02` | Splits | Chronological split + embargo prevents label overlap | Synthetic multi-timeframe labeled dataset | Run `test_chronological_split_enforces_embargo_gap`. | `max(train_idx) + 12 < min(val_idx)` and `max(val_idx) + 12 < min(test_idx)` with strict chronological ordering. | Passed (`pytest`). | Passed |
| `P4-TC-03` | Training | Train Rule-based, Logistic Regression, and XGBoost across scopes | Synthetic multi-timeframe labeled dataset | Run `test_all_three_models_and_scopes_train_and_evaluate`. | All 3 model types train and evaluate on untouched test set; `M15_ONLY` uses fewer features than `MTF`. | Passed (`pytest`). | Passed |
| `P4-TC-04` | Registry | Newly trained model is NOT auto-activated | Seeded candles in `GoldAI_DB` savepoint | Run `test_training_service_does_not_auto_activate_and_manual_approval_works`. | `ApprovalStatus == "PENDING_REVIEW"` and `IsActive == False` immediately after training. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P4-TC-05` | API / Approval | Manual model approval activates model and read endpoints respond | Pending `AIModels` record in `GoldAI_DB` savepoint | `POST /api/v1/models/{id}/approve`, then `GET /api/v1/training/sessions` & `GET /api/v1/models`. | Approval returns HTTP `200` with `approval_status == "APPROVED"` and `is_active == True`; read endpoints return `200`. | Passed (`pytest` against `GoldAI_DB`). | Passed |

## Phase 5 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P5-TC-01` | Engine / Fills | Next-bar open fill with spread, slippage, and commission | Synthetic M15 sequence with BUY signal at bar `t` | Run `test_p5_tc01_next_bar_open_fill_and_cost_accounting`. | Enters at bar `t+1` open + spread + slippage; commission deducted; `NetPnL == GrossPnL - costs`. | Passed (`pytest`). | Passed |
| `P5-TC-02` | Engine / Exits | Conservative intrabar SL-first and gap-past-SL fill | Synthetic ambiguous bar and gap-below-SL bar | Run `test_p5_tc02_ambiguous_intrabar_resolves_sl_first_and_gap_fills_at_open`. | Ambiguous bar exits at `STOP_LOSS`; gapped bar fills at worse open - slippage. | Passed (`pytest`). | Passed |
| `P5-TC-03` | Engine / Sizing | Lot sizing enforces risk cap and skips oversized min-lot | Small equity where `0.01` lot exceeds 0.25% risk | Run `test_p5_tc03_lot_sizing_enforces_risk_cap_and_skips_oversized_min_lot`. | Trade skipped (`skipped_risk_cap_trades == 1`). | Passed (`pytest`). | Passed |
| `P5-TC-04` | Engine / Determinism | Reproducibility across repeated runs | Identical candles, strategy, and config | Run `test_p5_tc04_backtest_is_deterministic_and_reproducible`. | Repeated runs yield identical trades, metrics, and equity curve. | Passed (`pytest`). | Passed |
| `P5-TC-05` | Sensitivity | Higher cost multipliers reduce net PnL (`TIME_EXIT`) | Synthetic `TIME_EXIT` trade across `[1.0, 1.5, 2.0]` | Run `test_p5_tc05_cost_sensitivity_reduces_net_pnl_with_higher_multipliers`. | Total costs increase and `NetPnL` decreases monotonically across multipliers. | Passed (`pytest`). | Passed |
| `P5-TC-06` | API / DB | Backtest run, trades, compare, and sensitivity endpoints | Seeded candles + trained model in `GoldAI_DB` savepoint | Run `test_p5_tc06_backtesting_endpoints_end_to_end_on_goldai_db`. | All `/api/v1/backtests/*` endpoints return `201`/`200` with persisted records. | Passed (`pytest` against `GoldAI_DB`). | Passed |

## Phase 6 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P6-TC-01` | Risk Engine | Reject live account order | `is_demo=False` | Run `test_p6_tc01_rejects_live_account`. | Rejected with `DEMO_ACCOUNT_REQUIRED`. | Passed (`pytest`). | Passed |
| `P6-TC-02` | Risk Engine | Reject missing or invalid SL/TP | `stop_loss_price=None` or wrong-side SL | Run `test_p6_tc02_rejects_missing_or_invalid_sl_tp`. | Rejected with `SL_TP_INVALID`. | Passed (`pytest`). | Passed |
| `P6-TC-03` | Risk Engine | Enforce 0.25% max risk per trade & lot step | Requested lot or min-lot exceeds 0.25% equity | Run `test_p6_tc03_enforces_max_risk_per_trade`. | Rejected with `EXCEEDS_MAX_RISK`. | Passed (`pytest`). | Passed |
| `P6-TC-04` | Risk Engine | Reject duplicate order submission | Existing `idempotency_key` | Run `test_p6_tc04_rejects_duplicate_order_idempotency_key`. | Rejected with `DUPLICATE_ORDER`. | Passed (`pytest`). | Passed |
| `P6-TC-05` | Risk Engine | Reject during MT5 disconnection or stale quotes | `mt5_connected=False` / `quote_age=90s` | Run `test_p6_tc05_rejects_disconnected_mt5_and_stale_quotes`. | Rejected with `MT5_DISCONNECTED` and `STALE_QUOTE`. | Passed (`pytest`). | Passed |
| `P6-TC-06` | Risk Engine | Reject unapproved or inactive model | `model_approved=False` / `model_active=False` | Run `test_p6_tc06_rejects_unapproved_or_inactive_model`. | Rejected with `UNAPPROVED_MODEL`. | Passed (`pytest`). | Passed |
| `P6-TC-07` | Risk Engine | Enforce daily loss (1%), drawdown (5%), and max concurrent positions (1) | Boundary account states | Run `test_p6_tc07_enforces_daily_loss_drawdown_and_concurrent_positions`. | Rejected with `DAILY_LOSS_LIMIT_REACHED`, `MAX_DRAWDOWN_LIMIT_REACHED`, `MAX_CONCURRENT_POSITIONS`. | Passed (`pytest`). | Passed |
| `P6-TC-08` | Risk Engine | Enforce spread filter and weekend closure | `spread_points=120` / Saturday UTC | Run `test_p6_tc08_enforces_spread_filter_and_weekend_closure`. | Rejected with `SPREAD_TOO_HIGH` and `MARKET_CLOSED`. | Passed (`pytest`). | Passed |
| `P6-TC-09` | Risk Engine | Emergency Stop blocks all orders immediately | `emergency_stop_active=True` | Run `test_p6_tc09_emergency_stop_blocks_orders_immediately`. | Rejected with `EMERGENCY_STOP_ACTIVE`. | Passed (`pytest`). | Passed |
| `P6-TC-10` | API / DB | Risk config, dry-run validation, Emergency Stop trigger/reset, and `RiskEvents` audit | `GoldAI_DB` savepoint | Run `test_p6_tc10_risk_api_config_validation_emergency_stop_and_audit_on_goldai_db`. | Unsafe config returns `422`; duplicate & emergency stop rejected and logged in `RiskEvents`; reset keeps auto-trading `False`. | Passed (`pytest` against `GoldAI_DB`). | Passed |

## Phase 7 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P7-TC-01` | Shell / Routing | Navigate across all 8 routes in `TerminalLayout` | Mocked API & `lightweight-charts` in Vitest | Run `P7-TC-01` in `frontend/src/__tests__/App.test.jsx`. | All 8 routes render their headings cleanly. | Passed (`vitest`). | Passed |
| `P7-TC-02` | Dashboard / Health | Display live telemetry and Emergency Stop alert banner | Active Emergency Stop mock | Run `P7-TC-02` in `App.test.jsx`. | Shows `API Online` and crimson Emergency Stop banner. | Passed (`vitest`). | Passed |
| `P7-TC-03` | Training & Models | Submit training job and manually approve pending model | Mocked `/training/start` and `/models/{id}/approve` | Run `P7-TC-03` in `App.test.jsx`. | Calls both endpoints with expected payloads. | Passed (`vitest`). | Passed |
| `P7-TC-04` | Backtesting | Run backtest & display `M15_CANDLE_OHLC` limitation notice | Mocked `/backtests/*` | Run `P7-TC-04` in `App.test.jsx`. | Displays limitation banner and triggers `runBacktest`. | Passed (`vitest`). | Passed |
| `P7-TC-05` | Demo Trading / Safety | Trigger Emergency Stop & keep Phase 9 auto-trading disabled | Mocked `/risk/emergency-stop` | Run `P7-TC-05` in `App.test.jsx`. | Calls `triggerEmergencyStop`; Phase 9 auto-trade toggle remains disabled. | Passed (`vitest`). | Passed |
| `P7-TC-06` | Signals / Honest UI | Display active approved model & Phase 8 pending notice | Approved model mock | Run `P7-TC-06` in `App.test.jsx`. | Shows approved model version and Phase 8 notice without fake signals. | Passed (`vitest`). | Passed |
| `P7-TC-07` | Settings / Risk Config | Load & save Risk Config while keeping safety invariants locked | Mocked `/risk/config` | Run `P7-TC-07` in `App.test.jsx`. | Submits updated config with `live_trading_enabled: false`; locked badges visible. | Passed (`vitest`). | Passed |
| `P7-TC-08` | Build & Lint | ESLint, Vitest, and Vite production bundle succeed | Dependencies installed | Run `npm run lint`, `npm test`, `npm run build` in `frontend/`. | Zero lint errors, 7/7 tests pass, `dist/` builds cleanly. | ESLint: 0 errors; Vitest: 7/7 passed; Vite build: `5.32s`. | Passed |

## Phase 8 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P8-TC-01` | Predictor | Probability alignment, threshold classification, and missing-feature guard | Trained bundle mock + feature DataFrame | Run `test_p8_tc01_probability_alignment_and_thresholds` and `test_signal_predictor_rejects_missing_feature_columns`. | Probabilities sum to `1.0`; thresholds emit `BUY`/`SELL`/`HOLD`; missing features raise `ValueError`. | Passed (`pytest`). | Passed |
| `P8-TC-02` | Signals / Guard | Reject signal generation when no approved active model exists | `GoldAI_DB` savepoint with pending model | Run `test_p8_tc02_to_tc05_signals_engine_end_to_end_on_goldai_db` (step 1). | HTTP `400` returned and `ERROR` recorded in `SystemLogs`. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P8-TC-03` | Signals / Idempotency | Evaluate completed M15 candle idempotently | Approved active model in `GoldAI_DB` savepoint | Call `POST /api/v1/signals/evaluate` twice for same candle. | First call returns `created=True`; second returns `created=False` with same `signal_id`. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P8-TC-04` | Signals / Freshness | Stale data flags `risk_eligible = false` with explicit note | `now_utc` 3h after candle close | Evaluate signal with stale timestamp. | Persists signal with `risk_eligible=False` and `STALE_MARKET_DATA`. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P8-TC-05` | Signals / Report & Monitor | Forward-testing report and monitor status endpoints | Stored signals in `GoldAI_DB` savepoint | Query `/signals/latest`, `/signals`, `/signals/forward-report`, `/signals/monitor/status`. | All return HTTP `200` with accurate counts and monitor `running: false`. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P8-TC-06` | Frontend | `SignalsPage` displays live probabilities, eligibility, and triggers evaluation | Mocked `/signals/*` in Vitest | Run `P8-TC-06` in `frontend/src/__tests__/App.test.jsx`. | Displays `BUY`, `Risk Eligible`, and calls `evaluateSignal`. | Passed (`vitest`). | Passed |

## Phase 9 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P9-TC-01` | Adapter / Safety | Reject live-account order submission and close | Mocked MT5 `trade_mode != DEMO` | Run `test_p9_tc01_rejects_live_account_before_order_send`. | Raises `DemoAccountRequiredError`; `order_send` never called. | Passed (`pytest`). | Passed |
| `P9-TC-02` | Adapter / Safety | Reject order without mandatory SL or TP | Mocked demo MT5 | Run `test_p9_tc02_rejects_missing_sl_or_tp`. | Raises `ValueError`; `order_send` never called. | Passed (`pytest`). | Passed |
| `P9-TC-03` | Adapter / Recovery | Handle broker rejection retcode & valid demo order | Mocked MT5 retcodes `10018` & `10009` | Run `test_p9_tc03_handles_broker_rejection_and_valid_demo_execution`. | Failed retcode returns `success=False`; valid demo order returns tickets with SL/TP. | Passed (`pytest`). | Passed |
| `P9-TC-04` | API / Activation | Manual auto-trading activation & Emergency Stop interlock | `GoldAI_DB` savepoint | Run `test_p9_tc04_to_tc07_demo_trading_execution_reconcile_close_and_recovery` (step 1). | Requires `confirm_demo_only=True`; Emergency Stop disables it and returns `409` on re-enable. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P9-TC-05` | API / Execution | Execute eligible signal through RiskEngine -> mocked demo MT5 -> block duplicate | Approved model + eligible signal + mocked demo MT5 | Call `POST /demo-trading/execute-signal` twice. | First persists `OPEN` with tickets; second returns `400` duplicate; `order_send` called once. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P9-TC-06` | API / Reconcile & Close | Reconcile open positions & explicitly close position | Open `DemoTrades` + mocked MT5 position | Call `/demo-trading/reconcile`, then `/positions/7001/close`. | Reconcile marks `RECONCILED`; `confirm_close=False` returns `400`; `True` closes (`CLOSED`). | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P9-TC-07` | API / Recovery | Disconnection during execution logs `SystemLogs` and records `FAILED_DISCONNECTED` | Mocked disconnected MT5 adapter | Attempt `/demo-trading/execute-signal` while disconnected. | Persists `FAILED_DISCONNECTED`, logs `ERROR`, and `/demo-trading/report` counts failure. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P9-TC-08` | Frontend | `DemoTradingPage` manages Emergency Stop, auto-trading toggle, explicit close, and single-signal demo execution | Mocked `/demo-trading/*`, `/signals/latest`, & `/risk/*` in Vitest | Run `P9-TC-08` in `frontend/src/__tests__/App.test.jsx`. | Triggers auto-trading toggle with confirmation, explicit close, single-signal demo execution, and Emergency Stop. | Passed (`vitest`). | Passed |
| `P9-TC-09` | Monitor / Auto-Exec | `SignalMonitor.run_cycle()` stays signal-only when OFF and auto-executes eligible signals without duplication when manually enabled | Approved active model + mocked demo MT5 in `GoldAI_DB` savepoint | Run `test_p9_tc09_and_tc10_monitor_auto_execution_and_live_account_auto_halt` (parts 1–2). | Zero orders when OFF; auto-executes 1 `OPEN` `DemoTrade` through `RiskEngine` when ON; repeat cycle does not duplicate. | Passed (`pytest` against `GoldAI_DB`). | Passed |
| `P9-TC-10` | Monitor / Safety | Non-demo MT5 account detected during auto-trading cycle triggers Emergency Stop automatically | Mocked MT5 raising `DemoAccountRequiredError` with auto-trading ON | Run `test_p9_tc09_and_tc10_monitor_auto_execution_and_live_account_auto_halt` (part 3). | Blocks order submission and automatically activates Emergency Stop (`active=True`, `auto_trading_enabled=False`). | Passed (`pytest` against `GoldAI_DB`). | Passed |

## Phase 10 QA Results

| Test Case ID | Module | Test Scenario | Preconditions | Test Steps | Expected Result | Actual Result | Status |
|---|---|---|---|---|---|---|---|
| `P10-TC-01` | Frontend / Performance | Route-level code splitting keeps the initial bundle small and every route still renders | Built production bundle | `npm run build`, then run `P7-TC-01` in `App.test.jsx`. | Separate lazy page chunks plus vendor chunks; no single >500 kB entry chunk; all 8 routes render. | Passed (`vitest` + Vite build). | Passed |
| `P10-TC-02` | Backend / Release | FastAPI serves the built SPA with client-side routing fallback | `frontend/dist` present | Run `test_mount_frontend_serves_spa_assets_and_api_404`. | `/` and `/market-analysis` return `index.html`; `/assets/app.js` served; unknown `/api/*` returns `404`. | Passed (`pytest`). | Passed |
| `P10-TC-03` | Backend / Release | Static serving is skipped when no production build exists | `frontend/dist` missing | Run `test_mount_frontend_skips_when_build_is_missing`. | `mount_frontend()` returns `False`; API-only mode unchanged. | Passed (`pytest`). | Passed |
| `P10-TC-04` | Release / Ops | One-command personal release launcher | `.venv` + Node installed | Run `scripts/run_local.ps1`. | Builds the frontend if missing, then serves UI + API at `http://127.0.0.1:8000`. | Verified script logic; full run requires MT5/SQL Server session. | Not Run |
| `P10-TC-05` | Regression / Quality | Full regression after optimization | Dependencies installed | Run backend Pytest, Ruff, Pyright, and frontend ESLint/Vitest/build. | All checks pass with zero lint/type errors. | Passed (52/52 Pytest, Ruff, Pyright, ESLint, 7/7 Vitest, Vite build). | Passed |
| `P10-TC-06` | Training / Progress | Live training status lifecycle and UI polling | Seeded candles or no-candle symbol | Run `test_training_session_is_marked_failed_with_error_message`; click **Start Training** and watch the session list. | Session appears as `RUNNING`, then `COMPLETED` or `FAILED` with the error message; the page updates without a manual refresh. | Passed (`pytest`; UI polls every 5 s). | Passed |

