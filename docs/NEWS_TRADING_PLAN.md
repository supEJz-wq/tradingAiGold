# News Trading & News-Bias Plan (Phase 12)

> **Status:** Implemented (Phases 1, 1.5, 2, 3, and 4 complete — `OFF` shadow mode by default).
> **Goal:** Analyze scheduled macro releases and breaking gold/USD headlines to produce an explainable `BUY` / `SELL` / `NEUTRAL` bias for `XAU/USD M15`, validate whether it improves real win rate via **shadow mode + Second Brain**, and then enable opt-in Auto Demo Trading gates.

---

## 1. Existing Foundation & Lessons Learned

From [EXTERNAL_DATA.md](EXTERNAL_DATA.md):

- `backend/app/services/external_data/calendar.py` already contains `fomc_calendar.csv` (2022–2027, DST-aware UTC) and `fetch_bls_ics_events` (note: `bls.gov` returned HTTP 403 to automated clients from this host).
- `backend/app/services/external_data/cot.py` provides weekly CFTC gold positioning (`cot_gold.csv`).
- **Key lesson:** A hard-coded FOMC ±2h / −24h/+4h blackout gate showed **no material improvement** in 3-fold walk-forward evaluation (`-0.058 / +0.285 / +0.361 R`). Therefore, news trading must **log and prove its edge in shadow mode first** before forcing or blocking live demo orders.

---

## 2. Two Distinct News Streams for XAU/USD

| Stream | Examples | How Bias Is Computed | Typical Gold Effect |
| --- | --- | --- | --- |
| **Scheduled macro releases** (structured numbers) | `FOMC`, `CPI`, `Core CPI`, `NFP`, `Unemployment`, `PPI`, `Core PCE`, `ISM`, `Initial Jobless Claims`, `Retail Sales` | **Actual vs. Forecast surprise** (deterministic math) | Hotter inflation / stronger jobs / hawkish Fed → USD & yields up → **`SELL` Gold**. Cooler inflation / weaker jobs / dovish Fed → USD & yields down → **`BUY` Gold**. |
| **Breaking headlines** (unstructured text) | Fed speeches, tariffs, geopolitical conflicts, banking stress, central bank buying, DXY/yield shocks | **Relevance + sentiment + novelty** with exponential **time decay** | Dovish / safe-haven risk-off / central bank demand → **`BUY` Gold**. Hawkish / risk-on / easing tensions → **`SELL` Gold**. |

### M15 Execution Reality
- Trading the **first 1–5 minutes** of CPI/NFP/FOMC exposes orders to wide spreads, slippage, and whipsaws (already guarded by `RiskEngine.max_spread_points`).
- The cleaner M15 approach is **news confluence & post-news drift**: wait for spread to normalize after a release, then align M15 technical/ML signals with the news bias.

---

## 3. Phased Implementation Plan

### Phase 1 — Data Ingestion & Storage (No Trading Impact)
New module under `backend/app/services/news/` + Alembic migration:

- **`NewsEvents` table (scheduled calendar)**
  - `NewsEventID` (PK)
  - `EventTimeUTC` (datetime, indexed)
  - `Currency` (`USD`, `EUR`, etc.)
  - `Title` (nvarchar)
  - `Impact` (`HIGH` | `MEDIUM` | `LOW`)
  - `Forecast`, `Previous`, `Actual` (nullable numeric/text)
  - `SurpriseScore` (nullable float, normalized `-1..+1`)
  - `Bias` (`BUY` | `SELL` | `NEUTRAL`)
  - `Source` (nvarchar)
  - `CreatedAtUTC`, `UpdatedAtUTC`
- **`NewsHeadlines` table (RSS / API headlines)**
  - `HeadlineID` (PK)
  - `URLHash` (unique, SHA-1 for deduplication)
  - `PublishedAtUTC` (datetime, indexed)
  - `FetchedAtUTC` (datetime)
  - `Title`, `Summary`, `URL`, `Source`
  - `RelevanceScore` (`0.0..1.0`)
  - `SentimentScore` (`-1.0..+1.0`)
  - `Bias` (`BUY` | `SELL` | `NEUTRAL`)
  - `DecayHalfLifeMinutes` (int)
  - `ScoredBy` (`RULES` | `LLM`)
