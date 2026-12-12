"""Refresh external datasets used for research/gating experiments.

Downloads CFTC gold COT (Disaggregated Futures-Only) and writes the FOMC
decision calendar to storage/external/. Run weekly:

    .\\.venv\\Scripts\\python.exe scripts\\fetch_external_data.py --start-year 2022

Outputs (git-ignored data files):
    storage/external/cot_gold.csv
    storage/external/fomc_calendar.csv
"""

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.services.external_data.calendar import (  # noqa: E402
    FOMC_DECISION_DATES,
    fomc_decision_times_utc,
)
from app.services.external_data.cot import build_cot_series, save_cot_series  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-year", type=int, default=2022)
    parser.add_argument("--end-year", type=int, default=2026)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "storage" / "external")
    args = parser.parse_args()

    series = build_cot_series(range(args.start_year, args.end_year + 1))
    cot_path = save_cot_series(series, args.out_dir / "cot_gold.csv")
    print(f"COT: wrote {len(series)} weekly reports to {cot_path}")

    times = fomc_decision_times_utc()
    cal_path = args.out_dir / "fomc_calendar.csv"
    cal_path.parent.mkdir(parents=True, exist_ok=True)
    with cal_path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["decision_date_et", "decision_utc"])
        for day, ts in zip(FOMC_DECISION_DATES, times, strict=True):
            writer.writerow([day.isoformat(), ts.isoformat()])
    print(f"FOMC: wrote {len(times)} decisions to {cal_path}")


if __name__ == "__main__":
    main()
