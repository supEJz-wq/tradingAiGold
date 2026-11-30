from types import SimpleNamespace

import pytest

from trading.execution.models import OrderExecutionRequest
from trading.execution.mt5_demo_adapter import (
    DemoAccountRequiredError,
    MT5DemoExecutionAdapter,
)


def _fake_mt5(trade_mode: int = 0, retcode: int = 10009, send_spy=None):
    def _order_send(payload):
        if send_spy is not None:
            send_spy.append(payload)
        return SimpleNamespace(
            retcode=retcode,
            order=101,
            deal=202,
            position=303,
            price=payload["price"],
            volume=payload["volume"],
            comment="Request executed" if retcode == 10009 else "Rejected",
        )

    return SimpleNamespace(
        ACCOUNT_TRADE_MODE_DEMO=0,
        ACCOUNT_TRADE_MODE_REAL=2,
        TRADE_ACTION_DEAL=1,
        ORDER_TYPE_BUY=0,
        ORDER_TYPE_SELL=1,
        POSITION_TYPE_BUY=0,
        POSITION_TYPE_SELL=1,
        ORDER_TIME_GTC=0,
        ORDER_FILLING_FOK=0,
        ORDER_FILLING_IOC=1,
        ORDER_FILLING_RETURN=2,
        TRADE_RETCODE_DONE=10009,
        initialize=lambda **kwargs: True,
        shutdown=lambda: None,
        last_error=lambda: (-1, "disconnected"),
        account_info=lambda: SimpleNamespace(
            login=123456,
            server="DemoServer",
            company="DemoBroker",
            balance=10000.0,
            equity=10000.0,
            margin_free=9500.0,
            currency="USD",
            trade_mode=trade_mode,
        ),
        symbol_info=lambda name: SimpleNamespace(
            name=name,
            visible=True,
            digits=2,
            point=0.01,
            filling_mode=2,
        ),
        symbol_select=lambda name, enable: True,
        symbol_info_tick=lambda name: SimpleNamespace(
            bid=2600.00,
            ask=2600.20,
            time=1770000000,
        ),
        positions_get=lambda **kwargs: [
            SimpleNamespace(
                ticket=303,
                symbol="XAUUSD",
                type=0,
                volume=0.05,
                price_open=2600.20,
                price_current=2602.00,
                sl=2595.20,
                tp=2607.70,
                profit=9.0,
                time=1770000000,
                magic=90015,
            )
        ],
        order_send=_order_send,
    )


def test_p9_tc01_rejects_live_account_before_order_send():
    calls = []
    adapter = MT5DemoExecutionAdapter(mt5_module=_fake_mt5(trade_mode=2, send_spy=calls))
    req = OrderExecutionRequest(
        symbol_name="XAUUSD",
        direction="BUY",
        lot_size=0.05,
        stop_loss_price=2595.0,
        take_profit_price=2607.5,
    )
    with pytest.raises(DemoAccountRequiredError):
        adapter.submit_market_order(req)
    with pytest.raises(DemoAccountRequiredError):
        adapter.close_position(303)
    assert calls == []


def test_p9_tc02_rejects_missing_sl_or_tp():
    calls = []
    adapter = MT5DemoExecutionAdapter(mt5_module=_fake_mt5(trade_mode=0, send_spy=calls))
    with pytest.raises(ValueError, match="Mandatory stop_loss_price"):
        adapter.submit_market_order(
            OrderExecutionRequest(
                symbol_name="XAUUSD",
                direction="BUY",
                lot_size=0.05,
                stop_loss_price=0.0,
                take_profit_price=2607.5,
            )
        )
    assert calls == []


def test_p9_tc03_handles_broker_rejection_and_valid_demo_execution():
    calls = []
    bad_adapter = MT5DemoExecutionAdapter(
        mt5_module=_fake_mt5(trade_mode=0, retcode=10018, send_spy=calls)
    )
    req = OrderExecutionRequest(
        symbol_name="XAUUSD",
        direction="BUY",
        lot_size=0.05,
        stop_loss_price=2595.0,
        take_profit_price=2607.5,
    )
    fail_res = bad_adapter.submit_market_order(req)
    assert fail_res.success is False
    assert fail_res.retcode == 10018

    ok_adapter = MT5DemoExecutionAdapter(
        mt5_module=_fake_mt5(trade_mode=0, retcode=10009, send_spy=calls)
    )
    ok_res = ok_adapter.submit_market_order(req)
    assert ok_res.success is True
    assert ok_res.order_ticket == 101
    assert ok_res.position_ticket == 303
    assert calls[-1]["sl"] == 2595.0
    assert calls[-1]["tp"] == 2607.5


def test_get_closed_deal_for_position_queries_by_position_without_date_args():
    deal_calls = []

    def _history_deals_get(*args, **kwargs):
        deal_calls.append((args, kwargs))
        return [
            SimpleNamespace(ticket=201, entry=0, price=2600.20, profit=0.0, time=1770000000),
            SimpleNamespace(ticket=202, entry=1, price=2605.40, profit=26.0, time=1770000900),
        ]

    mt5_mod = _fake_mt5(trade_mode=0)
    mt5_mod.history_deals_get = _history_deals_get
    adapter = MT5DemoExecutionAdapter(mt5_module=mt5_mod)

    summary = adapter.get_closed_deal_for_position(303)
    assert summary is not None
    assert deal_calls == [((), {"position": 303})]
    assert summary.deal_ticket == 202
    assert summary.close_price == 2605.40
    assert summary.realized_pnl == 26.0


