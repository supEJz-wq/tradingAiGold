# Risk Management (Phase 6)

Implemented independently under `trading/risk/` (`models.py`, `position_sizing.py`, `engine.py`) and persisted via `backend/app/services/risk/service.py` (`RiskService`).

## Default Demo Limits & Invariants
| Parameter | Default Limit | Hard Constraint |
|---|---|---|
| Risk per trade | `0.25%` (`0.0025`) of demo equity | `<= 1.0%` (`0.01`) |
| Concurrent positions | `1` | `1–3` |
| Daily loss cutoff | `1.0%` (`0.01`) | `<= 5.0%` |
| Max equity drawdown cutoff | `5.0%` (`0.05`) | `<= 20.0%` |
| Max spread filter | `60` points | `>= 0` |
| Max quote age | `30` seconds | `5–120` seconds |
| Stop-loss / Take-profit | Mandatory | Cannot be disabled |
| Martingale / Grid averaging | Disabled | Permanently blocked |
| Live-account trading | Disabled | Permanently blocked |

## Mandatory Pre-Trade Safety Checks (`RiskEngine.validate_trade`)
Every proposed trade is evaluated fail-closed against all 14 checks:
1. `EMERGENCY_STOP_ACTIVE` (persisted in `AppSettings`, cannot be bypassed by caller input)
2. `DEMO_ACCOUNT_REQUIRED`
3. `MT5_DISCONNECTED`
4. `STALE_QUOTE`
5. `UNAPPROVED_MODEL` (requires both `model_approved=True` and `model_active=True`)
6. `INELIGIBLE_SIGNAL`
7. `SPREAD_TOO_HIGH`
8. `MARKET_CLOSED` (rejects Friday `>= 21:00 UTC` through Sunday `< 22:00 UTC`)
9. `MAX_CONCURRENT_POSITIONS`
10. `DAILY_LOSS_LIMIT_REACHED`
11. `MAX_DRAWDOWN_LIMIT_REACHED`
12. `DUPLICATE_ORDER` (checked against `RiskEvents.IdempotencyKey`)
13. `SL_TP_INVALID` (mandatory SL/TP, directional check, min/max point distance)
14. `EXCEEDS_MAX_RISK` / `LOT_SIZE_INVALID`

## Emergency Stop Lifecycle
- Triggering `/api/v1/risk/emergency-stop` immediately sets `risk.emergency_stop` active in `AppSettings`, forces `trading.auto_enabled = false`, and logs a `CRITICAL` `EMERGENCY_STOP_TRIGGERED` record in `RiskEvents`.
- Resetting via `/api/v1/risk/emergency-stop/reset` requires `confirm_manual_reactivation: true`, logs `EMERGENCY_STOP_RESET`, and keeps `auto_trading_enabled: false` until manually enabled. Closing existing positions remains a separate, explicit action (`/api/v1/demo-trading/positions/{position_ticket}/close` with `confirm_close: true`).
- Phase 9 (`DemoExecutionService.execute_signal`) enforces mandatory `RiskService.validate_trade(..., record_accepted_key=True)` and unique `DemoTrades.IdempotencyKey` before any MT5 demo order submission.

