"""CFTC Commitments of Traders (gold) ingestion.

Source: CFTC Disaggregated Futures-Only yearly zips at
https://www.cftc.gov/files/dea/history/fut_disagg_txt_<year>.zip (no key required).
Positions are as of Tuesday and released Friday afternoon (ET); this module marks a
report as available 4 calendar days after its report date (conservative) so merged
features never peek at unpublished data.
"""

import io
import time
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

CFTC_ZIP_URL = "https://www.cftc.gov/files/dea/history/fut_disagg_txt_{year}.zip"
GOLD_MARKET_NAME = "GOLD - COMMODITY EXCHANGE INC."
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    )
}
AVAILABLE_LAG_DAYS = 4


def fetch_cot_year(year: int, timeout: int = 60, retries: int = 3) -> pd.DataFrame:
    """Download one yearly Disaggregated Futures-Only zip and return gold rows."""
    url = CFTC_ZIP_URL.format(year=year)
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=_HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                content = resp.read()
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                frame = pd.read_csv(zf.open(zf.namelist()[0]), low_memory=False)
            mask = frame["Market_and_Exchange_Names"].astype(str).str.strip() == GOLD_MARKET_NAME
            return frame.loc[mask].copy()
        except Exception as exc:  # CFTC host is intermittently slow; retry then raise
            last_exc = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"CFTC download failed for {year}: {last_exc}") from last_exc


def build_cot_series(years: range) -> pd.DataFrame:
    """Fetch and normalize weekly gold COT into the analysis-ready series."""
    frames = [fetch_cot_year(year) for year in years]
    cot = pd.concat(frames, ignore_index=True)
    cot["report_date"] = pd.to_datetime(cot["Report_Date_as_YYYY-MM-DD"])
    cot["mm_long"] = pd.to_numeric(cot["M_Money_Positions_Long_All"], errors="coerce")
    cot["mm_short"] = pd.to_numeric(cot["M_Money_Positions_Short_All"], errors="coerce")
    cot["mm_net"] = cot["mm_long"] - cot["mm_short"]
    # Causal rolling percentile: rank of current value within trailing 52 weeks.
    cot = cot.sort_values("report_date").reset_index(drop=True)
    cot["mm_net_pct52"] = cot["mm_net"].rolling(52).rank(pct=True)
    cot["mm_net_chg4"] = cot["mm_net"] - cot["mm_net"].shift(4)
    cot["available_from"] = cot["report_date"] + pd.Timedelta(days=AVAILABLE_LAG_DAYS)
    return pd.DataFrame(
        cot[["report_date", "available_from", "mm_long", "mm_short", "mm_net",
             "mm_net_pct52", "mm_net_chg4"]]
    )


def save_cot_series(series: pd.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    series.to_csv(path, index=False)
    return path


def load_cot_series(path: Path) -> pd.DataFrame:
    cot = pd.read_csv(path, parse_dates=["report_date", "available_from"])
    return cot.sort_values("available_from").reset_index(drop=True)


def align_cot_to_bars(bar_times: pd.Series, cot: pd.DataFrame) -> pd.DataFrame:
    """Backward-merge the latest published COT report onto each bar time.

    Returns DataFrame aligned to ``bar_times`` with columns
    ``cot_net``, ``cot_pct52``, ``cot_chg4`` (NaN before the first publication).
    """
    bars = pd.DataFrame({"open_time_utc": pd.to_datetime(bar_times).values})
    merged = pd.merge_asof(
        bars,
        cot[["available_from", "mm_net", "mm_net_pct52", "mm_net_chg4"]],
        left_on="open_time_utc",
        right_on="available_from",
        direction="backward",
    )
    return pd.DataFrame(
        {
            "cot_net": merged["mm_net"].to_numpy(dtype=float),
            "cot_pct52": merged["mm_net_pct52"].to_numpy(dtype=float),
            "cot_chg4": merged["mm_net_chg4"].to_numpy(dtype=float),
        }
    )
