"""Seed trading-fundamentals CONCEPT nodes into the Second Brain.

Idempotent: ``BrainService.create_node`` dedupes by title, and already
existing links are skipped. Summaries below are paraphrased in our own
words from the cited public sources (no copied text):

- BabyPips School of Pipsology: https://www.babypips.com/learn/forex
- Investopedia (support/resistance, position sizing, risk management)
- MeridianAlgo Learn-Quant (GitHub, MIT): position sizing frameworks
- jefrnc/start-your-quant (GitHub): risk docs (sizing, stops, limits)

These are ACTIVE concepts for knowledge/browsing. They intentionally do
not affect signal gating: confirmation reads only WIN strategies and
recall reads only WIN trade scenarios.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.database.session import SessionLocal  # noqa: E402
from app.models.brain import BrainNode  # noqa: E402
from app.services.brain.service import BrainService  # noqa: E402

BABYPIPS = "https://www.babypips.com/learn/forex"
BABYPIPS_SR = "https://www.babypips.com/learn/forex/trading-the-lines"
BABYPIPS_TA = "https://www.babypips.com/learn/forex/technical-analysis"
INV_SR = "https://investopedia.com/trading/support-and-resistance-basics"
INV_SIZING = "https://investopedia.com/articles/trading/09/determine-position-size.asp"
INV_RISK = "https://investopedia.com/articles/trading/09/risk-management.asp"
SYQ_RISK = "https://github.com/jefrnc/start-your-quant/blob/main/docs/risk"
LEARN_QUANT = "https://meridianalgo.github.io/Learn-Quant/Finance%20-%20Position%20Sizing"
ICT_SIZING = (
    "https://github.com/SrsBlack/ict-knowledge-library/blob/master/"
    "concepts/32-risk-management/position-sizing.md"
)

HUB_TITLE = "Fundamentals Library"

# (title, kind, timeframe, rules_text, tags)
FUNDAMENTALS: list[tuple[str, str, str | None, str, list[str]]] = [
    (
        "Fundamentals: Trend & Market Structure",
        "CONCEPT",
        "M15",
        "A trend is a sequence of higher highs/higher lows (uptrend) or lower "
        "highs/lower lows (downtrend); trading with the prevailing trend "
        "aligns entries with the dominant order flow and avoids counter-trend "
        "exhaustion. Moving averages (e.g. EMA 9/21/50 slope and stacking) are "
        "the standard trend filter — GoldAI encodes this as trend_dir and "
        "ema_21_50_diff_atr features. Ranging markets (no HH/HL or LH/LL "
        "structure) call for mean-reversion logic or standing aside.\n"
        f"Sources: {BABYPIPS_TA} ; {BABYPIPS}",
        ["fundamentals", "trend", "market-structure", "ema"],
    ),
    (
        "Fundamentals: Support & Resistance",
        "CONCEPT",
        "M15",
        "Support is a price zone where buying pressure has repeatedly stopped "
        "a decline; resistance is where selling pressure has repeatedly stopped "
        "a rise. Traders use bounces at support / failures at resistance, or "
        "breakouts through them, and a broken level often flips role (support "
        "becomes resistance). Long rejection wicks at a level show buyers or "
        "sellers defending it. GoldAI's model uses indicator features rather "
        "than explicit drawn levels, so treat levels as context, not signals.\n"
        f"Sources: {INV_SR} ; {BABYPIPS_SR} ; {BABYPIPS}",
        ["fundamentals", "support-resistance", "price-action"],
    ),
    (
        "Fundamentals: Momentum & RSI",
        "CONCEPT",
        "M15",
        "Momentum measures how fast price is moving in one direction; RSI "
        "(0-100) gauges recent gain/loss speed — rising through 50-70 suggests "
        "strength, falling toward 30 weakness. Overbought (RSI>70) does not "
        "mean 'sell now': in trends momentum can stay extreme. Use momentum "
        "to confirm trend trades and divergence (price new high, RSI lower "
        "high) as a warning sign. GoldAI includes rsi_14 and "
        "momentum_14_atr as features.\n"
        f"Sources: {BABYPIPS_TA} ; {BABYPIPS}",
        ["fundamentals", "momentum", "rsi", "indicators"],
    ),
    (
        "Fundamentals: Volatility & ATR",
        "CONCEPT",
        "M15",
        "Volatility is how widely price swings; ATR (average true range) "
        "quantifies it in price points. Size stops by volatility (e.g. "
        "GoldAI execution uses SL = 1.0xATR, TP = 1.5xATR) and scale position "
        "size inversely with volatility so dollar risk stays constant "
        "(volatility targeting: when volatility doubles, halve size). Wide "
        "spreads relative to ATR signal dead/expensive conditions.\n"
        f"Sources: {LEARN_QUANT} ; {SYQ_RISK} ; {INV_RISK}",
        ["fundamentals", "volatility", "atr", "stops"],
    ),
    (
        "Fundamentals: Risk Per Trade & Expectancy",
        "CONCEPT",
        None,
        "Expectancy per trade = win_rate x avg_win_R - loss_rate x avg_loss_R. "
        "A system needs positive expectancy after costs; win rate alone says "
        "nothing (a 61% win rate can still lose money). Profit factor = gross "
        "wins / gross losses. GoldAI's brain only promotes strategies with "
        ">=30 trades, expectancy > 0R and PF >= 1.0 to WIN. Risk per trade "
        "(GoldAI default 0.25% of equity) caps how much one loss can hurt: "
        "even a good system has losing streaks, and compounding means "
        "surviving drawdowns matters more than any single trade.\n"
        f"Sources: {INV_RISK} ; {LEARN_QUANT} ; {SYQ_RISK}",
        ["fundamentals", "risk-management", "expectancy", "profit-factor"],
    ),
    (
        "Fundamentals: Position Sizing",
        "CONCEPT",
        None,
        "Position sizing converts risk intent into lots: dollar_risk = equity "
        "x risk_pct; size = dollar_risk / (SL distance x contract value per "
        "point). Fixed-fractional sizing (constant % risk per trade) is the "
        "professional default. The Kelly criterion gives a growth-optimal "
        "fraction from win probability and odds, but full Kelly drawdowns are "
        "unbearable — half-Kelly or less. Over-betting can ruin a positive-"
        "expectancy system (risk of ruin); estimate it with Monte Carlo over "
        "the strategy's R distribution. GoldAI's RiskEngine computes the lot "
        "from the configured risk % and ATR-based SL distance.\n"
        f"Sources: {LEARN_QUANT} ; {INV_SIZING} ; {ICT_SIZING} ; {SYQ_RISK}",
        ["fundamentals", "position-sizing", "kelly", "risk-of-ruin"],
    ),
    (
        "Fundamentals: Risk-Reward & Trade Management",
        "CONCEPT",
        "M15",
        "Every trade risks 1R (distance to stop loss) to make a multiple at "
        "the target; GoldAI execution targets 1.5R (TP = 1.5xATR vs SL = "
        "1.0xATR). Place stops beyond structure/noise (volatility-scaled), "
        "never widen a stop to avoid a loss, and do not chase entries that "
        "have drifted far from the signal reference price — GoldAI's "
        "entry-drift gate (default 1.0xATR, user-adjustable) rejects late "
        "fills. Asymmetric payoff design (small defined loss, larger target) "
        "is what makes expectancy positive even at moderate win rates.\n"
        f"Sources: {SYQ_RISK} ; {INV_RISK} ; {BABYPIPS}",
        ["fundamentals", "risk-reward", "stop-loss", "take-profit", "rr"],
    ),
    (
        "Fundamentals: Sessions & Liquidity Timing",
        "CONCEPT",
        "M15",
        "Forex/gold liquidity follows the global session clock: Tokyo is "
        "quietest, London open and the London/New York overlap are the most "
        "active windows (tighter spreads, stronger moves), and spreads widen "
        "around rollover and major news. GoldAI scenarios fingerprint the "
        "session (Tokyo/London/NewYork/Sydney by UTC hour) so recall can "
        "match 'same session' wins. Avoid trading into illiquid, wide-spread "
        "conditions unless the strategy is built for them.\n"
        f"Sources: {BABYPIPS} ; {INV_RISK}",
        ["fundamentals", "sessions", "liquidity", "timing"],
    ),
    (
        "Fundamentals: News & Macro Drivers for Gold",
        "CONCEPT",
        "H1",
        "Gold reacts strongly to US macro surprises (CPI, PCE, nonfarm "
        "payrolls, jobless claims) and central-bank guidance: hotter "
        "inflation/jobs data typically lifts US yields and the dollar, which "
        "pressures gold (gold pays no yield, so real yields are its "
        "opportunity cost), while weak data does the reverse. GoldAI scores "
        "this as news bias from macro pillars and stores 10-year FRED event "
        "studies in the brain (see the Event Study strategy nodes); the news "
        "gate can block or require confluence for auto-execution around "
        "releases.\n"
        f"Sources: {BABYPIPS} ; {INV_RISK}",
        ["fundamentals", "news", "macro", "gold-drivers", "cpi", "fomc"],
    ),
    (
        "Fundamentals: Candlestick & Price Action Basics",
        "CONCEPT",
        "M15",
        "Each candle encodes open/high/low/close: body shows buyer vs seller "
        "control, long shadows show rejection of a price area, and patterns "
        "like engulfing show momentum shifts. Price action is probabilistic "
        "context, not certainty — combine it with trend, location (support/"
        "resistance) and risk limits. GoldAI's model consumes aggregated "
        "indicator features derived from candles rather than raw patterns.\n"
        f"Sources: {BABYPIPS_SR} ; {BABYPIPS_TA} ; {BABYPIPS}",
        ["fundamentals", "candlesticks", "price-action", "patterns"],
    ),
    (
        "Fundamentals: Backtesting, Forward Testing & Validation",
        "CONCEPT",
        None,
        "Backtests measure a rule on historical data; their value depends on "
        "honest validation: fit on train, select thresholds on a separate "
        "validation split, report once on untouched test data, and prefer "
        "walk-forward evaluation to avoid curve-fitting. A strategy earns "
        "trust only after forward (demo/live) evidence too — GoldAI's brain "
        "gate (>=30 trades, expectancy > 0R, PF >= 1.0) applied separately to "
        "backtests, models and forward demo performance encodes exactly this. "
        "Past performance never guarantees future results.\n"
        f"Sources: {LEARN_QUANT} ; {SYQ_RISK} ; {INV_RISK}",
        ["fundamentals", "backtesting", "validation", "walk-forward"],
    ),
    (
        "Fundamentals: Trading Psychology & Discipline",
        "CONCEPT",
        None,
        "The main risks are behavioral: revenge trading after losses, "
        "over-sizing, moving stops, and chasing late entries. Defences are "
        "systematic: fixed fractional risk, pre-defined SL/TP per trade, "
        "cooldowns between trades, daily loss cutoffs, an emergency stop, "
        "and journaling every trade (signal, scenario, result) so decisions "
        "can be reviewed as data. GoldAI enforces several of these in code "
        "(risk gates, cooldown, drift rejection, wins-only brain journal); "
        "the operator's job is not to override them impulsively.\n"
        f"Sources: {BABYPIPS} ; {INV_RISK} ; {SYQ_RISK}",
        ["fundamentals", "psychology", "discipline", "journaling"],
    ),
    (
        "Technique: Triple-Barrier Labeling (GoldAI)",
        "TECHNIQUE",
        "M15",
        "GoldAI's internal labeling method: from each candle, watch forward "
        "until price hits a take-profit barrier first (BUY), a stop-loss "
        "barrier first (SELL), or neither within a time horizon (HOLD). "
        "These path-dependent labels (not just next-candle direction) train "
        "the classifier, and thresholded expectancy is measured in R "
        "multiples of the stop distance. Implemented in "
        "ai/labeling/triple_barrier.py.\n"
        "Source: internal — GoldAI codebase (ai/labeling/triple_barrier.py, "
        "ai/training/calib­ration.py threshold sweep).",
        ["technique", "triple-barrier", "labeling", "internal"],
    ),
]

ICT_LIB = "https://github.com/SrsBlack/ict-knowledge-library/blob/master"
BABYPIPS_MID = "https://www.babypips.com/learn/forex/middle-school"
BABYPIPS_FIB = "https://www.babypips.com/learn/forex/fibonacci-who"
BABYPIPS_DIV = "https://www.babypips.com/learn/forex/9-rules-for-trading-divergences"
INV_PA = "https://www.investopedia.com/articles/active-trading/110714/introduction-price-action-trading-strategies.asp"
LEARN_QUANT_REPO = "https://github.com/MeridianAlgo/Learn-Quant"

# Advanced layer: ICT/smart-money concepts, divergences, multi-timeframe
# logic, intermarket drivers and quant risk. Summarized in our own words;
# GoldAI relevance notes state plainly where the system only approximates
# a concept with features (it computes no order blocks/FVGs explicitly).
ADVANCED_FUNDAMENTALS: list[tuple[str, str, str | None, str, list[str]]] = [
    (
        "Advanced: Market Structure Shift & Breaks (BOS/CHoCH)",
        "CONCEPT",
        "M15",
        "Market structure is the sequence of swing highs/lows. A Break of "
        "Structure (BOS) is price extending the trend through the last swing; "
        "a Change of Character (CHoCH) is the first break against the trend "
        "(e.g. a downtrend making a higher high), warning the trend may be "
        "flipping. ICT/SMC traders mark structure on a higher timeframe for "
        "bias and use lower-timeframe shifts only for entry timing. GoldAI "
        "approximates trend with EMA slope/stack and trend_dir features, not "
        "explicit swing marking.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {INV_PA} ; {BABYPIPS_TA}",
        ["advanced", "market-structure", "bos", "choch", "smart-money"],
    ),
    (
        "Advanced: Liquidity Pools, Sweeps & Stop Hunts",
        "CONCEPT",
        "M15",
        "Liquidity pools are where stops cluster: below equal lows / above "
        "equal highs, round numbers, and obvious trendlines. A 'sweep' is a "
        "brief raid through such a pool that grabs those stops and reverses "
        "(inducement), often right before the real move — chasing the sweep "
        "breakout is how retail traders get trapped. ICT flow: sweep "
        "external liquidity, shift structure, then enter on the retracement. "
        "GoldAI's entry-drift and spread gates partially protect against "
        "chasing such spikes, but it does not explicitly detect sweeps.\n"
        f"Sources: {ICT_LIB}/concepts/02-liquidity/internal-range-liquidity.md ; "
        f"{ICT_LIB}/READING-ORDER.md",
        ["advanced", "liquidity", "stop-hunt", "smart-money", "ict"],
    ),
    (
        "Advanced: Order Blocks & Mitigation",
        "CONCEPT",
        "M15",
        "An order block is the last opposing candle(s) before an impulsive "
        "move that shifts structure — the footprint of large orders filled "
        "there. Price returning to a still-valid bullish order block is "
        "watched for long entries (and vice versa), with invalidation if "
        "price closes through it; a 'mitigation block' is a failed order "
        "block revisited. Quality filters: displacement through structure "
        "plus a fair-value gap. GoldAI does not compute order blocks; "
        "this is knowledge-layer context only.\n"
        f"Sources: {ICT_LIB}/concepts/07-order-blocks/order-block-criteria.md ; "
        f"{ICT_LIB}/concepts/05-pd-arrays/pd-array-hierarchy.md",
        ["advanced", "order-blocks", "mitigation", "smart-money", "ict"],
    ),
    (
        "Advanced: Fair Value Gaps & Imbalances",
        "CONCEPT",
        "M15",
        "A fair value gap (FVG) is a three-candle imbalance: on the third "
        "candle, price trades entirely above the first candle's high "
        "(bullish gap) or below its low (bearish gap), leaving an untraded "
        "zone in the middle candle's range. ICT traders expect price to "
        "rebalance toward the gap (consequent encroachment = its 50% level) "
        "and watch for entries there after a structure shift. Gaps that "
        "remain unfilled act as magnets/targets. GoldAI does not detect "
        "FVGs explicitly (Bollinger %B and EMA distance proxy stretch).\n"
        f"Sources: {ICT_LIB}/concepts/06-fair-value-gaps/fair-value-gap.md ; "
        f"{ICT_LIB}/READING-ORDER.md",
        ["advanced", "fair-value-gap", "imbalance", "ict", "smart-money"],
    ),
    (
        "Advanced: Premium, Discount & Fibonacci Equilibrium",
        "CONCEPT",
        "H1",
        "Split a dealing range (swing low to swing high) at 50%: above is "
        "'premium' (expensive — prefer sells/shorts), below 'discount' "
        "(cheap — prefer buys/longs). Fibonacci retracements refine this: "
        "61.8% is the deepest commonly watched pullback, 78.6% the last major "
        "level before the move is erased; confluence with a trendline or "
        "horizontal level strengthens the zone. Never trade a Fib level in "
        "isolation — confluence and structure first. GoldAI features are "
        "indicator-based, so this is context-layer knowledge.\n"
        f"Sources: {BABYPIPS_FIB} ; {BABYPIPS} ; "
        f"{ICT_LIB}/concepts/05-pd-arrays/pd-array-hierarchy.md",
        ["advanced", "premium-discount", "fibonacci", "equilibrium"],
    ),
    (
        "Advanced: Divergence & Momentum Exhaustion",
        "CONCEPT",
        "M15",
        "Divergence exists when the slope between indicator extremes "
        "(e.g. RSI highs/lows) differs from the slope between price extremes: "
        "price makes a higher high while RSI makes a lower high = bearish "
        "momentum exhaustion. It is a warning, not a trigger — in strong "
        "trends divergence can repeat many times before any reversal, so "
        "traders require a confirming structure break (see BabyPips' rules: "
        "fit the trendline to indicator extremes, wait for the cross back). "
        "GoldAI has RSI/momentum features but no explicit divergence logic.\n"
        f"Sources: {BABYPIPS_DIV} ; {BABYPIPS_MID} ; {BABYPIPS_TA}",
        ["advanced", "divergence", "rsi", "momentum", "exhaustion"],
    ),
    (
        "Advanced: Multi-Timeframe Alignment",
        "TECHNIQUE",
        "M15",
        "Align bias top-down: higher timeframe (H1/H4) defines trend bias "
        "and key zones, then the execution timeframe (M15) times the entry "
        "on pullbacks/structure shifts in that direction. Trading against "
        "the higher-timeframe trend fights the dominant order flow. GoldAI "
        "builds multi-timeframe features (build_multi_timeframe_features) so "
        "the model sees indicators computed across timeframes at once — the "
        "machine-learning equivalent of top-down alignment.\n"
        f"Sources: {INV_PA} ; {BABYPIPS_TA} ; internal: ai/features/pipeline.py",
        ["advanced", "multi-timeframe", "mtf", "top-down", "technique"],
    ),
    (
        "Advanced: Intermarket Drivers — Dollar, Real Yields & Gold/Silver",
        "CONCEPT",
        "H1",
        "Gold is a zero-yield asset: when US real yields (inflation-adjusted "
        "Treasury yields) and the dollar rise, holding gold becomes relatively "
        "less attractive and it tends to fall; falling real yields/dollar or "
        "safe-haven demand lifts it. The gold/silver ratio and cross-asset "
        "risk appetite (equities vs havens) add regime context. GoldAI's news "
        "engine scores macro surprises (CPI/PCE/NFP/FOMC) into pillars and "
        "the brain stores 10-year FRED event studies per release — link "
        "those Event Study nodes when researching a release type.\n"
        f"Sources: {BABYPIPS} ; {INV_RISK} ; internal: GoldAI news bias + FRED event studies",
        ["advanced", "intermarket", "dxy", "real-yields", "gold-drivers"],
    ),
    (
        "Advanced: Volatility Regimes & Market States",
        "CONCEPT",
        "M15",
        "Markets alternate between regimes: trending (directional, momentum "
        "works), ranging (mean-reversion works) and high-volatility stress "
        "(spreads/gaps blow out). ADX rising suggests trend strength; ATR "
        "expanding vs its recent average flags regime change. Position size "
        "and stop width should scale with the current regime (volatility "
        "targeting), and strategies should be evaluated per-regime — a "
        "trend model tested only in a downtrend (see s260) is regime-biased. "
        "GoldAI features include adx_14 and ATR-normalized distances.\n"
        f"Sources: {LEARN_QUANT_REPO} ; {SYQ_RISK} ; {BABYPIPS_TA}",
        ["advanced", "regime", "volatility", "adx", "market-states"],
    ),
    (
        "Advanced: Kill Zones & Intraday Manipulation Windows",
        "CONCEPT",
        "M15",
        "ICT 'kill zones' are the high-liquidity intraday windows when "
        "institutional order flow concentrates — principally the London open "
        "and the New York session (especially their overlap), often preceded "
        "by manipulation (false moves/sweeps) before the real directional "
        "leg. Trading only inside liquid windows improves fills and reduces "
        "spread drag; quiet Asian range conditions favour patience or "
        "range logic. GoldAI fingerprints the session of every signal and "
        "winning trade (Tokyo/London/NewYork/Sydney) for exactly this "
        "context in recall.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {BABYPIPS}",
        ["advanced", "kill-zones", "sessions", "liquidity", "ict"],
    ),
    (
        "Advanced: Drawdown, Monte Carlo & Risk of Ruin",
        "CONCEPT",
        None,
        "Expectancy alone hides path risk: shuffle a system's historical R "
        "multiples (Monte Carlo / bootstrap) to estimate the distribution of "
        "drawdowns, worst loss streaks and risk of ruin at a given bet size. "
        "If ruin probability is meaningful (>~5%), size down or improve the "
        "edge first. Maximum adverse excursion (how deep a trade goes "
        "underwater before working) informs realistic stop placement. "
        "GoldAI caps this with fixed-fractional risk, daily-loss and "
        "drawdown cutoffs, trade cooldowns and an emergency stop.\n"
        f"Sources: {LEARN_QUANT} ; {SYQ_RISK} ; {INV_RISK}",
        ["advanced", "monte-carlo", "drawdown", "risk-of-ruin", "quant"],
    ),
    (
        "Advanced: Correlation & Stacked Portfolio Risk",
        "CONCEPT",
        None,
        "Correlated positions are one bet repeated: three gold longs are not "
        "diversification, they are 3x heat on a single factor. Portfolio "
        "risk is the sum of open R (portfolio heat) plus gap/event risk of "
        "correlated exposures. Estimate correlations from returns, cap total "
        "heat, and beware correlations converging to 1 in stress. GoldAI "
        "enforces max concurrent positions (user-set, currently 3) and "
        "per-trade risk % as the single-symbol version of this control.\n"
        f"Sources: {LEARN_QUANT_REPO} ; {BABYPIPS} ; {INV_RISK}",
        ["advanced", "correlation", "portfolio-heat", "diversification"],
    ),
]

SMC_ICT_FUNDAMENTALS: list[tuple[str, str, str | None, str, list[str]]] = [
    (
        "SMC/ICT: Smart Money Concepts Framework Overview",
        "CONCEPT",
        "M15",
        "Smart Money Concepts (SMC), as taught in ICT (Inner Circle Trader) "
        "material, reads price through institutional order flow: market "
        "structure shifts, liquidity pools and raids, premium/discount "
        "entries (order blocks, fair value gaps, breakers), and time "
        "(sessions/killzones when institutions are active). The working "
        "sequence is: higher-timeframe bias -> draw on liquidity -> sweep/"
        "displacement -> structure shift -> entry at a PD array -> target "
        "the next opposing array. Treat ICT vocabulary as one chart-reading "
        "framework among many: every rule still needs backtesting/forward "
        "evidence before capital follows it (see the Validation node).\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {ICT_LIB}/INDEX.md ; {INV_PA}",
        ["smc", "ict", "smart-money", "framework"],
    ),
    (
        "SMC/ICT: Internal vs External Market Structure (IRL/ERL)",
        "CONCEPT",
        "H1",
        "External structure is the primary trend (major swing highs/lows on "
        "the higher timeframe); internal structure is the smaller swings "
        "inside the current dealing range. Internal range liquidity (IRL) "
        "is drawn toward first inside that range, while external range "
        "liquidity (ERL) is the major highs/lows beyond it. ICT traders "
        "expect price to chew through internal liquidity on the way to "
        "external liquidity, so internal BOS alone is weak evidence — the "
        "external swing break is the meaningful shift.\n"
        f"Sources: {ICT_LIB}/concepts/02-liquidity/internal-range-liquidity.md ; "
        f"{ICT_LIB}/READING-ORDER.md",
        ["smc", "ict", "internal-structure", "external-structure", "irl", "erl"],
    ),
    (
        "SMC/ICT: Buy-Side / Sell-Side Liquidity & Equal Highs/Lows",
        "CONCEPT",
        "M15",
        "Buy-side liquidity rests above equal highs (stop-buy orders cluster "
        "there); sell-side liquidity rests below equal lows. 'Relative equal "
        "highs/lows' (near-equal but not identical) still pool stops. Price "
        "often raids these pools — briefly taking the level, triggering "
        "stops, then reversing (a sweep/inducement) — before the genuine "
        "move. Entries against the raid only qualify after displacement and "
        "a structure shift confirm the reversal; fading every spike into a "
        "pool is how traders get run over in trends.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; "
        f"{ICT_LIB}/concepts/02-liquidity/internal-range-liquidity.md",
        ["smc", "ict", "liquidity", "equal-highs", "equal-lows", "sweep"],
    ),
    (
        "SMC/ICT: Dealing Range & PD Array Hierarchy",
        "CONCEPT",
        "H1",
        "ICT ranks the arrays price meets travelling from equilibrium (50% "
        "of the dealing range) outward, by depth not quality: (1) mitigation "
        "block, (2) breaker, (3) liquidity void, (4) fair value gap, (5) "
        "order block, (6) rejection block (read off candle bodies), (7) old "
        "high/old low. Walk the list as a checklist from current price — "
        "most arrays will be absent. A breaker between price and a farther "
        "array takes precedence and caps the expected excursion. Fresh "
        "(unmitigated), higher-timeframe-confluent, killzone-aligned arrays "
        "raise conviction within a type. Paraphrased from the ICT library's "
        "PD-array hierarchy file.\n"
        f"Sources: {ICT_LIB}/concepts/05-pd-arrays/pd-array-hierarchy.md",
        ["smc", "ict", "pd-arrays", "dealing-range", "hierarchy"],
    ),
    (
        "SMC/ICT: Consequent Encroachment & FVG Variants (IFVG, BPR)",
        "CONCEPT",
        "M15",
        "Consequent encroachment (CE) is the 50% level of a fair value gap — "
        "ICT's preferred reaction point inside the gap. An Inversion FVG "
        "(IFVG) is a gap that got traded through and flips role, acting "
        "support/resistance on the retest. A Balanced Price Range (BPR) is "
        "where bullish and bearish FVGs overlap, a high-probability "
        "reaction zone. Gaps either rebalance immediately (price returns "
        "98%+) or stay open as draw magnets; always pair gap entries with "
        "structure shift + premium/discount location.\n"
        f"Sources: {ICT_LIB}/concepts/06-fair-value-gaps/fair-value-gap.md ; "
        f"{ICT_LIB}/READING-ORDER.md",
        ["smc", "ict", "fvg", "consequent-encroachment", "ifvg", "bpr"],
    ),
    (
        "SMC/ICT: Order Block Criteria & Propulsion",
        "CONCEPT",
        "M15",
        "A valid order block is the last opposite-direction candle(s) before "
        "an impulsive displacement that breaks structure and leaves a fair "
        "value gap — the presumed footprint of institutional orders. "
        "Unmitigated (never revisited) blocks are stronger than mitigated "
        "ones; a propulsion block is an order block that price taps "
        "mid-trend to continue. ICT distinguishes these from classical "
        "supply/demand zones by the displacement+shift requirement, not "
        "just 'price was here before'. GoldAI does not detect order blocks "
        "explicitly.\n"
        f"Sources: {ICT_LIB}/concepts/07-order-blocks/order-block-criteria.md ; "
        f"{ICT_LIB}/READING-ORDER.md",
        ["smc", "ict", "order-blocks", "propulsion", "displacement"],
    ),
    (
        "SMC/ICT: Breaker & Mitigation Blocks",
        "CONCEPT",
        "M15",
        "A breaker block is a failed order block: the zone that was supposed "
        "to hold price instead breaks through and, on the retest from the "
        "other side, acts as support (bullish breaker) or resistance "
        "(bearish breaker). A mitigation block is the shallow first array "
        "outward from equilibrium in the hierarchy — often simply the "
        "origin candle of a small failed move. In ICT's hierarchy a breaker "
        "caps the excursion: arrays beyond it are not expected to trade, "
        "so do not target an order block sitting behind a breaker.\n"
        f"Sources: {ICT_LIB}/concepts/08-breaker-blocks/breaker-block.md ; "
        f"{ICT_LIB}/concepts/08-breaker-blocks/mitigation-block.md ; "
        f"{ICT_LIB}/concepts/05-pd-arrays/pd-array-hierarchy.md",
        ["smc", "ict", "breaker", "mitigation", "pd-arrays"],
    ),
    (
        "SMC/ICT: Optimal Trade Entry (OTE)",
        "TECHNIQUE",
        "M15",
        "OTE is the deepest, highest-confluence slice of a displacement leg: "
        "the 62%-79% Fibonacci retracement zone (ICT sweet spots 62, 70.5, "
        "79) of the impulse that shifted structure, taken only in discount "
        "for longs / premium for shorts and ideally overlapping an FVG CE or "
        "order block. It is an entry-refinement technique for when price "
        "retraces — not a prediction that price must reach it. Size/stop "
        "still come from the structure invalidating the idea.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {BABYPIPS_FIB} ; {BABYPIPS}",
        ["smc", "ict", "ote", "fibonacci", "entry"],
    ),
    (
        "SMC/ICT: Judas Swing",
        "CONCEPT",
        "M15",
        "A Judas swing is a sharp false move in the opposite direction of "
        "the intended trade, typically early in a killzone: price first "
        "raids likely stops / prints the 'wrong-way' leg, then reverses "
        "violently once liquidity is secured — the manipulation phase of "
        "Power of Three. The lesson for entries: the first breakout poke in "
        "volatile windows is suspect; wait for the sweep + displacement "
        "back through structure before committing.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {ICT_LIB}/INDEX.md",
        ["smc", "ict", "judas-swing", "manipulation", "killzone"],
    ),
    (
        "SMC/ICT: Turtle Soup",
        "TECHNIQUE",
        "H1",
        "Turtle Soup is a fade of a failed breakout: price spikes beyond a "
        "prior swing high/low (often equal highs/lows) just enough to "
        "trigger breakout stops, then closes back inside the range. ICT "
        "entries layer this with SMT divergence and a higher-timeframe "
        "level. It is a counter-trend liquidity play: without the sweep + "
        "close back inside + structure shift, a 'soup' is just a breakout "
        "continuation — confirmation is mandatory.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {INV_PA}",
        ["smc", "ict", "turtle-soup", "false-breakout", "liquidity"],
    ),
    (
        "SMC/ICT: SMT Divergence",
        "CONCEPT",
        "M15",
        "SMT (Smart Money Technique) divergence compares two correlated "
        "instruments (e.g. gold vs silver, ESD vs NQ in ICT examples): one "
        "takes out its prior swing high/low while the other fails to — the "
        "leader is showing manipulation (raid) while the laggard refuses, "
        "hinting the raid leg will reverse. Used as confluence at liquidity "
        "sweeps, never standalone. For GoldAI users the natural pair is "
        "XAUUSD vs XAGUSD/silver or gold vs the dollar index proxies.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {ICT_LIB}/INDEX.md",
        ["smc", "ict", "smt", "divergence", "correlation"],
    ),
    (
        "SMC/ICT: Power of Three (Accumulation–Manipulation–Distribution)",
        "CONCEPT",
        "H1",
        "Power of Three (PO3/AMD) frames a dealing range in three phases: "
        "accumulation (sideways base/range), manipulation (false move that "
        "grabs liquidity / Judas swing in the opposite direction), then "
        "distribution/expansion (the real directional leg). It applies "
        "intraday (session range -> sweep -> move) and on higher timeframes "
        "(weekly range -> manipulation day -> expansion). Entries belong in "
        "distribution after manipulation confirms via structure shift; "
        "trading the manipulation leg is the classic trap PO3 warns about.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {ICT_LIB}/INDEX.md",
        ["smc", "ict", "power-of-three", "amd", "po3"],
    ),
    (
        "SMC/ICT: IPDA Lookbacks & Institutional Ranges",
        "CONCEPT",
        "D1",
        "IPDA (Interbank Price Delivery Algorithm) lookbacks frame dealing "
        "ranges over 20, 40 and 60 trading days: ICT watches where price "
        "sits inside those ranges (premium/discount), which old highs/lows "
        "of the lookback windows act as magnets, and how the range expands "
        "or leaves imbalance behind. Practically: mark the 20/40/60-day "
        "high/low and midpoint; bias trades toward extremes of the larger "
        "ranges and target the next lookback level as draw on liquidity.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {ICT_LIB}/INDEX.md",
        ["smc", "ict", "ipda", "lookback", "dealing-range"],
    ),
    (
        "SMC/ICT: Quarterly Theory & True Opens",
        "CONCEPT",
        "D1",
        "Quarterly Theory divides each period (year/month/week/day, and "
        "90-minute quarters intraday) into quarters Q1-Q4: Q1 often "
        "accumulates, Q2 manipulates, Q3 distributes, Q4 closes the range — "
        "a fractal map for where manipulation vs expansion is likely. The "
        "'true open' (actual period open, e.g. true daily/weekly open) is a "
        "reference level: price respecting it vs accepting through it "
        "informs intraday bias. Use as timing/context layer over structure "
        "and liquidity, never as a standalone signal.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {ICT_LIB}/INDEX.md",
        ["smc", "ict", "quarterly-theory", "true-open", "time"],
    ),
    (
        "SMC/ICT: Named Entry Models (2022, Silver Bullet, Unicorn)",
        "TECHNIQUE",
        "M15",
        "ICT's named models package the same primitives: the 2022 model "
        "(structure shift then entry at the FVG left behind), Silver Bullet "
        "(FVG entries inside defined intraday time windows), Unicorn (order "
        "block overlapped by its FVG inserted inside it), and Bread & Butter "
        "(Judas swing -> shift -> FVG entry). Treat every named model as a "
        "recipe to be backtested on your instrument/timeframe — GoldAI's "
        "own backtest-then-demo evidence gates apply unchanged. The model "
        "name adds no edge beyond its primitives.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; {ICT_LIB}/INDEX.md",
        ["smc", "ict", "models", "silver-bullet", "unicorn", "entry"],
    ),
    (
        "SMC/ICT: Draw on Liquidity & HTF Bias",
        "CONCEPT",
        "H1",
        "Every setup starts with bias + objective: the draw on liquidity "
        "(DOL) is the next pool/array price is likely magnetized toward — "
        "buyside liquidity above premium arrays or sellside below discount "
        "arrays. In an ICT bullish model you buy in discount expecting "
        "delivery toward buy-side liquidity; the mirror holds for bearish "
        "models. If you cannot state the DOL and the invalidation, there "
        "is no model — only a candle. GoldAI's scenario recall is the "
        "empirical cousin: it asks whether this setup previously delivered.\n"
        f"Sources: {ICT_LIB}/READING-ORDER.md ; "
        f"{ICT_LIB}/concepts/05-pd-arrays/pd-array-hierarchy.md",
        ["smc", "ict", "draw-on-liquidity", "bias", "htf"],
    ),
]

# (from_title, to_title, relation)
SEMANTIC_LINKS = [
    (
        "Fundamentals: Position Sizing",
        "Fundamentals: Risk Per Trade & Expectancy",
        "REQUIRES",
    ),
    ("Fundamentals: Volatility & ATR", "Fundamentals: Position Sizing", "INFORMS"),
    (
        "Fundamentals: Risk-Reward & Trade Management",
        "Fundamentals: Risk Per Trade & Expectancy",
        "USES",
    ),
    (
        "Fundamentals: Trend & Market Structure",
        "Fundamentals: Support & Resistance",
        "CONTEXT_FOR",
    ),
    (
        "Fundamentals: News & Macro Drivers for Gold",
        "Fundamentals: Sessions & Liquidity Timing",
        "INTERACTS_WITH",
    ),
    (
        "Technique: Triple-Barrier Labeling (GoldAI)",
        "Fundamentals: Backtesting, Forward Testing & Validation",
        "VALIDATED_BY",
    ),
    (
        "Advanced: Liquidity Pools, Sweeps & Stop Hunts",
        "Advanced: Market Structure Shift & Breaks (BOS/CHoCH)",
        "SEQUENCES_INTO",
    ),
    (
        "Advanced: Order Blocks & Mitigation",
        "Advanced: Fair Value Gaps & Imbalances",
        "VALIDATES_WITH",
    ),
    (
        "Advanced: Premium, Discount & Fibonacci Equilibrium",
        "Advanced: Fair Value Gaps & Imbalances",
        "OVERLAYS",
    ),
    (
        "Advanced: Multi-Timeframe Alignment",
        "Fundamentals: Trend & Market Structure",
        "APPLIES",
    ),
    (
        "Advanced: Volatility Regimes & Market States",
        "Fundamentals: Volatility & ATR",
        "EXTENDS",
    ),
    (
        "Advanced: Drawdown, Monte Carlo & Risk of Ruin",
        "Fundamentals: Position Sizing",
        "STRESSTESTS",
    ),
    (
        "Advanced: Correlation & Stacked Portfolio Risk",
        "Fundamentals: Risk Per Trade & Expectancy",
        "AGGREGATES",
    ),
    (
        "Advanced: Intermarket Drivers — Dollar, Real Yields & Gold/Silver",
        "Fundamentals: News & Macro Drivers for Gold",
        "EXPLAINS",
    ),
    (
        "Advanced: Kill Zones & Intraday Manipulation Windows",
        "Fundamentals: Sessions & Liquidity Timing",
        "REFINES",
    ),
    (
        "Advanced: Divergence & Momentum Exhaustion",
        "Fundamentals: Momentum & RSI",
        "ADVANCES",
    ),
    (
        "SMC/ICT: Dealing Range & PD Array Hierarchy",
        "Advanced: Fair Value Gaps & Imbalances",
        "RANKS",
    ),
    (
        "SMC/ICT: Dealing Range & PD Array Hierarchy",
        "Advanced: Order Blocks & Mitigation",
        "RANKS",
    ),
    (
        "SMC/ICT: Breaker & Mitigation Blocks",
        "SMC/ICT: Dealing Range & PD Array Hierarchy",
        "PART_OF",
    ),
    (
        "SMC/ICT: Optimal Trade Entry (OTE)",
        "Advanced: Premium, Discount & Fibonacci Equilibrium",
        "USES",
    ),
    (
        "SMC/ICT: Turtle Soup",
        "Advanced: Liquidity Pools, Sweeps & Stop Hunts",
        "FADES",
    ),
    (
        "SMC/ICT: SMT Divergence",
        "Advanced: Intermarket Drivers — Dollar, Real Yields & Gold/Silver",
        "COMPARES",
    ),
    (
        "SMC/ICT: Power of Three (Accumulation–Manipulation–Distribution)",
        "Advanced: Kill Zones & Intraday Manipulation Windows",
        "OPERATES_IN",
    ),
    (
        "SMC/ICT: Draw on Liquidity & HTF Bias",
        "SMC/ICT: Buy-Side / Sell-Side Liquidity & Equal Highs/Lows",
        "TARGETS",
    ),
    (
        "SMC/ICT: Internal vs External Market Structure (IRL/ERL)",
        "Advanced: Market Structure Shift & Breaks (BOS/CHoCH)",
        "REFINES",
    ),
    (
        "SMC/ICT: Named Entry Models (2022, Silver Bullet, Unicorn)",
        "SMC/ICT: Consequent Encroachment & FVG Variants (IFVG, BPR)",
        "ENTERS_WITH",
    ),
]


def main() -> None:
    db = SessionLocal()
    try:
        svc = BrainService(db=db)

        core = db.scalar(select(BrainNode).where(BrainNode.SourceRef == "goldai-core"))
        if core is None:
            core = svc.create_node(
                {
                    "title": "GoldAI Core",
                    "kind": "CONCEPT",
                    "source_type": "MANUAL",
                    "source_ref": "goldai-core",
                    "rules_text": "Central hub of the GoldAI Second Brain (XAU/USD M15).",
                }
            )

        hub = svc.create_node(
            {
                "title": HUB_TITLE,
                "kind": "CONCEPT",
                "source_type": "MANUAL",
                "source_ref": "fundamentals-library",
                "rules_text": (
                    "Index of trading-fundamentals concept/technique nodes "
                    "seeded from public educational sources (BabyPips, "
                    "Investopedia, Learn-Quant/MeridianAlgo, start-your-quant). "
                    "Knowledge layer only — does not gate signals."
                ),
                "tags": ["fundamentals", "library"],
            }
        )

        def link(source_id: int, target_id: int, relation: str) -> None:
            try:
                svc.create_link(source_id, target_id, relation, 1.0)
            except ValueError:
                pass  # already exists

        link(hub.BrainNodeID, core.BrainNodeID, "LINKS_TO")

        nodes_by_title = {hub.Title: hub}
        all_fundamentals = FUNDAMENTALS + ADVANCED_FUNDAMENTALS + SMC_ICT_FUNDAMENTALS
        for title, kind, timeframe, rules, tags in all_fundamentals:
            slug = (
                title.lower()
                .replace(" ", "-")
                .replace(":", "")
                .replace("/", "-")
                .replace("(", "")
                .replace(")", "")
                .replace("&", "and")
            )
            node = svc.create_node(
                {
                    "title": title,
                    "kind": kind,
                    "status": "ACTIVE" if kind == "CONCEPT" else "CANDIDATE",
                    "direction": "BOTH",
                    "timeframe": timeframe,
                    "rules_text": rules,
                    "source_type": "MANUAL",
                    "source_ref": f"fundamental-{slug}",
                    "tags": tags,
                }
            )
            nodes_by_title[title] = node
            link(node.BrainNodeID, hub.BrainNodeID, "LINKS_TO")
            print(f"seeded #{node.BrainNodeID} [{kind}] {title}")

        for from_title, to_title, relation in SEMANTIC_LINKS:
            src, dst = nodes_by_title.get(from_title), nodes_by_title.get(to_title)
            if src is not None and dst is not None:
                link(src.BrainNodeID, dst.BrainNodeID, relation)

        total = len(all_fundamentals)
        print(f"fundamentals hub #{hub.BrainNodeID}; {total} fundamentals seeded")
    finally:
        db.close()


if __name__ == "__main__":
    main()
