# External Data: COT + Economic Calendar (added 2026-12-10)

Implemented in `backend/app/services/external_data/` (`cot.py`, `calendar.py`),
refreshed by `scripts/fetch_external_data.py` into `storage/external/`
(git-ignored data files):

- `cot_gold.csv` — CFTC Disaggregated Futures-Only gold positioning
  (Managed Money long/short/net, trailing-52w net percentile, 4-week change),
  2022–2026 weekly (257 reports at import). Reports are Tuesday positions
  released Friday; `available_from = report_date + 4 days` is used for merging
  so features never peek before publication.
- `fomc_calendar.csv` — FOMC decision dates/times (14:00 ET, DST-aware UTC),
  cross-checked against federalreserve.gov meeting calendars, 2022–2027.
- BLS ICS parser (`fetch_bls_ics_events`) for upcoming CPI / Employment
  Situation / PPI releases. Note: bls.gov returned HTTP 403 to automated
  clients from the development host; the parser itself is unit-tested.

## Walk-forward evaluation (2026-12-10, 3 expanding folds, threshold 0.60)

Primary model: XGBoost MTF v1 features, triple-barrier h16 TP1.5/SL1.0.

| Variant | WF expectancy (R) per fold | Trades/fold | Verdict |
|---|---|---|---|
| No gate | −0.058 / +0.285 / +0.361 | 619 / 89 / 127 | fold 1 negative; folds 2–3 tiny samples |
| Exclude ±2h around FOMC | −0.059 / +0.285 / +0.361 | 617 / 89 / 127 | no material change |
| Exclude −24h/+4h around FOMC | −0.043 / +0.244 / +0.361 | 579 / 86 / 127 | no material change |
| Fade crowded COT (no BUY >80th pctile, no SELL <20th) | −0.055 / +0.285 / +0.348 | 602 / 89 / 119 | no material change |
| COT features in model | −0.031 / +0.023 / +0.041 | 639 / 292 / 180 | near zero; within noise (SE ≈ 0.04R) |

**Status: data pipelines are in the repo, but no calendar/COT gate is wired
into live signal eligibility** — none validated across folds. Revisit only
with forward (post-2026-12) paper-trade evidence.

## Operating defaults changed 2026-12-10

- Default buy/sell confidence threshold raised 0.50 → **0.60** in signal
  schemas/service, signal monitor, backtest schema/config, `SignalPredictor`,
  `ModelBundleStrategy`, and trainer thresholded metrics. Fewer, higher-
  confidence trades; demo-only execution is unchanged (fail-closed risk engine).
- **Refit-on-all** (`refit_on_all=true`): after selection on the train split,
  the shipped model is refit on 100% of labeled data so forward inference is
  never stale. Model 167 (session 179, refit on 100,268 rows through
  2026-12-10) superseded Model 156 as active; judge it only by forward paper
  trading from 2026-12-10 onward (never backtest it on history).
- **Monthly automation:** `scripts/monthly_refit.py` (registered as the
  Windows task `GoldAI-MonthlyRefit` via `scripts/register_monthly_refit.ps1`)
  syncs MT5, trains a refit candidate on the 1st of each month, and activates
  it only if guardrails pass (test_thresholded ≥100 trades, expectancy > 0R,
  profit factor ≥ 1.15, WF F1 ≥ 0.30). A 20-day idempotence guard prevents
  double runs. (Guardrails tightened 2026-12-12 in the v2 winrate pass.)
- **Trailing stop (opt-in):** backtests accept `trailing_stop_r` (off by
  default). Exit sweep on Model 156's out-of-sample val+test windows found no
  variant (trailing 0.5/1.0/1.5, TP/SL geometry, holding period) that beat the
  baseline SL1.0/TP1.5/MH16 on both windows, so defaults are unchanged.
