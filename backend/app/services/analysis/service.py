import json
import math
import sys
from datetime import datetime

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT_DIR
from app.models.ai import FeatureSet
from app.models.market_data import MarketCandle
from app.schemas.analysis import (
    FeatureSnapshotResponse,
    MultiTimeframeSummaryResponse,
    TimeframeSummary,
)

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ai.features.pipeline import (  # noqa: E402
    FEATURE_COLUMNS,
    FEATURE_SET_VERSION,
    build_multi_timeframe_features,
    compute_timeframe_features,
)

TIMEFRAMES = ("M15", "H1", "H4", "D1")


def _clean_float(val) -> float | None:
    if val is None:
        return None
    f = float(val)
    return None if math.isnan(f) or math.isinf(f) else f


def _clean_int(val) -> int | None:
    if val is None:
        return None
    f = float(val)
    return None if math.isnan(f) or math.isinf(f) else int(f)


class AnalysisService:
    """Loads MarketCandles from GoldAI_DB and computes leak-free multi-timeframe analysis."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def ensure_feature_set_registered(self) -> FeatureSet:
        existing = self.db.scalar(
            select(FeatureSet).where(FeatureSet.Version == FEATURE_SET_VERSION)
        )
        if existing is not None:
            return existing

        fs = FeatureSet(
            Version=FEATURE_SET_VERSION,
            Description="Phase 3 multi-timeframe technical, structure, and regime features.",
            FeatureListJSON=json.dumps(FEATURE_COLUMNS),
        )
        self.db.add(fs)
        self.db.commit()
        return fs

    def load_candles_df(
        self,
        symbol_id: int,
        timeframe: str,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        limit: int = 2000,
    ) -> pd.DataFrame:
        stmt = select(MarketCandle).where(
            MarketCandle.SymbolID == symbol_id,
            MarketCandle.Timeframe == timeframe,
        )
        if start_utc is not None:
            stmt = stmt.where(MarketCandle.OpenTimeUTC >= start_utc)
        if end_utc is not None:
            stmt = stmt.where(MarketCandle.OpenTimeUTC <= end_utc)
        stmt = stmt.order_by(MarketCandle.OpenTimeUTC.desc()).limit(limit)

        rows = list(reversed(self.db.scalars(stmt).all()))
        if not rows:
            return pd.DataFrame()

        return pd.DataFrame(
            [
                {
                    "open_time_utc": r.OpenTimeUTC,
                    "open": float(r.OpenPrice),
                    "high": float(r.HighPrice),
                    "low": float(r.LowPrice),
                    "close": float(r.ClosePrice),
                    "tick_volume": int(r.TickVolume),
                    "spread_points": int(r.SpreadPoints),
                    "real_volume": int(r.RealVolume),
                }
                for r in rows
            ]
        )

    def get_summary(self, symbol_id: int) -> MultiTimeframeSummaryResponse:
        candles_by_tf = {tf: self.load_candles_df(symbol_id, tf, limit=1000) for tf in TIMEFRAMES}
        summaries: list[TimeframeSummary] = []

        for tf in TIMEFRAMES:
            df = candles_by_tf[tf]
            if df.empty:
                summaries.append(TimeframeSummary(timeframe=tf, candle_count=0))
                continue

            feat = compute_timeframe_features(df)
            last = feat.iloc[-1]
            summaries.append(
                TimeframeSummary(
                    timeframe=tf,
                    candle_count=len(feat),
                    latest_open_time_utc=pd.Timestamp(last["open_time_utc"]).to_pydatetime(),
                    latest_close=_clean_float(last["close"]),
                    ema_9=_clean_float(last["ema_9"]),
                    ema_21=_clean_float(last["ema_21"]),
                    ema_50=_clean_float(last["ema_50"]),
                    rsi_14=_clean_float(last["rsi_14"]),
                    atr_14=_clean_float(last["atr_14"]),
                    trend_dir=_clean_int(last["trend_dir"]),
                    volatility_regime=_clean_int(last["volatility_regime"]),
                    last_swing_high=_clean_float(last["last_swing_high"]),
                    last_swing_low=_clean_float(last["last_swing_low"]),
                )
            )

        mtf_df = build_multi_timeframe_features(candles_by_tf)
        alignment = (
            _clean_int(mtf_df.iloc[-1]["mtf_trend_alignment"]) if not mtf_df.empty else None
        )

        return MultiTimeframeSummaryResponse(
            symbol_id=symbol_id,
            feature_set_version=FEATURE_SET_VERSION,
            timeframes=summaries,
            mtf_trend_alignment=alignment,
        )

    def get_feature_snapshots(
        self,
        symbol_id: int,
        limit: int = 100,
    ) -> FeatureSnapshotResponse:
        candles_by_tf = {tf: self.load_candles_df(symbol_id, tf, limit=1500) for tf in TIMEFRAMES}
        mtf_df = build_multi_timeframe_features(candles_by_tf)
        if mtf_df.empty:
            return FeatureSnapshotResponse(
                symbol_id=symbol_id,
                feature_set_version=FEATURE_SET_VERSION,
                count=0,
                rows=[],
            )

        tail = mtf_df.tail(limit).copy()
        records: list[dict] = []
        for _, row in tail.iterrows():
            item: dict = {
                "open_time_utc": pd.Timestamp(row["open_time_utc"]).isoformat(),
                "decision_time_utc": pd.Timestamp(row["decision_time_utc"]).isoformat(),
                "close": _clean_float(row["close"]),
            }
            for col in FEATURE_COLUMNS:
                if col in row:
                    val = row[col]
                    item[col] = (
                        None
                        if pd.isna(val)
                        else (int(val) if isinstance(val, (int,)) else _clean_float(val))
                    )
            records.append(item)

        return FeatureSnapshotResponse(
            symbol_id=symbol_id,
            feature_set_version=FEATURE_SET_VERSION,
            count=len(records),
            rows=records,
        )
