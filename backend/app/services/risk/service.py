import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT_DIR
from app.models.risk import RiskEvent
from app.models.system import AppSetting

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from trading.risk.engine import RiskEngine  # noqa: E402
from trading.risk.models import (  # noqa: E402
    AccountRiskState,
    MarketRiskState,
    RiskConfig,
    RiskDecision,
    TradeProposal,
)

KEY_RISK_CONFIG = "risk.config"
KEY_EMERGENCY_STOP = "risk.emergency_stop"
KEY_AUTO_TRADING = "trading.auto_enabled"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RiskService:
    """Manages persistent risk limits, emergency stop state, validation, and audit events."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _get_setting(self, key: str) -> str | None:
        row = self.db.scalar(select(AppSetting).where(AppSetting.SettingKey == key))
        return row.SettingValue if row is not None else None

    def _upsert_setting(self, key: str, value: str, description: str) -> None:
        row = self.db.scalar(select(AppSetting).where(AppSetting.SettingKey == key))
        if row is None:
            self.db.add(
                AppSetting(
                    SettingKey=key,
                    SettingValue=value,
                    Description=description,
                    UpdatedAtUTC=_utc_now(),
                )
            )
        else:
            row.SettingValue = value
            row.UpdatedAtUTC = _utc_now()

    def _record_event(
        self,
        event_type: str,
        severity: str,
        rule_code: str,
        details: dict[str, Any],
        symbol_name: str | None = None,
        idempotency_key: str | None = None,
    ) -> RiskEvent:
        event = RiskEvent(
            EventType=event_type,
            Severity=severity,
            RuleCode=rule_code,
            SymbolName=symbol_name,
            IdempotencyKey=idempotency_key,
            DetailsJSON=json.dumps(details),
        )
        self.db.add(event)
        return event

    def get_config(self) -> RiskConfig:
        raw = self._get_setting(KEY_RISK_CONFIG)
        if not raw:
            return RiskConfig()
        data = json.loads(raw)
        return RiskConfig(**data)

    def update_config(self, cfg: RiskConfig) -> RiskConfig:
        payload = asdict(cfg)
        self._upsert_setting(
            KEY_RISK_CONFIG,
            json.dumps(payload),
            "GoldAI demo risk management configuration",
        )
        self._record_event(
            event_type="RISK_CONFIG_UPDATED",
            severity="INFO",
            rule_code="CONFIG_UPDATED",
            details=payload,
        )
        self.db.commit()
        return cfg

    def get_emergency_stop_status(self) -> dict[str, Any]:
        raw_stop = self._get_setting(KEY_EMERGENCY_STOP)
        if raw_stop:
            stop_data = json.loads(raw_stop)
        else:
            stop_data = {"active": False, "reason": None, "triggered_at_utc": None}

        auto_raw = self._get_setting(KEY_AUTO_TRADING)
        auto_enabled = (auto_raw or "false").lower() == "true"
        return {
            "active": bool(stop_data.get("active", False)),
            "reason": stop_data.get("reason"),
            "triggered_at_utc": (
                datetime.fromisoformat(stop_data["triggered_at_utc"])
                if stop_data.get("triggered_at_utc")
                else None
            ),
            "auto_trading_enabled": False if stop_data.get("active") else auto_enabled,
        }

    def trigger_emergency_stop(self, reason: str) -> dict[str, Any]:
        now = _utc_now()
        payload = {
            "active": True,
            "reason": reason,
            "triggered_at_utc": now.isoformat(),
        }
        self._upsert_setting(
            KEY_EMERGENCY_STOP,
            json.dumps(payload),
            "Emergency stop status and reason",
        )
        self._upsert_setting(
            KEY_AUTO_TRADING,
            "false",
            "Automatic demo trading activation flag",
        )
        self._record_event(
            event_type="EMERGENCY_STOP_TRIGGERED",
            severity="CRITICAL",
            rule_code="EMERGENCY_STOP_ACTIVE",
            details=payload,
        )
        self.db.commit()
        return self.get_emergency_stop_status()

    def reset_emergency_stop(self, confirm_manual_reactivation: bool, note: str) -> dict[str, Any]:
        if not confirm_manual_reactivation:
            raise ValueError(
                "Manual reactivation requires confirm_manual_reactivation=True."
            )

        payload = {
            "active": False,
            "reason": None,
            "triggered_at_utc": None,
        }
        self._upsert_setting(
            KEY_EMERGENCY_STOP,
            json.dumps(payload),
            "Emergency stop status and reason",
        )
        # Never automatically re-enable automatic trading on reset.
        self._upsert_setting(
            KEY_AUTO_TRADING,
            "false",
            "Automatic demo trading activation flag",
        )
        self._record_event(
            event_type="EMERGENCY_STOP_RESET",
            severity="WARNING",
            rule_code="EMERGENCY_STOP_CLEARED",
            details={"note": note, "reset_at_utc": _utc_now().isoformat()},
        )
        self.db.commit()
        return self.get_emergency_stop_status()

    def validate_trade(
        self,
        proposal: TradeProposal,
        account: AccountRiskState,
        market: MarketRiskState,
        record_accepted_key: bool = False,
    ) -> RiskDecision:
        cfg = self.get_config()
        stop_status = self.get_emergency_stop_status()

        # Persisted emergency stop cannot be bypassed by caller input.
        effective_account = AccountRiskState(
            is_demo=account.is_demo,
            equity=account.equity,
            balance=account.balance,
            peak_equity=account.peak_equity,
            daily_starting_equity=account.daily_starting_equity,
            open_positions_count=account.open_positions_count,
            emergency_stop_active=account.emergency_stop_active or stop_status["active"],
            emergency_stop_reason=account.emergency_stop_reason or stop_status["reason"],
        )

        existing_keys: set[str] = set()
        if proposal.idempotency_key:
            matched = self.db.scalars(
                select(RiskEvent.IdempotencyKey).where(
                    RiskEvent.EventType == "TRADE_APPROVED_KEY",
                    RiskEvent.IdempotencyKey == proposal.idempotency_key,
                )
            ).all()
            existing_keys = {k for k in matched if k}

        decision = RiskEngine(config=cfg).validate_trade(
            proposal=proposal,
            account=effective_account,
            market=market,
            existing_idempotency_keys=existing_keys,
        )

        if not decision.approved:
            primary = decision.violations[0]
            self._record_event(
                event_type="TRADE_REJECTED",
                severity=primary.severity,
                rule_code=primary.rule_code,
                symbol_name=proposal.symbol_name,
                idempotency_key=proposal.idempotency_key,
                details={
                    "direction": proposal.direction,
                    "violations": [
                        {
                            "rule_code": v.rule_code,
                            "severity": v.severity,
                            "message": v.message,
                        }
                        for v in decision.violations
                    ],
                },
            )
            self.db.commit()
        elif record_accepted_key and proposal.idempotency_key:
            self._record_event(
                event_type="TRADE_APPROVED_KEY",
                severity="INFO",
                rule_code="APPROVED",
                symbol_name=proposal.symbol_name,
                idempotency_key=proposal.idempotency_key,
                details={
                    "direction": proposal.direction,
                    "approved_lot_size": decision.approved_lot_size,
                    "estimated_risk_pct": decision.estimated_risk_pct,
                },
            )
            self.db.commit()

        return decision

    def list_events(self, limit: int = 100, event_type: str | None = None) -> list[RiskEvent]:
        stmt = select(RiskEvent)
        if event_type is not None:
            stmt = stmt.where(RiskEvent.EventType == event_type)
        stmt = stmt.order_by(RiskEvent.CreatedAtUTC.desc(), RiskEvent.EventID.desc()).limit(limit)
        return list(self.db.scalars(stmt).all())
