"""CLI script to backfill 10 years of macro/COT history and run XAU/USD event study."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal  # noqa: E402
from app.services.news.history import NewsHistoryService  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill 10y macro/COT history & event study.")
    parser.add_argument("--years", type=int, default=10, help="Lookback years (default: 10)")
    parser.add_argument("--skip-cot", action="store_true", help="Skip 10y CFTC COT download")
    parser.add_argument("--study-only", action="store_true", help="Only run event study on DB")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        svc = NewsHistoryService(db=db)
        if not args.study_only:
            backfill = svc.backfill_10y(
                years=args.years,
                fetch_fred=True,
                fetch_cot=not args.skip_cot,
            )
            print("BACKFILL:", json.dumps(backfill, indent=2, default=str))
        study = svc.run_event_study(seed_brain=True)
        print("EVENT STUDY:", json.dumps(study, indent=2, default=str))
    finally:
        db.close()


if __name__ == "__main__":
    main()

