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

> Operational note: the brain API lives in the backend process — after
> pulling code changes, restart the server on port 8000 or `/brain/*`
> returns 404 (stale process) and the page shows a request error.

API: `GET /brain/graph`, `POST/PUT/DELETE /brain/nodes`, `PUT /brain/nodes/{id}/position`,
`POST/DELETE /brain/links`, `POST /brain/harvest`.
