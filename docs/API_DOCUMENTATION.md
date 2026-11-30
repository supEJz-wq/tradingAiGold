# GoldAI API Documentation

Base URL: `http://127.0.0.1:8000/api/v1`

## Health (Phase 1)
- `GET /health` — Service liveness, version, environment, UTC timestamp.
- `GET /health/db` — Live SQL Server `GoldAI_DB` connectivity check (`200` or `503`).

## Market Data (Phase 2)
- `GET /market-data/status` — Checks MT5 terminal connection, demo verification, and XAU/USD symbol resolution.
- `GET /market-data/symbols` — Lists stored broker symbol specifications.
- `GET /market-data/candles?symbol_id=1&timeframe=M15&limit=500` — Read-only OHLCV candles (`M15`, `H1`, `H4`, `D1`).
- `GET /market-data/imports?limit=50` — Lists historical/incremental import jobs.
- `GET /market-data/quality-issues?timeframe=M15&severity=WARNING` — Lists detected data-quality issues.
- `POST /market-data/sync` — Triggers historical/incremental MT5 demo sync (`timeframes`, `history_years`, `incremental`).

## Multi-Timeframe Analysis (Phase 3)
- `GET /analysis/summary?symbol_id=1` — Latest `M15`, `H1`, `H4`, `D1` indicators, structure, and trend alignment.
- `GET /analysis/features?symbol_id=1&limit=100` — Synchronized, leak-free `M15` + higher-timeframe feature snapshots.

## AI Training & Model Registry (Phase 4)
- `POST /training/start` — Queues a non-blocking training job (`rule_based`, `logistic_regression`, or `xgboost`; `M15_ONLY` or `MTF`).
- `GET /training/sessions` — Lists training experiments and evaluation metrics.
- `GET /models` — Lists registered model versions and approval statuses.
- `POST /models/{model_id}/approve` — Manually approves and activates a model.
- `POST /models/{model_id}/reject` — Manually rejects a model.

## Backtesting (Phase 5)
- `POST /backtests/run` — Runs an isolated historical backtest (`rule_based` or `model`) and persists run + simulated trades.
- `GET /backtests` — Lists stored backtest runs and summary metrics.
- `GET /backtests/compare?run_ids=1&run_ids=2` — Compares multiple stored backtest runs side-by-side.
- `POST /backtests/sensitivity` — Runs cost sensitivity sweeps across spread/slippage multipliers.
- `GET /backtests/{run_id}` — Retrieves run config, limitations, metrics, and equity curve.
- `GET /backtests/{run_id}/trades` — Lists simulated trades for a backtest run.

## Risk Management (Phase 6)
- `GET /risk/config` — Returns active demo risk limits and hard-disabled safety flags.
- `PUT /risk/config` — Updates risk limits within safe bounds (blocks live trading, martingale, grid, or missing SL/TP).
- `GET /risk/emergency-stop` — Returns persistent Emergency Stop and auto-trading status.
- `POST /risk/emergency-stop` — Immediately activates Emergency Stop, disables auto-trading, and logs `RiskEvents`.
- `POST /risk/emergency-stop/reset` — Requires `confirm_manual_reactivation: true`; keeps auto-trading disabled.
- `POST /risk/validate` — Fail-closed dry-run pre-trade risk validation against all 14 safety checks.
- `GET /risk/events` — Lists persisted `RiskEvents` audit records.

## Real-Time AI Signals (Phase 8 — Signal Only)
- `POST /signals/evaluate` — Evaluates latest completed M15 candle using approved active model and persists `TradingSignals` idempotently.
- `GET /signals/latest` — Returns latest stored signal for a symbol.
- `GET /signals` — Lists historical M15 predictions and risk eligibility.
- `GET /signals/forward-report` — Returns signal-only forward-testing summary, freshness status, and error count.
- `GET /signals/monitor/status` — Returns background signal monitor status.
- `POST /signals/monitor/start` — Starts background M15 signal polling monitor.
- `POST /signals/monitor/stop` — Stops background signal polling monitor.

## MT5 Demo Auto Trading (Phase 9 — Demo Account Only)
- `GET /demo-trading/status` — Demo MT5 account equity/balance, open position count, auto-trading & Emergency Stop status.
- `POST /demo-trading/auto-trading` — Enables/disables auto demo trading (requires `confirm_demo_only: true`, blocked while Emergency Stop is active).
- `POST /demo-trading/execute-signal` — Evaluates a `TradingSignal` through mandatory `RiskService.validate_trade()` and submits a demo-only MT5 order.
- `GET /demo-trading/positions` — Lists live open MT5 demo positions.
- `POST /demo-trading/positions/{position_ticket}/close` — Explicitly closes a demo position (requires `confirm_close: true`).
- `POST /demo-trading/reconcile` — Reconciles `DemoTrades` against MT5 open positions and closed deal history.
- `GET /demo-trading/trades` — Lists `DemoTrades` execution and rejection history.
- `GET /demo-trading/report` — Returns demo forward-testing performance summary and execution error count.

