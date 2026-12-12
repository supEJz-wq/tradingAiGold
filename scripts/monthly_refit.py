"""Monthly rolling refit automation for GoldAI (demo account only).

Syncs latest MT5 candles, trains a fresh XGBoost MTF candidate with
``refit_on_all=True`` (selection metrics from the train-split model; shipped
model refit on 100% of data), and — unless ``--no-activate`` is passed —
activates it for forward demo monitoring when guardrails pass:

  * selection test_thresholded: at least 100 trades, expectancy > 0R and
    profit factor >= 1.15 (a merely-not-terrible model must never ship)
  * walk-forward F1 mean >= 0.30

Idempotence: exits early if a refit model was created within the last
20 days (override with ``--force``). Register monthly via
``scripts/register_monthly_refit.ps1``.

Usage:
    .\\.venv\\Scripts\\python.exe scripts\\monthly_refit.py [--dry-run] [--force] [--no-activate]
"""

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))


def _recent_refit_model(db) -> int | None:
    from sqlalchemy import select

    from app.models.ai import AIModel

    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=20)
    rows = db.scalars(
        select(AIModel)
        .where(AIModel.ModelType == "xgboost", AIModel.CreatedAtUTC >= cutoff)
        .order_by(AIModel.CreatedAtUTC.desc())
    ).all()
    for row in rows:
        try:
            if json.loads(row.MetricsJSON).get("refit_on_all"):
                return row.ModelID
        except Exception:
            continue
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="print plan only; no sync/train/activate"
    )
    parser.add_argument(
        "--force", action="store_true", help="ignore the 20-day idempotence guard"
    )
    parser.add_argument(
        "--no-activate",
        action="store_true",
        help="register candidate only; do not activate",
    )
    parser.add_argument("--symbol-id", type=int, default=103)
    args = parser.parse_args()

    if args.dry_run:
        print(
            "DRY RUN: would sync MT5, train xgboost/MTF refit_on_all, "
            "apply guardrails, activate (unless --no-activate)."
        )
        return 0

    from app.database.session import SessionLocal
    from app.services.market_data.ingestion import MarketDataIngestionService
    from app.services.training.service import TrainingService

    db = SessionLocal()
    try:
        if not args.force:
            recent = _recent_refit_model(db)
            if recent is not None:
                print(
                    f"SKIP: refit model {recent} created within 20 days "
                    "(use --force to override)."
                )
                return 0

        MarketDataIngestionService(db=db).sync_from_mt5(
            timeframes=["M15", "H1", "H4", "D1"], incremental=True
        )
        _session, model = TrainingService(db=db).run_training_sync(
            symbol_id=args.symbol_id,
            model_type="xgboost",
            feature_scope="MTF",
            dataset_version="xauusd_m15_v1",
            horizon_bars=16,
            tp_atr_mult=1.5,
            sl_atr_mult=1.0,
            hyperparameters={},
            refit_on_all=True,
        )
        metrics = json.loads(model.MetricsJSON)
        test_thr = metrics.get("test_thresholded", {})
        wf_f1 = metrics.get("walk_forward_f1_mean") or 0.0
        guardrails_pass = (
            int(test_thr.get("trade_count", 0)) >= 100
            and float(test_thr.get("expectancy_r", -999)) > 0.0
            and float(test_thr.get("profit_factor", 0.0)) >= 1.15
            and float(wf_f1) >= 0.30
        )
        print(
            f"TRAINED model={model.ModelID} version={model.ModelVersion} "
            f"test_thr_expR={test_thr.get('expectancy_r')} "
            f"trades={test_thr.get('trade_count')} wf_f1={wf_f1} "
            f"guardrails_pass={guardrails_pass}"
        )
        if args.no_activate:
            print("NOT ACTIVATED (--no-activate): candidate left PENDING_REVIEW.")
        elif guardrails_pass:
            approved = TrainingService(db=db).approve_model(model.ModelID)
            print(f"ACTIVATED model={approved.ModelID} active={approved.IsActive}")
        else:
            print(
                "NOT ACTIVATED: guardrails failed; candidate left "
                "PENDING_REVIEW for manual review."
            )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
