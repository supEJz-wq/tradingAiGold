from datetime import datetime

from trading.risk.models import (
    AccountRiskState,
    MarketRiskState,
    RiskConfig,
    RiskDecision,
    RiskViolation,
    TradeProposal,
)
from trading.risk.position_sizing import (
    calculate_position_size,
    validate_requested_lot_size,
)


def is_market_open_utc(ts: datetime) -> bool:
    """Return False during standard XAU/USD weekend closure (Fri >=21:00 to Sun <22:00 UTC)."""
    wd = ts.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
    if wd == 4 and ts.hour >= 21:
        return False
    if wd == 5:
        return False
    return not (wd == 6 and ts.hour < 22)


class RiskEngine:
    """Independent, fail-closed pre-trade risk evaluator enforcing all safety rules."""

    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config or RiskConfig()

    def validate_trade(
        self,
        proposal: TradeProposal,
        account: AccountRiskState,
        market: MarketRiskState,
        existing_idempotency_keys: set[str] | None = None,
    ) -> RiskDecision:
        violations: list[RiskViolation] = []
        cfg = self.config

        # 1. Emergency stop
        if account.emergency_stop_active:
            violations.append(
                RiskViolation(
                    rule_code="EMERGENCY_STOP_ACTIVE",
                    message=account.emergency_stop_reason or "Emergency stop is active.",
                    severity="CRITICAL",
                )
            )

        # 2. Demo account & live-trading prohibition
        if not account.is_demo or cfg.live_trading_enabled:
            violations.append(
                RiskViolation(
                    rule_code="DEMO_ACCOUNT_REQUIRED",
                    message="Order rejected: only verified MT5 demo accounts are permitted.",
                    severity="CRITICAL",
                )
            )

        # 3. MT5 connection
        if not market.mt5_connected:
            violations.append(
                RiskViolation(
                    rule_code="MT5_DISCONNECTED",
                    message="MT5 terminal is disconnected.",
                    severity="CRITICAL",
                )
            )

        # 4. Quote freshness
        if market.quote_timestamp_utc is None:
            violations.append(
                RiskViolation(
                    rule_code="STALE_QUOTE",
                    message="Market quote timestamp is missing.",
                    severity="WARNING",
                )
            )
        else:
            age_sec = (market.now_utc - market.quote_timestamp_utc).total_seconds()
            if age_sec > cfg.max_quote_age_seconds or age_sec < -60.0:
                violations.append(
                    RiskViolation(
                        rule_code="STALE_QUOTE",
                        message=(
                            f"Market quote age ({age_sec:.1f}s) exceeds "
                            f"{cfg.max_quote_age_seconds}s."
                        ),
                        severity="WARNING",
                    )
                )

        # 5. Approved and active model
        if not (proposal.model_approved and proposal.model_active):
            violations.append(
                RiskViolation(
                    rule_code="UNAPPROVED_MODEL",
                    message="Model must be manually approved and active.",
                    severity="CRITICAL",
                )
            )

        # 6. Signal eligibility
        if proposal.direction not in ("BUY", "SELL") or not proposal.signal_eligible:
            violations.append(
                RiskViolation(
                    rule_code="INELIGIBLE_SIGNAL",
                    message=(
                        f"Signal direction={proposal.direction!r}, "
                        f"eligible={proposal.signal_eligible}."
                    ),
                    severity="WARNING",
                )
            )

        # 7. Spread filter
        if market.spread_points < 0 or market.spread_points > cfg.max_spread_points:
            violations.append(
                RiskViolation(
                    rule_code="SPREAD_TOO_HIGH",
                    message=(
                        f"Spread {market.spread_points} pts exceeds limit "
                        f"{cfg.max_spread_points}."
                    ),
                    severity="WARNING",
                )
            )

        # 8. Market trading hours
        if not is_market_open_utc(market.now_utc):
            violations.append(
                RiskViolation(
                    rule_code="MARKET_CLOSED",
                    message="XAU/USD market is closed (weekend closure window).",
                    severity="WARNING",
                )
            )

        # 9. Concurrent positions (also blocks martingale/grid averaging)
        if account.open_positions_count >= cfg.max_concurrent_positions:
            violations.append(
                RiskViolation(
                    rule_code="MAX_CONCURRENT_POSITIONS",
                    message=(
                        f"Open positions ({account.open_positions_count}) reached limit "
                        f"({cfg.max_concurrent_positions})."
                    ),
                    severity="WARNING",
                )
            )

        # 9b. Daily trade budget
        if account.trades_today >= cfg.max_trades_per_day:
            violations.append(
                RiskViolation(
                    rule_code="MAX_TRADES_PER_DAY_REACHED",
                    message=(
                        f"Trades today ({account.trades_today}) reached limit "
                        f"({cfg.max_trades_per_day})."
                    ),
                    severity="WARNING",
                )
            )

        # 10. Daily loss cutoff
        if account.equity <= 0.0 or account.daily_starting_equity <= 0.0:
            violations.append(
                RiskViolation(
                    rule_code="DAILY_LOSS_LIMIT_REACHED",
                    message="Account equity or daily starting equity is non-positive.",
                    severity="CRITICAL",
                )
            )
        else:
            daily_loss_pct = max(
                0.0,
                (account.daily_starting_equity - account.equity)
                / account.daily_starting_equity,
            )
            if daily_loss_pct >= cfg.daily_loss_cutoff_pct:
                violations.append(
                    RiskViolation(
                        rule_code="DAILY_LOSS_LIMIT_REACHED",
                        message=(
                            f"Daily loss ({daily_loss_pct:.4%}) reached cutoff "
                            f"({cfg.daily_loss_cutoff_pct:.2%})."
                        ),
                        severity="CRITICAL",
                    )
                )

        # 11. Maximum drawdown cutoff
        if account.equity <= 0.0 or account.peak_equity <= 0.0:
            violations.append(
                RiskViolation(
                    rule_code="MAX_DRAWDOWN_LIMIT_REACHED",
                    message="Account equity or peak equity is non-positive.",
                    severity="CRITICAL",
                )
            )
        else:
            dd_pct = max(0.0, (account.peak_equity - account.equity) / account.peak_equity)
            if dd_pct >= cfg.max_drawdown_cutoff_pct:
                violations.append(
                    RiskViolation(
                        rule_code="MAX_DRAWDOWN_LIMIT_REACHED",
                        message=(
                            f"Equity drawdown ({dd_pct:.4%}) reached cutoff "
                            f"({cfg.max_drawdown_cutoff_pct:.2%})."
                        ),
                        severity="CRITICAL",
                    )
                )

        # 12. Duplicate order prevention
        if not proposal.idempotency_key or (
            existing_idempotency_keys and proposal.idempotency_key in existing_idempotency_keys
        ):
            violations.append(
                RiskViolation(
                    rule_code="DUPLICATE_ORDER",
                    message=f"Duplicate or empty idempotency key: {proposal.idempotency_key!r}.",
                    severity="WARNING",
                )
            )

        # 13. Mandatory SL & TP validation
        sl_valid = False
        sl_distance = 0.0
        if (
            proposal.entry_price <= 0.0
            or proposal.stop_loss_price is None
            or proposal.take_profit_price is None
            or market.point_size <= 0.0
        ):
            violations.append(
                RiskViolation(
                    rule_code="SL_TP_INVALID",
                    message="Entry price, stop-loss, and take-profit are mandatory.",
                    severity="CRITICAL",
                )
            )
        else:
            entry = proposal.entry_price
            sl = proposal.stop_loss_price
            tp = proposal.take_profit_price
            if proposal.direction == "BUY":
                side_ok = sl < entry < tp
            elif proposal.direction == "SELL":
                side_ok = tp < entry < sl
            else:
                side_ok = False

            sl_distance = abs(entry - sl)
            tp_distance = abs(tp - entry)
            sl_points = sl_distance / market.point_size
            tp_points = tp_distance / market.point_size

            if (
                not side_ok
                or sl_points < cfg.min_sl_points
                or sl_points > cfg.max_sl_points
                or tp_points < cfg.min_tp_points
            ):
                violations.append(
                    RiskViolation(
                        rule_code="SL_TP_INVALID",
                        message=(
                            f"Invalid SL/TP placement or distance (SL={sl_points:.1f} pts, "
                            f"TP={tp_points:.1f} pts)."
                        ),
                        severity="CRITICAL",
                    )
                )
            else:
                sl_valid = True

        # 13b. Entry drift vs signal reference price (late/chased fills)
        if (
            proposal.reference_price is not None
            and proposal.reference_price > 0.0
            and proposal.atr_value is not None
            and proposal.atr_value > 0.0
            and proposal.entry_price > 0.0
        ):
            drift_atr = abs(proposal.entry_price - proposal.reference_price) / proposal.atr_value
            if drift_atr > cfg.max_entry_drift_atr:
                violations.append(
                    RiskViolation(
                        rule_code="ENTRY_DRIFT_TOO_HIGH",
                        message=(
                            f"Entry drift {drift_atr:.2f}xATR exceeds "
                            f"{cfg.max_entry_drift_atr}xATR limit "
                            f"(reference {proposal.reference_price}, entry {proposal.entry_price})."
                        ),
                        severity="CRITICAL",
                    )
                )

        # 13c. Spread cost in ATR terms (dead-market protection)
        if market.atr_value is not None and market.atr_value > 0.0 and market.point_size > 0.0:
            spread_atr_ratio = (market.spread_points * market.point_size) / market.atr_value
            if spread_atr_ratio > cfg.max_spread_atr_ratio:
                violations.append(
                    RiskViolation(
                        rule_code="SPREAD_TOO_HIGH_IN_ATR_TERMS",
                        message=(
                            f"Spread {spread_atr_ratio:.3f}xATR exceeds "
                            f"{cfg.max_spread_atr_ratio}xATR limit."
                        ),
                        severity="WARNING",
                    )
                )

        # 13d. Cooldown since last filled trade (avoid correlated re-entries)
        if cfg.cooldown_minutes > 0 and account.last_trade_at_utc is not None:
            elapsed_min = (market.now_utc - account.last_trade_at_utc).total_seconds() / 60.0
            if 0.0 <= elapsed_min < cfg.cooldown_minutes:
                violations.append(
                    RiskViolation(
                        rule_code="COOLDOWN_ACTIVE",
                        message=(
                            f"Only {elapsed_min:.0f}m since last filled trade; "
                            f"cooldown is {cfg.cooldown_minutes}m."
                        ),
                        severity="WARNING",
                    )
                )

        # 14. Position sizing & risk cap
        approved_lots: float | None = None
        est_risk_amt: float | None = None
        est_risk_pct: float | None = None

        if sl_valid and account.equity > 0.0:
            if proposal.requested_lot_size is not None:
                ok, code, amt, pct = validate_requested_lot_size(
                    requested_lots=proposal.requested_lot_size,
                    equity=account.equity,
                    sl_distance_price=sl_distance,
                    max_risk_pct=cfg.max_risk_per_trade_pct,
                    contract_size=market.contract_size,
                    min_lot=market.min_lot,
                    max_lot=market.max_lot,
                    lot_step=market.lot_step,
                )
                est_risk_amt, est_risk_pct = amt, pct
                if ok:
                    approved_lots = round(proposal.requested_lot_size, 4)
                else:
                    violations.append(
                        RiskViolation(
                            rule_code=code,
                            message=(
                                f"Requested lot {proposal.requested_lot_size} violates {code} "
                                f"(risk={pct:.4%})."
                            ),
                            severity="CRITICAL",
                        )
                    )
            else:
                lots, amt, pct = calculate_position_size(
                    equity=account.equity,
                    sl_distance_price=sl_distance,
                    risk_pct=cfg.max_risk_per_trade_pct,
                    contract_size=market.contract_size,
                    min_lot=market.min_lot,
                    max_lot=market.max_lot,
                    lot_step=market.lot_step,
                )
                est_risk_amt, est_risk_pct = amt, pct
                if lots is None:
                    violations.append(
                        RiskViolation(
                            rule_code="EXCEEDS_MAX_RISK",
                            message=(
                                f"Minimum lot {market.min_lot} risk ({pct:.4%}) exceeds max "
                                f"risk per trade ({cfg.max_risk_per_trade_pct:.2%})."
                            ),
                            severity="CRITICAL",
                        )
                    )
                else:
                    approved_lots = lots

        if violations:
            return RiskDecision(
                approved=False,
                approved_lot_size=None,
                estimated_risk_amount=est_risk_amt,
                estimated_risk_pct=est_risk_pct,
                violations=violations,
            )

        return RiskDecision(
            approved=True,
            approved_lot_size=approved_lots,
            estimated_risk_amount=est_risk_amt,
            estimated_risk_pct=est_risk_pct,
            violations=[],
        )
