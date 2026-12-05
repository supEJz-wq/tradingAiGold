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
    fake_mt5.copy_rates_range = lambda *args: [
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

    client = MT5Client(mt5_module=fake_mt5)
    client.connect()
    candles = client.fetch_rates_range(
        "XAUUSD",
        "M15",
        now_utc - timedelta(hours=1),
        now_utc,
    )
    assert len(candles) == 1
    assert candles[0]["close"] == Decimal("2602.0")
