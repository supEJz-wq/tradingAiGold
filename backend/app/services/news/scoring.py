"""Deterministic macro-surprise and headline scoring rules for XAU/USD (Phase 2).

Zero external API calls or LLM dependencies: fast, auditable, and testable.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

BIAS_THRESHOLD = 0.20

# Higher actual than forecast -> BEARISH for Gold (stronger USD / higher yields).
_INVERSE_MACRO_KEYWORDS = (
    "core cpi",
    "cpi",
    "core pce",
    "pce",
    "ppi",
    "nonfarm",
    "nfp",
    "payroll",
    "retail sales",
    "gdp",
    "ism",
    "fomc",
    "rate decision",
)

# Higher actual than forecast -> BULLISH for Gold (weaker labor market / USD).
_DIRECT_MACRO_KEYWORDS = (
    "unemployment",
    "jobless claims",
    "initial claims",
)

_RELEVANCE_TERMS: dict[str, float] = {
    "xau/usd": 0.65,
    "xauusd": 0.65,
    "gold": 0.45,
    "bullion": 0.45,
    "fomc": 0.45,
    "federal reserve": 0.40,
    "powell": 0.35,
    "fed ": 0.30,
    "inflation": 0.30,
    "cpi": 0.40,
    "pce": 0.40,
    "ppi": 0.30,
    "nfp": 0.40,
    "nonfarm": 0.40,
    "payroll": 0.35,
    "treasury": 0.25,
    "yield": 0.25,
    "dxy": 0.35,
    "us dollar": 0.30,
    "dollar": 0.20,
    "tariff": 0.30,
    "geopolit": 0.30,
    "safe-haven": 0.35,
    "safe haven": 0.35,
    "central bank": 0.30,
    "rate cut": 0.35,
    "rate hike": 0.35,
    "interest rate": 0.30,
}

# Positive weight = BULLISH Gold; Negative weight = BEARISH Gold.
_SENTIMENT_PHRASES: list[tuple[str, float]] = [
    # Macro / Fed policy (strongest weights)
    ("dovish", 0.55),
    ("rate cut", 0.50),
    ("cuts rates", 0.50),
    ("cut rates", 0.50),
    ("cooler than expected", 0.50),
    ("cooling inflation", 0.45),
    ("below forecast", 0.45),
    ("misses forecast", 0.40),
    ("weak payroll", 0.45),
    ("jobless claims rise", 0.35),
    ("hawkish", -0.55),
    ("rate hike", -0.50),
    ("hikes rates", -0.50),
    ("hike rates", -0.50),
    ("higher for longer", -0.45),
    ("hotter than expected", -0.50),
    ("sticky inflation", -0.40),
    ("above forecast", -0.45),
    ("beats forecast", -0.40),
    ("strong payroll", -0.45),
    ("jobless claims fall", -0.35),
    # Cross-asset / USD / yields
    ("weaker dollar", 0.35),
    ("dollar weakens", 0.35),
    ("dollar falls", 0.30),
    ("dollar slips", 0.25),
    ("yields fall", 0.35),
    ("yields drop", 0.35),
    ("yields ease", 0.25),
    ("stronger dollar", -0.35),
    ("dollar strengthens", -0.35),
    ("dollar rises", -0.30),
    ("dollar surges", -0.35),
    ("yields rise", -0.35),
    ("yields jump", -0.35),
    ("yields climb", -0.30),
    # Geopolitics / safe-haven / central banks
    ("safe-haven", 0.40),
    ("safe haven", 0.40),
    ("geopolitical tension", 0.40),
    ("escalation", 0.35),
    ("tariff", 0.25),
    ("banking crisis", 0.45),
    ("recession", 0.35),
    ("central bank buying", 0.45),
    ("de-escalation", -0.35),
    ("ceasefire", -0.35),
    ("trade deal", -0.25),
    ("risk-on", -0.25),
    # Direct price action (lighter weight than macro drivers)
    ("gold surges", 0.25),
    ("gold rallies", 0.25),
    ("gold climbs", 0.20),
    ("gold rises", 0.18),
    ("record high", 0.22),
    ("fresh highs", 0.20),
    ("gold plunges", -0.25),
    ("gold tumbles", -0.25),
    ("gold slides", -0.20),
    ("gold drops", -0.20),
    ("gold slips", -0.18),
    ("gold falls", -0.18),
]

_WORD_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class HeadlineScore:
    relevance_score: float
    sentiment_score: float
    bias: str
    decay_half_life_minutes: int
    scored_by: str = "RULES"


def classify_bias(score: float | None, threshold: float = BIAS_THRESHOLD) -> str:
    if score is None:
        return "NEUTRAL"
    if score >= threshold:
        return "BUY"
    if score <= -threshold:
        return "SELL"
    return "NEUTRAL"


def decay_weight(age_minutes: float, half_life_minutes: int) -> float:
    if half_life_minutes <= 0:
        return 0.0
    age = max(0.0, float(age_minutes))
    return math.exp(-age * math.log(2.0) / float(half_life_minutes))


def score_macro_surprise(
    title: str,
    actual: float | None,
    forecast: float | None,
    previous: float | None = None,
) -> tuple[float | None, str]:
    """Compute normalized Gold surprise score (-1..+1) and bias from macro numbers."""
    baseline = forecast if forecast is not None else previous
    if actual is None or baseline is None:
        return None, "NEUTRAL"

    raw_diff = float(actual) - float(baseline)
    scale = max(abs(float(baseline)), 1.0)
    normalized = max(-1.0, min(1.0, (raw_diff / scale) * 10.0))

    text = title.lower()
    if any(k in text for k in _DIRECT_MACRO_KEYWORDS):
        signed = normalized
    elif any(k in text for k in _INVERSE_MACRO_KEYWORDS):
        signed = -normalized
    else:
        signed = 0.0

    rounded = round(max(-1.0, min(1.0, signed)), 4)
    return rounded, classify_bias(rounded)


def score_headline(
    title: str,
    summary: str | None = None,
    source: str = "",
) -> HeadlineScore:
    """Deterministically score a single headline for XAU/USD relevance and bias."""
    text = _WORD_RE.sub(" ", f"{title} {summary or ''}".lower()).strip()

    relevance = 0.0
    for term, weight in _RELEVANCE_TERMS.items():
        if term in text:
            relevance += weight
    if source in ("fed_monetary", "fed_speeches"):
        relevance = max(relevance, 0.70)
    elif source == "kitco_gold":
        relevance = max(relevance, 0.55)
    relevance = round(min(1.0, relevance), 4)

    sentiment = 0.0
    for phrase, weight in _SENTIMENT_PHRASES:
        if phrase in text:
            sentiment += weight
    sentiment = round(max(-1.0, min(1.0, sentiment)), 4)

    if relevance < 0.20:
        bias = "NEUTRAL"
    else:
        bias = classify_bias(sentiment)

    if source in ("fed_monetary", "fed_speeches") or any(
        k in text for k in ("fomc", "cpi", "pce", "nfp", "rate decision")
    ):
        half_life = 360
    elif any(k in text for k in ("tariff", "war", "geopolit", "banking crisis")):
        half_life = 240
    else:
        half_life = 120

    return HeadlineScore(
        relevance_score=relevance,
        sentiment_score=sentiment,
        bias=bias,
        decay_half_life_minutes=half_life,
        scored_by="RULES",
    )

