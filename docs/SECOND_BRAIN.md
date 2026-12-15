# Second Brain (Phase 11)

Route: `/second-brain` (sidebar **Second Brain**). A synaptic knowledge graph of
trading techniques persisted in `GoldAI_DB` (`BrainNodes` / `BrainLinks`,
migration `0009_phase11_second_brain`).

## Wins-only conservation rule

A strategy/technique can only be saved with `Status=WIN` when it has real
evidence, enforced server-side in `BrainService` (400 otherwise):

- at least 30 trades,
- expectancy > 0R,
- profit factor ≥ 1.0.

Everything else is stored as a dim `CANDIDATE` (or `RETIRED`) and never glows.
Concepts/evidence sources (`CONCEPT`/`SOURCE` kinds) are exempt and carry
`ACTIVE` status.

## Graph

- Nodes: `STRATEGY`, `TECHNIQUE`, `CONCEPT`, `SOURCE` — each with direction,
  timeframe/session, written rules, tags, evidence stats (trades, win rate,
  expectancy R, profit factor), and source reference (model version / backtest
  run / manual).
- Links: typed synapses (`LINKS_TO`, `COMBINES_WITH`, `CONFIRMS`, `USES`,
  `TRADES_IN`, `EVIDENCE_FROM`, …) with weights.
- Storage: knowledge lives only in `BrainNodes`/`BrainLinks` rows (no files);
  graph stats expose `storage_bytes_estimate` / `avg_node_bytes_estimate`
  (UTF-8 text payload + fixed per-row overhead estimate), shown as a
  "Brain storage (est.)" card on `/second-brain`.
- Layout is a force relaxation on load; dragging a node saves its position
  (`PUT /brain/nodes/{id}/position`). Pan with background drag, zoom with
  scroll/buttons. WIN nodes render as amber hubs; the highest-degree nodes get
  the coloured hub palette from the reference visualisation.

## Harvest (one click)

`POST /brain/harvest` scans existing evidence and saves **only winners**:

- Backtest runs (`COMPLETED`, positive expectancy, PF > 1.0, ≥30 trades) —
  expectancy R derived from per-trade expectancy / initial risk budget.
- Trained models whose `test_thresholded` (or `validation_thresholded`)
  metrics show ≥50 trades, expectancy > 0R, PF ≥ 1.0.

Harvest is idempotent (keyed by source type + reference) and links every
winner to the `GoldAI Core` hub; model winners also get an evidence node.

**Unlimited growth, stronger-only replacement:** new winners are always
added without any cap. Re-harvesting the same strategy (by source reference,
or by title for manual saves) only replaces the saved node when the incoming
evidence is stronger — higher computed strength, then expectancy, profit
factor, and trade count — i.e. more chance of winning. Equal/weaker evidence
is counted as `skipped_weaker` and the saved version is kept untouched.

**Winning trades as satellites:** harvest also imports every winning trade as
a small `TRADE` neuron linked `WIN_TRADE_OF` to its strategy hub — demo
trades (`FORWARD`, per closed winning demo trade, hub = aggregate per model)
and backtest trades (`BacktestTrades.NetPnL > 0`, deduplicated across runs by
entry/exit/direction/price signature). Trade nodes render as tiny orange
satellites orbiting their hub, so the graph can grow to thousands of winning
trades without slowing the layout (force relaxation runs only on core nodes).

## Scenario recall (same scenario, past win)

Every harvested winning trade now also stores a structured `scenario`
inside its node `Notes` JSON (`type: "scenario_memory"`, or the `scenario`
key alongside `news_memory` for demo wins): direction, model version,
timeframe, session (derived from entry UTC hour), hour, entry/SL/TP prices,
spread, BUY/SELL/HOLD probabilities from the originating signal, and the
point-in-time news snapshot (bias/mode/pillars/reasons). Backtest wins
store direction, session, entry/exit times and prices.

`BrainService.find_similar_wins(current_scenario)` scores stored WIN
trade nodes against a new setup (0-100: direction 35, news bias 20, news
mode 10, pillar proximity 10, session 10, model 10, timeframe 5, plus up
to 10 indicator agreement; opposite direction is excluded). Matches score
`>= 50` (`RECALL_MIN_SCORE`) and are returned best-first with their average
expectancy-R. Legacy trade nodes without a `scenario` block are
reconstructed from `news_memory`, tags and `RulesText`.

