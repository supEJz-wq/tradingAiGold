from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services.mt5.client import (
    DemoAccountRequiredError,
    MT5Client,
    SymbolResolutionError,
)


def _make_fake_mt5(trade_mode: int = 0):
    return SimpleNamespace(
        ACCOUNT_TRADE_MODE_DEMO=0,
        ACCOUNT_TRADE_MODE_REAL=2,
        TIMEFRAME_M15=15,
        TIMEFRAME_H1=16385,
        TIMEFRAME_H4=16388,
        TIMEFRAME_D1=16408,
        initialize=lambda **kwargs: True,
        shutdown=lambda: None,
        last_error=lambda: (0, "ok"),
        account_info=lambda: SimpleNamespace(
            login=123456,
            company="Test Broker",
            server="TestBroker-Demo",
            trade_mode=trade_mode,
        ),
        symbol_info=lambda name: (
            SimpleNamespace(
                name="XAUUSD",
                visible=True,
                trade_contract_size=100.0,
                trade_tick_size=0.01,
                trade_tick_value=1.0,
                point=0.01,
                digits=2,
                volume_min=0.01,
                volume_max=100.0,
                volume_step=0.01,
                trade_mode=4,
            )
            if name == "XAUUSD"
            else None
        ),
        symbol_select=lambda name, enable: True,
        symbols_get=list,
        copy_rates_range=lambda *args: [],
        copy_rates_from_pos=lambda *args: [],
    )


def test_mt5_client_rejects_live_account():
    fake_mt5 = _make_fake_mt5(trade_mode=2)  # ACCOUNT_TRADE_MODE_REAL
    client = MT5Client(mt5_module=fake_mt5)
    with pytest.raises(DemoAccountRequiredError):
        client.connect()


def test_mt5_client_resolves_xauusd_symbol():
    fake_mt5 = _make_fake_mt5(trade_mode=0)
    client = MT5Client(mt5_module=fake_mt5)
    account = client.connect()
    assert account.is_demo is True

    spec = client.resolve_symbol("XAUUSD")
    assert spec.symbol_name == "XAUUSD"
    assert spec.contract_size == Decimal("100.0")
    assert spec.digits == 2


def test_mt5_client_raises_when_symbol_missing():
    fake_mt5 = _make_fake_mt5(trade_mode=0)
    fake_mt5.symbol_info = lambda name: None
    client = MT5Client(mt5_module=fake_mt5)
    client.connect()
    with pytest.raises(SymbolResolutionError):
        client.resolve_symbol("XAUUSD")


def test_mt5_client_excludes_unclosed_current_candle():
    now_utc = datetime.now(UTC).replace(tzinfo=None, second=0, microsecond=0)
    closed_ts = int((now_utc - timedelta(minutes=30)).replace(tzinfo=UTC).timestamp())
    open_ts = int((now_utc - timedelta(minutes=5)).replace(tzinfo=UTC).timestamp())

    fake_mt5 = _make_fake_mt5(trade_mode=0)
    captured_args: list[tuple] = []

    def _fake_copy_rates_range(*args):
        captured_args.append(args)
        return [
        {
            "time": closed_ts,
            "open": 2600.0,
            "high": 2605.0,
            "low": 2598.0,
            "close": 2602.0,
            "tick_volume": 100,
            "spread": 15,
            "real_volume": 0,
        },
        {
            "time": open_ts,
            "open": 2602.0,
            "high": 2604.0,
            "low": 2601.0,
            "close": 2603.0,
            "tick_volume": 25,
            "spread": 15,
            "real_volume": 0,
        },
        ]

    fake_mt5.copy_rates_range = _fake_copy_rates_range

    client = MT5Client(mt5_module=fake_mt5, broker_utc_offset_hours=0)
    client.connect()
    candles = client.fetch_rates_range(
        "XAUUSD",
        "M15",
        now_utc - timedelta(hours=1),
        now_utc,
    )
    assert len(candles) == 1
    assert candles[0]["close"] == Decimal("2602.0")
    # MT5 treats naive datetimes as PC-local time, so absolute instants are
    # passed as timezone-aware UTC values.
    _, _, query_start, query_end = captured_args[0]
    assert query_start.tzinfo is not None
    assert query_end.tzinfo is not None


def test_fetch_live_bars_keeps_forming_bar():
    base_ts = 1767225600

    def _row(offset_min: int, close: float) -> dict:
        return {
            "time": base_ts + offset_min * 60,
            "open": 2600.0,
            "high": 2605.0,
            "low": 2598.0,
            "close": close,
            "tick_volume": 100,
            "spread": 15,
            "real_volume": 0,
        }

    fake_mt5 = _make_fake_mt5(trade_mode=0)
    fake_mt5.copy_rates_from_pos = lambda symbol, tf, pos, count: [
        _row(15, 2602.0),
        _row(30, 2603.0),  # forming bar stays for live updates
    ]

    client = MT5Client(mt5_module=fake_mt5)
    client.connect()
    bars = client.fetch_live_bars("XAUUSD", "M15", count=2)

    assert [b["close"] for b in bars] == [2602.0, 2603.0]
    assert all(isinstance(b["open_time_utc"], datetime) for b in bars)


def test_fetch_latest_rates_drops_forming_bar_and_uses_position_api():
    base_ts = 1767225600  # 2026-01-01T00:00:00Z

    def _row(offset_min: int, close: float) -> dict:
        return {
            "time": base_ts + offset_min * 60,
            "open": 2600.0,
            "high": 2605.0,
            "low": 2598.0,
            "close": close,
            "tick_volume": 100,
            "spread": 15,
            "real_volume": 0,
        }

    fake_mt5 = _make_fake_mt5(trade_mode=0)
    fake_mt5.copy_rates_from_pos = lambda symbol, tf, pos, count: [
        _row(0, 2601.0),
        _row(15, 2602.0),
        _row(30, 2603.0),  # forming bar, must be dropped
    ]

    client = MT5Client(mt5_module=fake_mt5)
    client.connect()
    candles = client.fetch_latest_rates("XAUUSD", "M15", count=3)

    assert [c["close"] for c in candles] == [Decimal("2601.0"), Decimal("2602.0")]
