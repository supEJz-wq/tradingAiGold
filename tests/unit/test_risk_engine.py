from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from trading.risk.engine import RiskEngine
from trading.risk.models import (
    AccountRiskState,
    MarketRiskState,
    RiskConfig,
    TradeProposal,
)


def _valid_proposal() -> TradeProposal:
    now = datetime(2026, 2, 4, 14, 0, 0)  # Wednesday 14:00 UTC (market open)
    return TradeProposal(
        symbol_name="XAUUSD",
        direction="BUY",
        entry_price=2600.0,
        stop_loss_price=2595.0,  # 500 points -> $500/lot; 0.25% of $10,000 = $25 -> 0.05 lots
        take_profit_price=2607.5,
        idempotency_key="sig-20260204-1400-buy",
        signal_time_utc=now,
        model_version="goldai_xgboost_mtf_v1",
        model_approved=True,
        model_active=True,
        signal_eligible=True,
    )


def _valid_account() -> AccountRiskState:
    return AccountRiskState(
        is_demo=True,
        equity=10000.0,
        balance=10000.0,
        peak_equity=10000.0,
        daily_starting_equity=10000.0,
        open_positions_count=0,
        emergency_stop_active=False,
    )


def _valid_market() -> MarketRiskState:
    now = datetime(2026, 2, 4, 14, 0, 10)
    return MarketRiskState(
        mt5_connected=True,
        quote_timestamp_utc=now - timedelta(seconds=5),
        now_utc=now,
        spread_points=20,
        contract_size=100.0,
        point_size=0.01,
        min_lot=0.01,
        max_lot=100.0,
        lot_step=0.01,
    )


def test_valid_demo_proposal_is_approved_with_capped_lot_size():
    decision = RiskEngine().validate_trade(
        _valid_proposal(), _valid_account(), _valid_market()
    )
    assert decision.approved is True
    assert decision.approved_lot_size == 0.05
    assert decision.estimated_risk_pct == pytest.approx(0.0025)
    assert decision.violations == []


def test_daily_trade_budget_and_concurrency_limits():
    cfg = RiskConfig(max_concurrent_positions=3, max_trades_per_day=5)

    # Two open positions are fine when the cap is 3.
    decision = RiskEngine(config=cfg).validate_trade(
        _valid_proposal(),
        replace(_valid_account(), open_positions_count=2, trades_today=4),
        _valid_market(),
    )
    assert decision.approved is True

    # Hitting the concurrency cap blocks the trade.
    decision = RiskEngine(config=cfg).validate_trade(
        _valid_proposal(),
        replace(_valid_account(), open_positions_count=3),
        _valid_market(),
    )
    codes = {v.rule_code for v in decision.violations}
    assert decision.approved is False
    assert "MAX_CONCURRENT_POSITIONS" in codes

    # Hitting the daily trade budget blocks the trade too.
    decision = RiskEngine(config=cfg).validate_trade(
        _valid_proposal(),
        replace(_valid_account(), trades_today=5),
        _valid_market(),
    )
    codes = {v.rule_code for v in decision.violations}
    assert decision.approved is False
    assert "MAX_TRADES_PER_DAY_REACHED" in codes


def test_unsafe_risk_config_flags_cannot_be_enabled():
    with pytest.raises(ValueError, match="Live-account"):
        RiskConfig(live_trading_enabled=True)
    with pytest.raises(ValueError, match="Martingale"):
        RiskConfig(martingale_enabled=True)
    with pytest.raises(ValueError, match="Grid averaging"):
        RiskConfig(grid_averaging_enabled=True)
    with pytest.raises(ValueError, match="Stop-loss is mandatory"):
        RiskConfig(stop_loss_mandatory=False)


def test_p6_tc01_rejects_live_account():
    acc = replace(_valid_account(), is_demo=False)
    decision = RiskEngine().validate_trade(_valid_proposal(), acc, _valid_market())
    assert decision.approved is False
    assert "DEMO_ACCOUNT_REQUIRED" in {v.rule_code for v in decision.violations}


def test_p6_tc02_rejects_missing_or_invalid_sl_tp():
    no_sl = replace(_valid_proposal(), stop_loss_price=None)
    d1 = RiskEngine().validate_trade(no_sl, _valid_account(), _valid_market())
    assert d1.approved is False
    assert "SL_TP_INVALID" in {v.rule_code for v in d1.violations}

    wrong_side_sl = replace(_valid_proposal(), stop_loss_price=2605.0)
    d2 = RiskEngine().validate_trade(wrong_side_sl, _valid_account(), _valid_market())
    assert d2.approved is False
    assert "SL_TP_INVALID" in {v.rule_code for v in d2.violations}


