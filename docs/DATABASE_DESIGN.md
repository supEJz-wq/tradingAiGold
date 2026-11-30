# GoldAI Database Design (Phase 1)

- **Engine:** Microsoft SQL Server (`localhost`)
- **Database:** `GoldAI_DB`
- **Migration Tool:** Alembic (`migrations/`)
- **Current Revision:** `0008_phase9_demo_trades`

## Phase 1 Tables

### `AppSettings`
Stores local application configuration entries.

| Column | Type | Constraints |
|---|---|---|
| `SettingKey` | `NVARCHAR(100)` | Primary Key |
| `SettingValue` | `NVARCHAR(MAX)` (`Text`) | NOT NULL |
| `Description` | `NVARCHAR(500)` | NULL |
| `UpdatedAtUTC` | `DATETIME2` / `DATETIME` | NOT NULL |

### `SystemLogs`
Stores operational events and errors.

| Column | Type | Constraints |
|---|---|---|
| `LogID` | `BIGINT` | Primary Key, Identity |
| `Level` | `NVARCHAR(20)` | NOT NULL |
| `Source` | `NVARCHAR(100)` | NOT NULL |
| `Message` | `NVARCHAR(MAX)` (`Text`) | NOT NULL |
| `Details` | `NVARCHAR(MAX)` (`Text`) | NULL |
| `CreatedAtUTC` | `DATETIME2` / `DATETIME` | NOT NULL, Indexed (`IX_SystemLogs_CreatedAtUTC`) |

## Phase 2 Tables (`0002_phase2_market_data`)
- `Brokers`: Broker and server metadata (`UQ_Brokers_Name_Server`).
- `TradingSymbols`: XAU/USD broker symbol specifications (`ContractSize`, `TickSize`, `TickValue`, `PointSize`, `Digits`, `MinLot`, `MaxLot`, `LotStep`, `TradeMode`).
- `MarketCandles`: Historical OHLCV candles in UTC (`UQ_MarketCandles_Broker_Symbol_TF_Time`, indexed on `(SymbolID, Timeframe, OpenTimeUTC)`).
- `MarketTicks`: Optional historical bid/ask tick storage.
- `DataImports`: Import job ranges, statuses, and row counts.
- `DataQualityIssues`: Detected validation anomalies linked to imports/symbols.

## Phase 3 Tables (`0003_phase3_feature_sets`)
- `FeatureSets`: Feature set version metadata and JSON feature list (`Version` unique).

## Phase 4 Tables (`0004_phase4_ai_training`)
- `TrainingSessions`: Experiment metadata, split timestamps, hyperparameters, metrics JSON, and status.
- `AIModels`: Versioned model artifacts, metrics JSON, `ApprovalStatus`, and `IsActive` flag.

## Phase 5 Tables (`0005_phase5_backtesting`)
- `BacktestRuns`: Strategy/model configuration, date range, initial/final balance, metrics JSON, equity curve JSON, and status (indexed on `(SymbolID, CreatedAtUTC)`).
- `BacktestTrades`: Simulated entry/exit timestamps and prices (`Numeric(18, 5)`), SL/TP, lot size, spread/slippage/commission costs, gross/net PnL, and `ExitReason` (indexed on `(RunID, EntryTimeUTC)`).

## Phase 6 Tables (`0006_phase6_risk_management`)
- `RiskEvents`: Audit log of rejected trades, approved idempotency keys, config updates, and emergency stop triggers/resets (indexed on `CreatedAtUTC` and `IdempotencyKey`).

## Phase 8 Tables (`0007_phase8_trading_signals`)
- `TradingSignals`: Signal-only M15 predictions (`BUY`, `SELL`, `HOLD`), probabilities, reference price, spread, `RiskEligible`, `EligibilityNote`, and unique constraint `UQ_TradingSignals_Symbol_Model_TF_Candle`.

## Phase 9 Tables (`0008_phase9_demo_trades`)
- `DemoTrades`: Demo-only MT5 order/deal/position tickets, requested/filled lots, requested/executed/SL/TP/close prices, realized PnL, `ExecutionStatus`, `ReconciliationStatus`, and unique `UQ_DemoTrades_IdempotencyKey` (indexed on `MT5PositionTicket` and `CreatedAtUTC`).

