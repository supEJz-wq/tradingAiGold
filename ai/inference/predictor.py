from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pandas as pd

from ai.labeling.triple_barrier import LABEL_BUY, LABEL_HOLD, LABEL_SELL
from ai.training.trainer import _align_proba


@dataclass(frozen=True)
class PredictionResult:
    final_signal: str
    buy_probability: float
    sell_probability: float
    hold_probability: float
    candle_open_time_utc: datetime
    decision_time_utc: datetime
    reference_price: float
    spread_points: int
    model_version: str


class SignalPredictor:
    """Pure inference wrapper over a Phase 4 trained model bundle."""

    def __init__(
        self,
        bundle: dict[str, Any],
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
        prob_margin: float | None = None,
    ) -> None:
        if "model" not in bundle or "feature_names" not in bundle:
            raise ValueError("Invalid model bundle: 'model' and 'feature_names' are required.")
        self.bundle = bundle
        self.model = bundle["model"]
        self.feature_names: list[str] = list(bundle["feature_names"])
        self.model_version = str(bundle.get("model_version", "unknown"))
        # Explicit arguments win; otherwise use thresholds swept at training
        # time and stored in the bundle; legacy bundles fall back to 0.60.
        self.buy_threshold = float(
            buy_threshold
            if buy_threshold is not None
            else bundle.get("buy_threshold", 0.60)
        )
        self.sell_threshold = float(
            sell_threshold
            if sell_threshold is not None
            else bundle.get("sell_threshold", 0.60)
        )
        self.prob_margin = float(
            prob_margin
            if prob_margin is not None
            else bundle.get("prob_margin", 0.0)
        )

    def predict_latest(self, feature_df: pd.DataFrame) -> PredictionResult:
        if feature_df.empty:
            raise ValueError("Cannot generate prediction from an empty feature DataFrame.")

        missing = [c for c in self.feature_names if c not in feature_df.columns]
        if missing:
            raise ValueError(f"Missing required feature columns: {missing}")

        ordered = feature_df.sort_values("open_time_utc").reset_index(drop=True)
        latest_row = ordered.iloc[[-1]]
        X = latest_row[self.feature_names].to_numpy(dtype=float)

        proba = _align_proba(self.model, X)[0]
        total = float(proba.sum())
        if total > 0.0:
            proba = proba / total
        else:
            proba = proba.copy()
            proba[LABEL_HOLD] = 1.0

        p_hold = round(float(proba[LABEL_HOLD]), 6)
        p_buy = round(float(proba[LABEL_BUY]), 6)
        p_sell = round(float(proba[LABEL_SELL]), 6)

        if (
            p_buy >= self.buy_threshold
            and p_buy > p_sell
            and (p_buy - p_hold) >= self.prob_margin
        ):
            final_signal = "BUY"
        elif (
            p_sell >= self.sell_threshold
            and p_sell > p_buy
            and (p_sell - p_hold) >= self.prob_margin
        ):
            final_signal = "SELL"
        else:
            final_signal = "HOLD"

        row0 = latest_row.iloc[0]
        raw_open = pd.Timestamp(row0["open_time_utc"]).to_pydatetime()
        if not isinstance(raw_open, datetime):
            raise ValueError("Invalid open_time_utc timestamp on latest feature row.")
        candle_open = raw_open

        if "decision_time_utc" in row0:
            raw_decision = pd.Timestamp(row0["decision_time_utc"]).to_pydatetime()
            decision_time = raw_decision if isinstance(raw_decision, datetime) else candle_open
        else:
            decision_time = candle_open
        spread_pts = int(row0["spread_points"]) if "spread_points" in row0 else 0

        return PredictionResult(
            final_signal=final_signal,
            buy_probability=p_buy,
            sell_probability=p_sell,
            hold_probability=p_hold,
            candle_open_time_utc=candle_open,
            decision_time_utc=decision_time,
            reference_price=float(row0["close"]),
            spread_points=spread_pts,
            model_version=self.model_version,
        )

