import math


def calculate_position_size(
    equity: float,
    sl_distance_price: float,
    risk_pct: float,
    contract_size: float,
    min_lot: float,
    max_lot: float,
    lot_step: float,
) -> tuple[float | None, float, float]:
    """Compute risk-bounded lot size aligned to lot_step.

    Returns (approved_lots_or_None, estimated_risk_amount, estimated_risk_pct).
    Returns None if even `min_lot` exceeds the allowed risk budget.
    """
    if equity <= 0.0 or sl_distance_price <= 0.0 or contract_size <= 0.0 or lot_step <= 0.0:
        return None, 0.0, 0.0

    risk_per_lot = sl_distance_price * contract_size
    if risk_per_lot <= 0.0:
        return None, 0.0, 0.0

    risk_budget = equity * risk_pct
    raw_lots = risk_budget / risk_per_lot
    steps = math.floor((raw_lots + 1e-12) / lot_step)
    lots = round(steps * lot_step, 4)

    if lots < min_lot:
        min_risk_amt = min_lot * risk_per_lot
        return None, round(min_risk_amt, 4), round(min_risk_amt / equity, 6)

    lots = min(lots, max_lot)
    est_risk_amt = lots * risk_per_lot
    return lots, round(est_risk_amt, 4), round(est_risk_amt / equity, 6)


def validate_requested_lot_size(
    requested_lots: float,
    equity: float,
    sl_distance_price: float,
    max_risk_pct: float,
    contract_size: float,
    min_lot: float,
    max_lot: float,
    lot_step: float,
) -> tuple[bool, str, float, float]:
    """Validate an explicit requested lot size against constraints and max risk."""
    if equity <= 0.0 or sl_distance_price <= 0.0 or contract_size <= 0.0 or lot_step <= 0.0:
        return False, "LOT_SIZE_INVALID", 0.0, 0.0

    risk_amt = requested_lots * sl_distance_price * contract_size
    risk_pct = risk_amt / equity

    if requested_lots < min_lot or requested_lots > max_lot:
        return False, "LOT_SIZE_INVALID", round(risk_amt, 4), round(risk_pct, 6)

    steps = requested_lots / lot_step
    if abs(steps - round(steps)) > 1e-6:
        return False, "LOT_SIZE_INVALID", round(risk_amt, 4), round(risk_pct, 6)

    if risk_pct > max_risk_pct + 1e-9:
        return False, "EXCEEDS_MAX_RISK", round(risk_amt, 4), round(risk_pct, 6)

    return True, "OK", round(risk_amt, 4), round(risk_pct, 6)