- **Candidate real data sources (multi-source confirmation stack)**
  The system should **not** rely on a single feed or clickbait headline. Group real sources into **4 independent pillars** and require agreement for high-confidence bias:

  | Pillar | Real Source | Auth | What It Gives GoldAI | Reliability |
  | --- | --- | --- | --- | --- |
  | **1. Official Macro & Central Bank** | **Federal Reserve RSS** (`federalreserve.gov/feeds/press_monetary.xml`, `speeches.xml`) | Free, no key | Official FOMC statements, rate decisions, Fed governor speeches | Very high (primary) |
  | **1. Official Macro & Central Bank** | **FRED API** (`api.stlouisfed.org`) | Free API key | US 10Y real yield (`DFII10`), 10Y yield (`DGS10`), CPI (`CPIAUCSL`), Core PCE (`PCEPILFE`), Jobless Claims (`ICSA`), broad USD (`DTWEXBGS`) | Very high (primary) |
  | **1. Official Macro & Central Bank** | **Bundled `fomc_calendar.csv` + `cot_gold.csv`** | Already built | FOMC UTC timestamps + weekly CFTC Managed Money positioning | High (already in repo) |
  | **2. Economic Calendar (Actual vs Forecast)** | **Finnhub Economic Calendar** (`finnhub.io`) or **TradingEconomics** (optional paid) | Free tier / paid key | Scheduled `HIGH` impact releases (`CPI`, `NFP`, `PPI`, `PCE`, `ISM`) with `actual`, `estimate`, `prev` | High (replaces blocked `bls.gov` 403) |
  | **3. Gold & Market Headlines** | **Kitco News RSS** + **FXStreet News RSS** | Free, no key | Fast XAU/USD-specific headlines, central-bank buying, market reaction | Medium–High |
  | **3. Gold & Market Headlines** | **GDELT DOC 2.0 API** (`api.gdeltproject.org`) | Free, no key | Real-time global geopolitical risk, tariffs, conflicts, banking stress | Medium (noisy; good with filters) |
  | **3. Gold & Market Headlines** | **Finnhub Market News** / **Marketaux** (optional) | Free tier key | Cross-source finance headlines with entity & sentiment metadata | Medium–High |
  | **4. Real Market Confirmation (Cross-Asset)** | **MT5 Broker Symbols** (if available: `EURUSD`, `USDJPY`, `DXY`, `US500`) + **FRED / `^TNX` / `^VIX`** | MT5 local (no key) | Confirms whether the market is *actually* moving risk-off / weaker USD / lower yields | Very high (price truth) |

- **Multi-Source Confirmation Rule (0–4 pillars):**
  - Instead of trusting one headline, score each pillar (`BUY` / `SELL` / `NEUTRAL`) and compute agreement:
    - **3–4 pillars agree** → `HIGH` confidence bias
    - **2 pillars agree, 0 conflict** → `MEDIUM` confidence bias
    - **Conflicting pillars (e.g. headline says BUY, but DXY & yields rising)** → downgrade to `NEUTRAL` / `LOW` confidence
- **Strict no-lookahead invariant:** Always store `PublishedAtUTC` and `FetchedAtUTC`. Never attach news data to historical candles prior to publication time.

### Phase 1.5 — 10-Year Historical Backfill & Event Study (2016–2026)
Build a 10-year historical news/macro archive (`scripts/backfill_news_history.py` → `NewsEvents` / `NewsHeadlines` / `storage/external/`) so GoldAI can learn how `XAU/USD` historically reacted **before** risking demo orders:

| Historical Dataset (2016–2026) | Source | Coverage / Notes |
| --- | --- | --- |
| **US Macro Releases** (`CPI`, `Core PCE`, `NFP`/`PAYEMS`, `UNRATE`, `ICSA`) | **FRED API** (free key) | Full 10+ years with exact release dates. |
| **Real Yields, Yields & Broad USD** (`DFII10`, `DGS10`, `DTWEXBGS`) | **FRED API** (free key) | Full 10+ years of daily cross-asset confirmation. |
| **FOMC Decisions & Statements** | **`federalreserve.gov` archive** (extend `fomc_calendar.csv`) | Extend current 2022–2027 calendar back to **2016** with statement text/tone tags. |
| **Gold Positioning (COT)** | **CFTC Disaggregated Gold** (extend `cot.py`) | Extend current 2022–2026 CSV back to **2016** (`available_from = report_date + 4 days`). |
| **Global Headlines & Geopolitical Events** | **GDELT historical archive** | 10+ years of dated global news for war/tariff/banking-stress event tagging. |
| **Historical Consensus Forecasts (optional)** | Paid calendar API or imported CSV | Free RSS feeds only cover *recent* headlines, and free feeds rarely include historical `forecast` consensus. Use **actual vs. previous / trailing trend** when `forecast` is unavailable, or import a historical calendar CSV if supplied. |

