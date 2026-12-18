import json
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.risk import (
    EmergencyStopRequest,
    EmergencyStopResetRequest,
    EmergencyStopStatusResponse,
    RiskConfigSchema,
    RiskEventResponse,
    RiskViolationResponse,
    TradeValidationRequest,
    TradeValidationResponse,
)
from app.services.risk.service import RiskService
from trading.risk.models import (
    AccountRiskState,
    MarketRiskState,
    RiskConfig,
    TradeProposal,
)

router = APIRouter(prefix="/risk", tags=["Risk Management"])


@router.get("/config", response_model=RiskConfigSchema)
def get_risk_config(db: Session = Depends(get_db)) -> RiskConfigSchema:
    cfg = RiskService(db=db).get_config()
    return RiskConfigSchema(**asdict(cfg))


@router.put("/config", response_model=RiskConfigSchema)
def update_risk_config(
    request: RiskConfigSchema,
    db: Session = Depends(get_db),
) -> RiskConfigSchema:
    try:
        cfg = RiskConfig(**request.model_dump())
        saved = RiskService(db=db).update_config(cfg)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return RiskConfigSchema(**asdict(saved))


@router.post("/config/reset-defaults", response_model=RiskConfigSchema)
def reset_risk_config_defaults(
    db: Session = Depends(get_db),
) -> RiskConfigSchema:
    """Restore all risk limits to the normal coded defaults (RiskConfig())."""
    saved = RiskService(db=db).update_config(RiskConfig())
    return RiskConfigSchema(**asdict(saved))


@router.get("/emergency-stop", response_model=EmergencyStopStatusResponse)
def get_emergency_stop(db: Session = Depends(get_db)) -> EmergencyStopStatusResponse:
    data = RiskService(db=db).get_emergency_stop_status()
    return EmergencyStopStatusResponse(**data)


@router.post("/emergency-stop", response_model=EmergencyStopStatusResponse)
def activate_emergency_stop(
    request: EmergencyStopRequest,
    db: Session = Depends(get_db),
) -> EmergencyStopStatusResponse:
    data = RiskService(db=db).trigger_emergency_stop(reason=request.reason)
    return EmergencyStopStatusResponse(**data)


@router.post("/emergency-stop/reset", response_model=EmergencyStopStatusResponse)
def reset_emergency_stop(
    request: EmergencyStopResetRequest,
    db: Session = Depends(get_db),
) -> EmergencyStopStatusResponse:
    try:
        data = RiskService(db=db).reset_emergency_stop(
            confirm_manual_reactivation=request.confirm_manual_reactivation,
            note=request.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return EmergencyStopStatusResponse(**data)


@router.post("/validate", response_model=TradeValidationResponse)
def validate_trade(
    request: TradeValidationRequest,
    db: Session = Depends(get_db),
) -> TradeValidationResponse:
    proposal = TradeProposal(**request.proposal.model_dump())
    account = AccountRiskState(**request.account.model_dump())
    market = MarketRiskState(**request.market.model_dump())
    decision = RiskService(db=db).validate_trade(
        proposal=proposal,
        account=account,
        market=market,
        record_accepted_key=request.record_accepted_key,
    )
    return TradeValidationResponse(
        approved=decision.approved,
        approved_lot_size=decision.approved_lot_size,
        estimated_risk_amount=decision.estimated_risk_amount,
        estimated_risk_pct=decision.estimated_risk_pct,
        violations=[
            RiskViolationResponse(
                rule_code=v.rule_code,
                message=v.message,
                severity=v.severity,
            )
            for v in decision.violations
        ],
    )


@router.get("/events", response_model=list[RiskEventResponse])
def list_risk_events(
    event_type: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[RiskEventResponse]:
    rows = RiskService(db=db).list_events(limit=limit, event_type=event_type)
    return [
        RiskEventResponse(
            event_id=r.EventID,
            event_type=r.EventType,
            severity=r.Severity,
            rule_code=r.RuleCode,
            symbol_name=r.SymbolName,
            idempotency_key=r.IdempotencyKey,
            details=json.loads(r.DetailsJSON),
            created_at_utc=r.CreatedAtUTC,
        )
        for r in rows
    ]
