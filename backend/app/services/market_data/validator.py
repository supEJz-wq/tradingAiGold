from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

TIMEFRAME_DELTAS: dict[str, timedelta] = {
    "M15": timedelta(minutes=15),
    "H1": timedelta(hours=1),
    "H4": timedelta(hours=4),
    "D1": timedelta(days=1),
}


@dataclass(frozen=True)
class ValidationIssue:
    issue_type: str
    severity: str
    candle_time_utc: datetime | None
    description: str


@dataclass(frozen=True)
class ValidationResult:
    valid_rows: list[dict[str, Any]]
    issues: list[ValidationIssue]


def is_weekend_closure(prev_time: datetime, curr_time: datetime) -> bool:
    """Return True if a gap spans the standard FX/metals weekend market closure."""
    # Gold/FX typically closes Friday ~21:00-22:00 UTC and reopens Sunday ~22:00 UTC.
    if curr_time - prev_time > timedelta(hours=56):
        return False
    prev_wd = prev_time.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
    curr_wd = curr_time.weekday()
    if prev_wd == 4 and prev_time.hour >= 20 and curr_wd in (6, 0):
        return True
    if prev_wd == 5 and curr_wd in (6, 0):
        return True
    return False


class CandleValidator:
    """Validates OHLCV candle integrity, ordering, spreads, and unexpected gaps."""

    def __init__(self, max_expected_spread_points: int = 500) -> None:
        self.max_expected_spread_points = max_expected_spread_points

    def validate(self, rows: list[dict[str, Any]], timeframe: str) -> ValidationResult:
        if timeframe not in TIMEFRAME_DELTAS:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        tf_delta = TIMEFRAME_DELTAS[timeframe]
        issues: list[ValidationIssue] = []
        valid_rows: list[dict[str, Any]] = []
        seen_times: set[datetime] = set()
        prev_time: datetime | None = None

        for row in rows:
            ts: datetime = row["open_time_utc"]
            open_p: Decimal = Decimal(str(row["open"]))
            high_p: Decimal = Decimal(str(row["high"]))
            low_p: Decimal = Decimal(str(row["low"]))
            close_p: Decimal = Decimal(str(row["close"]))
            tick_vol = int(row["tick_volume"])
            spread = int(row["spread_points"])

            if ts in seen_times:
                issues.append(
                    ValidationIssue(
                        issue_type="DUPLICATE_TIMESTAMP",
                        severity="WARNING",
                        candle_time_utc=ts,
                        description=f"Duplicate {timeframe} candle timestamp {ts.isoformat()}",
                    )
                )
                continue
            seen_times.add(ts)

            if prev_time is not None and ts < prev_time:
                issues.append(
                    ValidationIssue(
                        issue_type="NON_MONOTONIC_TIMESTAMP",
                        severity="ERROR",
                        candle_time_utc=ts,
                        description=(
                            f"Out-of-order {timeframe} candle {ts.isoformat()} "
                            f"after {prev_time.isoformat()}"
                        ),
                    )
                )
                continue

            if open_p <= 0 or high_p <= 0 or low_p <= 0 or close_p <= 0:
                issues.append(
                    ValidationIssue(
                        issue_type="INVALID_PRICE",
                        severity="ERROR",
                        candle_time_utc=ts,
                        description=f"Non-positive OHLC price at {ts.isoformat()}",
                    )
                )
                continue

            if high_p < low_p or high_p < max(open_p, close_p) or low_p > min(open_p, close_p):
                issues.append(
                    ValidationIssue(
                        issue_type="INVALID_OHLC",
                        severity="ERROR",
                        candle_time_utc=ts,
                        description=(
                            f"Invalid OHLC envelope at {ts.isoformat()} "
                            f"(O={open_p}, H={high_p}, L={low_p}, C={close_p})"
                        ),
                    )
                )
                continue

            if tick_vol < 0:
                issues.append(
                    ValidationIssue(
                        issue_type="MISSING_VOLUME",
                        severity="WARNING",
                        candle_time_utc=ts,
                        description=f"Negative tick volume ({tick_vol}) at {ts.isoformat()}",
                    )
                )
                continue

            if spread < 0 or spread > self.max_expected_spread_points:
                issues.append(
                    ValidationIssue(
                        issue_type="SUSPICIOUS_SPREAD",
                        severity="WARNING",
                        candle_time_utc=ts,
                        description=(
                            f"Suspicious spread ({spread} pts) at {ts.isoformat()}"
                        ),
                    )
                )

            if prev_time is not None and (ts - prev_time) > tf_delta:
                if not is_weekend_closure(prev_time, ts):
                    issues.append(
                        ValidationIssue(
                            issue_type="MISSING_CANDLES",
                            severity="WARNING",
                            candle_time_utc=ts,
                            description=(
                                f"Gap detected in {timeframe} between "
                                f"{prev_time.isoformat()} and {ts.isoformat()}"
                            ),
                        )
                    )

            prev_time = ts
            valid_rows.append(
                {
                    "open_time_utc": ts,
                    "open": open_p,
                    "high": high_p,
                    "low": low_p,
                    "close": close_p,
                    "tick_volume": tick_vol,
                    "spread_points": spread,
                    "real_volume": int(row.get("real_volume", 0)),
                }
            )

        return ValidationResult(valid_rows=valid_rows, issues=issues)