**Historical Event-Reaction Study (output saved into Second Brain):**
- Measure `XAU/USD` reaction after every event over **+15m, +1h, +4h, and +24h** (return, win rate, average R, and max spread/adverse excursion) using strictly post-publication timestamps.
- Note on candle depth: if the MT5 broker only serves ~5 years of `M15` bars, use **`H1` / `D1`** (or an imported 10-year `XAU/USD` CSV) for the 2016–2021 portion of the study.
- Group historical outcomes by **event type + surprise direction + cross-asset confirmation** (e.g., *"Hotter CPI + rising DFII10 + rising DXY → XAU/USD −1h/+4h hit rate"*).
- Seed validated historical patterns into the **Second Brain** as `SOURCE` / `CANDIDATE` evidence nodes — promoting to `WIN` only when they clear `≥30` events/trades, expectancy `> 0R`, and profit factor `≥ 1.0`.

### Phase 2 — News Bias Engine (Deterministic First)
Service `NewsBiasService` exposing a single explainable snapshot:

```json
{
  "symbol": "XAUUSD",
  "as_of_utc": "2026-12-12T12:30:00Z",
  "bias": "BUY",
  "score": 0.42,
  "confidence": 0.68,
  "mode": "POST_EVENT_SURPRISE",
  "next_high_impact_event": {
    "title": "US CPI MoM",
    "event_time_utc": "2026-12-15T13:30:00Z",
    "minutes_until": 4380
  },
  "reasons": [
    "US Core CPI below forecast (-0.1%) -> Bullish Gold",
    "Fed speaker signaled patience on further hikes -> Bullish Gold"
  ]
}
```

Scoring layers:
1. **Macro surprise rules (free, deterministic, auditable)**
   - **Inverse sign for Gold** (higher actual than forecast = bearish Gold): `CPI`, `Core CPI`, `PCE`, `Core PCE`, `PPI`, `NFP`, `GDP`, `Retail Sales`, `ISM`.
   - **Direct sign for Gold** (higher actual than forecast = bullish Gold): `Unemployment Rate`, `Initial Jobless Claims`.
   - Ignore releases with missing `Actual` or `Forecast` for directional bias (they only contribute to `PRE_EVENT_CAUTION` countdown).
2. **Headline classifier**
   - Start with a gold-specific keyword/rule lexicon (hawkish/dovish Fed, yields, DXY, tariffs, geopolitical escalation/de-escalation, safe-haven, banking stress).
   - Optional future upgrade: LLM scoring **only** for high-relevance headlines, cached by `URLHash` to keep cost and latency minimal.
3. **Exponential time decay**
   - `weight = exp(-age_minutes / half_life_minutes)`
   - Suggested half-lives: `120` min for general headlines, `360`–`720` min for `CPI` / `NFP` / `FOMC`.
4. **Thresholding to `bias`**
   - `score >= +0.20` → `BUY`
   - `score <= -0.20` → `SELL`
   - Otherwise → `NEUTRAL`

### Phase 3 — API, `/news` Page, Shadow Mode & Second Brain
- **Backend API (`backend/app/api/news.py`):**
  - `GET /api/v1/news/bias` — current XAU/USD bias snapshot + top drivers
  - `GET /api/v1/news/events` — upcoming and recent macro calendar events
  - `GET /api/v1/news/headlines` — latest scored headlines with filters
  - `POST /api/v1/news/refresh` — manual/scheduled fetch & score cycle
  - `GET /api/v1/news/agreement-report` — win rate when model signals were `ALIGNED`, `NEUTRAL`, or `CONFLICTING` with news bias
- **Frontend `/news` page (`frontend/src/pages/NewsPage.jsx`):**
  - Top bias banner (`BUY` / `SELL` / `NEUTRAL`, score bar, confidence, mode badge)
  - Upcoming `HIGH` impact event countdown table
  - Latest scored headlines feed with bias badge, relevance, and source link
  - Model-vs-News agreement summary card