def test_p6_tc03_enforces_max_risk_per_trade():
    oversized_req = replace(_valid_proposal(), requested_lot_size=0.10)  # 0.50% > 0.25%
    d1 = RiskEngine().validate_trade(oversized_req, _valid_account(), _valid_market())
    assert d1.approved is False
    assert "EXCEEDS_MAX_RISK" in {v.rule_code for v in d1.violations}

    # Tiny equity where even min_lot=0.01 ($5 risk) > 0.25% ($2.50)
    tiny_acc = replace(
        _valid_account(),
        equity=1000.0,
        balance=1000.0,
        peak_equity=1000.0,
        daily_starting_equity=1000.0,
    )
    d2 = RiskEngine().validate_trade(_valid_proposal(), tiny_acc, _valid_market())
    assert d2.approved is False
    assert "EXCEEDS_MAX_RISK" in {v.rule_code for v in d2.violations}


def test_p6_tc04_rejects_duplicate_order_idempotency_key():
    prop = _valid_proposal()
    decision = RiskEngine().validate_trade(
        prop,
        _valid_account(),
        _valid_market(),
        existing_idempotency_keys={prop.idempotency_key},
    )
    assert decision.approved is False
    assert "DUPLICATE_ORDER" in {v.rule_code for v in decision.violations}


def test_p6_tc05_rejects_disconnected_mt5_and_stale_quotes():
    disconnected = replace(_valid_market(), mt5_connected=False)
    d1 = RiskEngine().validate_trade(_valid_proposal(), _valid_account(), disconnected)
    assert d1.approved is False
    assert "MT5_DISCONNECTED" in {v.rule_code for v in d1.violations}

    stale_time = _valid_market().now_utc - timedelta(seconds=90)
    stale_market = replace(_valid_market(), quote_timestamp_utc=stale_time)
    d2 = RiskEngine().validate_trade(_valid_proposal(), _valid_account(), stale_market)
    assert d2.approved is False
    assert "STALE_QUOTE" in {v.rule_code for v in d2.violations}


def test_p6_tc06_rejects_unapproved_or_inactive_model():
    unapproved = replace(_valid_proposal(), model_approved=False, model_active=False)
    d1 = RiskEngine().validate_trade(unapproved, _valid_account(), _valid_market())
    assert d1.approved is False
    assert "UNAPPROVED_MODEL" in {v.rule_code for v in d1.violations}


def test_p6_tc07_enforces_daily_loss_drawdown_and_concurrent_positions():
    daily_hit = replace(_valid_account(), equity=9890.0, daily_starting_equity=10000.0)  # 1.1% loss
    d1 = RiskEngine().validate_trade(_valid_proposal(), daily_hit, _valid_market())
    assert d1.approved is False
    assert "DAILY_LOSS_LIMIT_REACHED" in {v.rule_code for v in d1.violations}

    dd_hit = replace(
        _valid_account(), equity=9490.0, peak_equity=10000.0, daily_starting_equity=9500.0
    )
    d2 = RiskEngine().validate_trade(_valid_proposal(), dd_hit, _valid_market())
    assert d2.approved is False
    assert "MAX_DRAWDOWN_LIMIT_REACHED" in {v.rule_code for v in d2.violations}

    pos_hit = replace(_valid_account(), open_positions_count=1)
    d3 = RiskEngine().validate_trade(_valid_proposal(), pos_hit, _valid_market())
    assert d3.approved is False
    assert "MAX_CONCURRENT_POSITIONS" in {v.rule_code for v in d3.violations}


def test_p6_tc08_enforces_spread_filter_and_weekend_closure():
    high_spread = replace(_valid_market(), spread_points=120)
    d1 = RiskEngine().validate_trade(_valid_proposal(), _valid_account(), high_spread)
    assert d1.approved is False
    assert "SPREAD_TOO_HIGH" in {v.rule_code for v in d1.violations}

    saturday = datetime(2026, 2, 7, 12, 0, 0)
    closed_mkt = replace(
        _valid_market(),
        now_utc=saturday,
        quote_timestamp_utc=saturday - timedelta(seconds=5),
    )
    d2 = RiskEngine().validate_trade(_valid_proposal(), _valid_account(), closed_mkt)
    assert d2.approved is False
    assert "MARKET_CLOSED" in {v.rule_code for v in d2.violations}


def test_p6_tc09_emergency_stop_blocks_orders_immediately():
    stopped = replace(
        _valid_account(),
        emergency_stop_active=True,
        emergency_stop_reason="Operator emergency stop",
    )
    decision = RiskEngine().validate_trade(_valid_proposal(), stopped, _valid_market())
    assert decision.approved is False
    assert "EMERGENCY_STOP_ACTIVE" in {v.rule_code for v in decision.violations}

