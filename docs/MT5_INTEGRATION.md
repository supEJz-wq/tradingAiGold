# MetaTrader 5 Integration (Phase 2)

- **Adapter:** `backend/app/services/mt5/client.py` (`MT5Client`)
- **Account Policy:** Demo account strictly enforced (`ACCOUNT_TRADE_MODE_DEMO`). Any non-demo account raises `DemoAccountRequiredError` and immediately shuts down the MT5 session.
- **Credential Policy:** GoldAI never stores MT5 passwords in `GoldAI_DB`. It attaches to the locally running MetaTrader 5 desktop terminal.
- **Symbol Discovery:** Resolves `MT5_SYMBOL_HINT` (default `XAUUSD`) and common broker variants (`XAUUSDm`, `XAUUSD.a`, `XAUUSD.i`, `GOLD`) or scans broker symbols containing `XAUUSD`.
- **Timeframes Supported:** `M15`, `H1`, `H4`, `D1`. Currently forming (unclosed) candles are excluded during ingestion.

## Demo Execution Adapter (Phase 9)
- **Adapter:** `trading/execution/mt5_demo_adapter.py` (`MT5DemoExecutionAdapter`)
- **Demo-Only Enforcement:** Every account snapshot, live quote, open-position read, market order submission, and explicit position close verifies `ACCOUNT_TRADE_MODE_DEMO`. Non-demo accounts raise `DemoAccountRequiredError` before `order_send`.
- **Filling Mode:** Dynamically inspects `symbol_info.filling_mode` (`FOK`, `IOC`, or `RETURN`).
- **Mandatory SL/TP:** `submit_market_order` rejects zero/missing `stop_loss_price` or `take_profit_price`.
- **Separate Explicit Close:** `close_position` requires `confirm_close=True` through `DemoExecutionService` and is never triggered automatically by Emergency Stop.

