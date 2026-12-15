"""Monitor catch-up: pre-existing eligible signals get one auto-exec attempt."""

from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from app.services.signals.monitor import _catchup_eligible

CANDLE_OPEN = datetime(2026, 12, 14, 3, 15)
DECISION = CANDLE_OPEN + timedelta(minutes=15)


def _signal(**overrides):
    base = dict(
        CandleOpenTimeUTC=CANDLE_OPEN,
        FinalSignal="SELL",
        RiskEligible=True,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_catchup_fresh_eligible_signal_without_attempt():
    assert _catchup_eligible(_signal(), False, False, DECISION + timedelta(minutes=5)) is True
    # Exactly at the 30m freshness boundary still counts.
    assert _catchup_eligible(_signal(), False, False, DECISION + timedelta(minutes=30)) is True


def test_catchup_rejects_stale_ineligible_and_attempted():
    now = DECISION + timedelta(minutes=5)
    # Stale: decision time more than 30m ago.
    assert _catchup_eligible(_signal(), False, False, DECISION + timedelta(minutes=31)) is False
    # Already has an execution record (e.g. drift-rejected earlier).
    assert _catchup_eligible(_signal(), True, False, now) is False
    # Already considered this session.
    assert _catchup_eligible(_signal(), False, True, now) is False
    # HOLD / ineligible never catch up.
    assert _catchup_eligible(_signal(FinalSignal="HOLD"), False, False, now) is False
    assert _catchup_eligible(_signal(RiskEligible=False), False, False, now) is False


def test_catchup_signal_like_row_shape():
    # Mirrors the persisted TradingSignal fields the helper relies on.
    row = SimpleNamespace(
        CandleOpenTimeUTC=CANDLE_OPEN,
        FinalSignal="BUY",
        RiskEligible=True,
        SignalID=225,
        ModelVersion="goldai_xgboost_mtf_s260_x",
        ReferencePrice=Decimal("3706.13000"),
    )
    assert _catchup_eligible(row, False, False, DECISION) is True
