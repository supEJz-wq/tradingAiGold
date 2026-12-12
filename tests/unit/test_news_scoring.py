from app.services.news.scoring import (
    classify_bias,
    decay_weight,
    score_headline,
    score_macro_surprise,
)


def test_macro_surprise_inverts_cpi_and_direct_for_unemployment():
    # Hotter CPI than forecast -> bearish Gold (SELL).
    score, bias = score_macro_surprise("US Core CPI MoM", actual=0.4, forecast=0.2)
    assert score is not None and score < 0
    assert bias == "SELL"

    # Cooler CPI -> bullish Gold (BUY).
    score_cool, bias_cool = score_macro_surprise("US CPI YoY", actual=2.5, forecast=2.8)
    assert score_cool is not None and score_cool > 0
    assert bias_cool == "BUY"

    # Higher unemployment -> weaker USD -> bullish Gold (BUY).
    score_unemp, bias_unemp = score_macro_surprise("US Unemployment Rate", actual=4.5, forecast=4.1)
    assert score_unemp is not None and score_unemp > 0
    assert bias_unemp == "BUY"

    # Missing actual -> NEUTRAL.
    score_none, bias_none = score_macro_surprise("US CPI", actual=None, forecast=0.2)
    assert score_none is None and bias_none == "NEUTRAL"


def test_headline_scoring_bullish_and_bearish_gold():
    bull = score_headline(
        "Gold rallies as cooler than expected inflation lifts Fed rate cut bets",
        "Weaker dollar and safe-haven demand support XAU/USD.",
        source="fxstreet_news",
    )
    assert bull.relevance_score >= 0.7
    assert bull.sentiment_score > 0.5
    assert bull.bias == "BUY"
    assert bull.decay_half_life_minutes == 120

    bear = score_headline(
        "Hawkish Fed signals higher for longer rates, gold falls",
        "Stronger dollar and yields jump after CPI beats forecast.",
        source="fed_monetary",
    )
    assert bear.relevance_score >= 0.7
    assert bear.sentiment_score < -0.5
    assert bear.bias == "SELL"
    assert bear.decay_half_life_minutes == 360

    irrelevant = score_headline("Tech startup launches new app", source="gdelt")
    assert irrelevant.bias == "NEUTRAL"


def test_decay_weight_halves_at_half_life():
    assert decay_weight(0, 120) == 1.0
    assert abs(decay_weight(120, 120) - 0.5) < 1e-6
    assert classify_bias(0.25) == "BUY"
    assert classify_bias(-0.25) == "SELL"
    assert classify_bias(0.05) == "NEUTRAL"

