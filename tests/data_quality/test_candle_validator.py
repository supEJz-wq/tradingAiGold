from datetime import datetime
from decimal import Decimal

from app.services.market_data.validator import CandleValidator


def _candle(ts: datetime, o=2600, h=2605, low=2595, c=2602, vol=120, spread=20):
    return {
        "open_time_utc": ts,
        "open": Decimal(str(o)),
        "high": Decimal(str(h)),
        "low": Decimal(str(low)),
        "close": Decimal(str(c)),
        "tick_volume": vol,
        "spread_points": spread,
        "real_volume": 0,
    }


def test_validator_flags_invalid_ohlc_and_non_positive_prices():
    rows = [
        _candle(datetime(2026, 1, 5, 10, 0), o=2600, h=2590, low=2595, c=2602),  # High < Low
        _candle(datetime(2026, 1, 5, 10, 15), o=2600, h=2605, low=2595, c=0),  # Non-positive close
        _candle(datetime(2026, 1, 5, 10, 30), o=2600, h=2605, low=2595, c=2602),  # Valid
    ]
    result = CandleValidator().validate(rows, "M15")
    issue_types = {issue.issue_type for issue in result.issues}
    assert "INVALID_OHLC" in issue_types
    assert "INVALID_PRICE" in issue_types
    assert len(result.valid_rows) == 1


def test_validator_distinguishes_weekend_closure_from_midweek_gap():
    rows = [
        # Friday 21:45 UTC -> Sunday 22:00 UTC (normal weekend closure)
        _candle(datetime(2026, 1, 2, 21, 45)),
        _candle(datetime(2026, 1, 4, 22, 0)),
        # Mid-week gap: Monday 00:00 -> Monday 02:00 (missing 7 M15 candles)
        _candle(datetime(2026, 1, 5, 0, 0)),
        _candle(datetime(2026, 1, 5, 2, 0)),
    ]
    result = CandleValidator().validate(rows, "M15")
    missing_issues = [i for i in result.issues if i.issue_type == "MISSING_CANDLES"]
    # Weekend gap should not trigger MISSING_CANDLES;
    # Sunday 22:00->Mon 00:00 (2h) + Mon 00:00->02:00 (2h) will.
    assert len(missing_issues) == 2
    assert all(i.candle_time_utc != datetime(2026, 1, 4, 22, 0) for i in missing_issues)