- **Shadow logging & Second Brain News Memory (memorizing why trades won):**
  - Record a full news snapshot on every newly generated `TradingSignal` and `DemoTrade` at entry time:
    - `news_bias`, `news_score`, `news_confidence`, `pillar_agreement` (e.g., `3/4`), `news_mode`.
    - Active macro event details (title, `actual`, `forecast`, `previous`, `surprise_score`, minutes since/until release).
    - Top 2–3 driving headlines (title, source, sentiment, `PublishedAtUTC`).
    - Cross-asset snapshot (if available: `DXY`, `10Y/real yield`, `VIX` direction).
  - **Only winning trades are memorized as news wins** (`RealizedPnL > 0`, keeping the Second Brain wins-only rule intact):
    - When **Use Second Brain Memory** is ON in Auto Demo Trading, `harvest_wins()` stores the winning trade's full news context inside the `TRADE` satellite node:
      - Human-readable summary in `RulesText` (e.g., *"Winning BUY during US Core CPI cooler than forecast (−0.1%); 3/4 pillars aligned; DXY down, Kitco & Fed RSS bullish."*).
      - Structured snapshot JSON in `Notes` (for future analytics/filtering).
      - Searchable tags in `TagsJSON` (e.g., `["news", "cpi", "post-event", "aligned", "3of4"]`).
    - **Graph connections created automatically:**
      - `WIN_TRADE_OF` → its strategy/model hub (existing link).
      - `DURING_NEWS` → reusable news theme/event `CONCEPT` node (e.g., `News: US CPI`, `News: FOMC`, `News: Geopolitical Risk`, `News: Fed Speech`, `News: Quiet Market`).
      - `CONFIRMS` → when the trade direction matched the news bias (`ALIGNED`).
    - **Strategy promotion rule stays strict:** aggregate news-setup nodes (e.g., `News-Aligned M15`) stay `CANDIDATE` until they earn `Status=WIN` (`≥30` trades, expectancy `> 0R`, profit factor `≥ 1.0`).
  - In `/second-brain`, clicking a winning-trade satellite displays its saved news details (macro surprise, pillars, headlines, cross-asset state) and lets you filter by news tags (`cpi`, `fomc`, `geopolitical`, `aligned`).

### Phase 4 — Opt-In Auto Demo Trading Gate
Once shadow mode demonstrates positive lift, add a **News Trading Mode** selector in `DemoTradingPage.jsx` (persisted in `AppSettings`, alongside **Use Second Brain Memory**):

| Mode | Behavior |
| --- | --- |
| `OFF` (default) | Log news bias only; never blocks or modifies demo trades. |
| `BLACKOUT_ONLY` | Skip opening new trades within ±X minutes of `HIGH` impact events (spread safety). |
| `CONFLUENCE_ONLY` | Execute `BUY`/`SELL` only when news bias **agrees** or is `NEUTRAL` (skip conflicts). |
| `BIAS_STRICT` | Execute only when news bias explicitly matches the signal direction. |

All modes remain permanently gated by the fail-closed `RiskEngine` and demo-account-only execution lock.

---

## 4. Safety & Verification Checklist
- [x] Zero live-account execution impact; demo-only guardrails untouched.
- [x] No lookahead leakage: historical/forward joins strictly obey `PublishedAtUTC`.
- [x] All news fetch/parse calls degrade gracefully (network errors, HTTP 403, rate limits never crash signal monitoring or demo execution).
- [x] 10-year backfill script is idempotent (re-running updates/skips safely without duplicating events or headlines).
- [x] Historical event study uses post-publication timestamps only and flags missing consensus `forecast` values transparently.
- [x] Unit tests covering surprise-sign inversion, time decay, headline dedup (`URLHash`), and bias thresholding.
- [x] Integration tests for `/api/v1/news/*` and Auto Demo Trading news-mode gating.
- [x] Frontend Vitest, ESLint, and Vite build verification.

---

## 5. Open Decisions Before Starting Phase 1
1. **Data sources:** Free RSS feeds + bundled `fomc_calendar.csv` (zero keys) vs. adding an API key (e.g., Finnhub, NewsAPI, Marketaux, TradingEconomics)?
2. **Headline scoring:** Start with deterministic rules/lexicon only, or also add optional LLM scoring for ambiguous high-relevance headlines?
3. **Initial trading mode:** Start strictly in **Shadow Mode** (`OFF` — display & log only), or ship the opt-in `BLACKOUT_ONLY` / `CONFLUENCE_ONLY` selector in Phase 1/2?

