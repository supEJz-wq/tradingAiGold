# GoldAI Guide — Simple Explanation

Your trading system has 4 parts that work together:

```
AI Training (models) ──▶ Signals ──▶ Demo Trading (MT5) ──▶ wins go to
        ▲                    ▲                                    │
        └──────── Second Brain (memory of wins + fundamentals) ◀─┘
```

---

## 1. The 3 Modes (Signals page → "Signal Decider Mode")

Pick **one** — it controls everything (entry + execution check):

| Mode | Who decides BUY/SELL? |
|---|---|
| **AI Only** | AI model probabilities only |
| **Brain Only** | Second Brain memory only (AI probs are just recorded, never vote) |
| **AI + Brain (Both)** | AI decides, Brain must also confirm |

**BRAIN_ONLY plan:** the brain scores BUY and SELL against past wins (context tiers), trend timeframes, and knowledge checks (OTE zone, divergence, ADX, IPDA range, PO3 phase). Directions fighting the HTF trend are eliminated first; the best fit executes and the signal note shows the plan (`BRAIN_PLAN … | BUY rejected:htf_fight`). Open trades reaching +1R automatically move their stop to breakeven.

## 2. Signals Page — Is It Working?

Top strip shows at a glance: **● LIVE MONITORING** (green) / **STALE** (amber) / **MONITOR STOPPED** (red), plus:
- **Last cycle run** — should always be seconds ago
- **Next signal in MM:SS** — countdown to next M15 candle close
- **Latest signal** — number, direction, how long ago
- **Possible-trade line** — green "POSSIBLE TRADE…" if latest is eligible, otherwise the blocking reason

**Normal behavior:** one new signal every 15 minutes (at :00/:15/:30/:45 + ~20s). If the list looks unchanged, you are simply mid-candle. HOLD and blocked signals are normal — they still count as "working".

## 3. Demo Trading — Reconcile MT5 Button

After your PC was shut down and boots again, trades that won/lost while off do **NOT** save themselves. You must do one of these:

- **Signals → Start Monitor** (automatic — first cycle reconciles + harvests), OR
- **Demo Trading → Reconcile MT5** button (manual, same result)

Reconcile reads MT5 history → marks trades CLOSED with real profit/loss → winners are saved into the Second Brain automatically.

The **"Harvest winning strategies"** button on the Second Brain page is different: it imports backtests/models. It does **not** reconcile demo trades — never use it for shutdown wins.

## 4. Second Brain — What It Knows

- **WIN trades** (backtest + demo) — the evidence memory used for recall
- **WIN strategies** — proven backtests/models/event studies
- **41 fundamentals/SMC-ICT knowledge nodes** (trend, support/resistance, liquidity, order blocks, FVG, risk, sessions, kill zones, Monte Carlo…) — knowledge only, they don't gate trades

Recording wins is **automatic, always on** — no toggle to switch off. Losers are never saved as WIN memory.

## 5. Risk Settings (Settings page) — Your Safety Rules

Every trade must pass **all** rules or it is rejected (reason shown in Demo Trading trades list). Examples below use a **$100,000 account**:

| Setting | Your value | Simple meaning + example |
|---|---|---|
| Max Risk/Trade | 0.0025 | 0.25% = **$250 max loss per trade**. SL $9 away → lot size ≈ 0.27 |
| Max Concurrent Positions | 10 | Max 10 trades open at the same time |
| Max Trades Per Day | 200 | Max 200 trades in one day |
| Daily Loss Cutoff | 0.05 | Lose **$5,000 today** → stop trading until tomorrow |
| Max Drawdown Cutoff | 0.05 | Account falls 5% from its highest point → stop completely |
| Max Spread (points) | 60 | Gold buy/sell gap must be ≤ $0.60 |
| Max Quote Age (seconds) | 30 | Price data must be ≤30 seconds old |
| Max Entry Drift (×ATR) | 1 | Price can't run >1×ATR from signal price — don't chase |
| Max Spread in ATR | 0.2 | Spread must be <20% of normal price movement |
| Trade Cooldown (minutes) | 240 | Wait **4 hours** after a filled trade before the next one |

**Locked forever (cannot change):** Live Trading Disabled · Stop-Loss Mandatory · Take-Profit Mandatory · Martingale Disabled · Grid Disabled.

**Reset to Defaults button** (next to Save Risk Limits): one click (with confirmation) restores all values above to the normal defaults — Risk/Trade 0.0025, Concurrent 1, Trades/Day 20, Daily Loss 0.01, Drawdown 0.05, Spread 60, Quote Age 30, Entry Drift 0.35, Spread-in-ATR 0.20, Cooldown 240.

## 6. Why "Eligible = Yes" But No Trade?

Eligible only means the *signal* passed. The trade can still be rejected by risk rules:

| Reason in trades list | Meaning | Fix |
|---|---|---|
| `DAILY_LOSS_LIMIT_REACHED` | Today's losses hit your Daily Loss Cutoff | Wait until tomorrow (UTC), or raise the cutoff in Settings |
| `MAX_CONCURRENT_POSITIONS` | All position slots full | Wait for a slot, or raise the limit (max 10) |
| `ENTRY_DRIFT_TOO_HIGH` | Price ran away from signal price | Raise Max Entry Drift in Settings |
| `COOLDOWN` | Last filled trade < 240 min ago | Wait, or lower Trade Cooldown |
| `MAX_CONCURRENT_POSITIONS` / spread / quote errors | Bad market conditions | Wait for normal conditions |
| "Duplicate execution blocked" banner | You clicked *Execute Latest* after auto-trading already tried that signal | Ignore — one attempt per signal by design; don't click that button |

## 7. Daily Workflow

**Morning / boot PC:**
1. Open MT5 terminal (demo login saved), run `start_goldai.bat`
2. Signals page → **Start Monitor** (sends MT5 sync + 0.40/0.40 thresholds automatically)
3. Check the green **LIVE MONITORING** strip + your mode (AI Only / Brain Only / Both)

**During the day:** nothing needed. Signals appear every 15 min; eligible + confluence-fit signals auto-trade; winners save to the brain automatically.

**Shutting down PC:** just shut down. Open trades keep their SL/TP on the MT5 server and can win/lose while off.

**After reboot:** Start Monitor (or click **Reconcile MT5**) → shutdown wins appear in the Second Brain.

## 8. Troubleshooting Quick Checks

| Symptom | Check first |
|---|---|
| No new signal for >20 minutes | Signals strip: MONITOR STOPPED or STALE? Restart monitor. Also check MT5 is logged in |
| Signals appear but always HOLD | Normal if probabilities/confluence don't fit — read the signal note (reason is written there) |
| Eligible = Yes but no open trade | Demo Trading trades list — find that signal ID, read the rejection reason (Section 6) |
| Always SELL, never BUY | AI probs stay ~0.38 (below 0.40 buy bar) + HTF trend is down + no BUY wins in brain memory yet. In an uptrend + Both mode, BUY will come and teach the brain |
| Page looks old after an update | Hard refresh **Ctrl+F5** (frontend is served from a built bundle) |
| New settings/buttons not visible | Restart backend (`stop_goldai.bat` → `start_goldai.bat`), then Ctrl+F5 |
| Win while PC off not in brain | Boot → Start Monitor or **Reconcile MT5**, then check Second Brain page (don't use Harvest button for this) |

## 9. One-Line Summary

**Signals find the setup → Confluence checks concepts agree → Risk rules check safety → MT5 executes → Wins are remembered by the Second Brain. If any layer says no, no trade — and the reason is always written on the signal/trade record.**