Each scenario also carries an exact-core `fingerprint` (direction,
timeframe, session, model, news bias/mode/pillars — prices excluded):
equal fingerprints score 100 immediately as the exact same scenario.

**Exact saved details:** demo-win scenarios additionally store symbol,
opened/closed times, hold minutes, close price, SL/TP distances, R:R,
risk amount, lot size, realized PnL/R, the originating signal's candle
time/probabilities/eligibility note, and a point-in-time M15 indicator
snapshot (EMA 9/21/50, RSI 14, ATR 14, trend dir, EMA diffs, ADX, Bollinger
%B) reconstructed from stored candles up to the entry candle only. Backtest
wins store strategy, costs (spread/slippage/commission), gross/net PnL,
exit reason and hold time. Every scenario gets a human-readable
`exact_text` line, also appended to the node's `RulesText` and shown in the
`/second-brain` inspector.

Wiring: when **Use Second Brain Strategies** is ON, `SignalEngineService`
builds the current scenario in `evaluate_latest()` (before the signal is
marked eligible) and appends the recall verdict to the signal note, e.g.
`SECOND_BRAIN_CONFIRMED (...) · RECALL n=3 best=Win trade · Demo · 12 (85/100, avg +1.40R)`,
or `RECALL_NONE` when nothing similar has won before. Recall is advisory
(recorded, never blocks on its own); the pre-existing WIN-strategy
confirmation remains the hard gate. The `/second-brain` inspector shows
the saved scenario on each trade node, and the signals status reports
`recall_trade_count`.

**Execution recheck:** when the signals Second Brain toggle is ON,
`DemoExecutionService.execute_signal()` re-asks the brain (confirmation +
recall, scenario rebuilt exactly from the stored signal row) *before*
building the trade plan (SL/TP/lot). A failed confirmation blocks the
order with a 409 and sends nothing to MT5, so toggle/memory changes made
after signal creation are honoured. Toggle OFF = no-op recheck.

## Signal decider modes (`signals.engine_mode`)

One choice drives **both** signal generation and the execution recheck
(there are no per-path overrides; manual execution honours the same mode):

| Mode | Signal direction | At execution |
|---|---|---|
| `AI_ONLY` | AI predictor probabilities vs bundle thresholds | No brain check |
| `BRAIN_ONLY` | Second Brain memory alone (see below); AI probabilities are recorded on the signal but never vote | Brain must still decide the signal's direction, else blocked (409) |
| `BOTH` | AI decides; brain WIN-strategy confirmation hard-gates | Confirmation re-asked (hard gate), recall advisory |

Brain-only (`SignalEngineService._brain_only_decision`): (1) context recall
probes both directions (`find_similar_wins` ≥ 50; higher score, then higher
avg R, wins); (2) aggregate fallback over all WIN trade nodes — per
direction, average evidence (stored R, else PnL parsed from the win title;
backtest wins are stored direction-only, so they cannot reach a context
score). A direction needs ≥ 10 evidence wins and a ≥ 10% average-evidence
edge over the opposite direction, otherwise the signal is
`HOLD` (`BRAIN_ONLY_AMBIGUOUS` / `BRAIN_ONLY_NO_MATCH`). New demo wins are
harvested with full scenarios, so the context path strengthens over time.

API: `GET/POST /signals/mode` (`{"mode": "AI_ONLY"|"BRAIN_ONLY"|"BOTH"}`);
response is the brain status incl. `mode`. The legacy
`POST /signals/second-brain {"enabled": bool}` still works and maps to
`BOTH`/`AI_ONLY`; the legacy `signals.use_second_brain` setting is mirrored
(`true` unless `AI_ONLY`). When `signals.engine_mode` is unset it is derived
from the legacy toggle. *Recording* is separate from deciding and is
automatic/always-on: whenever a demo trade closes (reconcile-detected or
manual close), `harvest_wins()` runs and stores profitable trades as WIN
memory — regardless of mode. There is no Demo Trading recording toggle
anymore; the legacy `demo.second_brain_learning_enabled` setting and
`POST /demo-trading/second-brain` are kept for compatibility and ignored
(status always reports recording on).

> Operational note: the brain API lives in the backend process — after
> pulling code changes, restart the server on port 8000 or `/brain/*`
> returns 404 (stale process) and the page shows a request error.

API: `GET /brain/graph`, `POST/PUT/DELETE /brain/nodes`, `PUT /brain/nodes/{id}/position`,
`POST/DELETE /brain/links`, `POST /brain/harvest`.
