# Market Data Pipeline (Phase 2)

- **Ingestion Orchestrator:** `backend/app/services/market_data/ingestion.py` (`MarketDataIngestionService`)
- **Validator:** `backend/app/services/market_data/validator.py` (`CandleValidator`)

## Pipeline Flow
1. Verify MT5 demo account and resolve XAU/USD symbol specification (`Brokers`, `TradingSymbols`).
2. Fetch completed OHLCV candles in timeframe-appropriate date chunks (`M15`: 60d, `H1`: 180d, `H4`: 365d, `D1`: 1825d). Incremental syncs resume from the latest stored `OpenTimeUTC`.
3. Validate every batch for:
   - `DUPLICATE_TIMESTAMP`
   - `NON_MONOTONIC_TIMESTAMP`
   - `INVALID_PRICE` (non-positive OHLC)
   - `INVALID_OHLC` (`High < Low`, `High < max(O,C)`, `Low > min(O,C)`)
   - `MISSING_VOLUME` (negative tick volume)
   - `SUSPICIOUS_SPREAD`
   - `MISSING_CANDLES` (distinguishing Friday-evening-to-Sunday/Monday weekend closures from unexpected gaps)
4. Persist `DataQualityIssues`, idempotently insert new `MarketCandles`, and record job summary in `DataImports`.
5. Never fabricate missing candles. Tick-data limitations: candle-only backtesting cannot model intrabar execution without historical ticks (`MarketTicks` schema is ready for tick ingestion when broker tick history is available).

