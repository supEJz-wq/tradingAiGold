from typing import Any, Protocol

import numpy as np
import pandas as pd

from ai.labeling.triple_barrier import LABEL_BUY, LABEL_HOLD, LABEL_SELL
from ai.training.trainer import _align_proba


class Strategy(Protocol):
    """Strategy interface producing discrete trading signals (0=HOLD, 1=BUY, 2=SELL)."""

    name: str

    def generate_signals(self, feature_df: pd.DataFrame) -> np.ndarray:
        """Generate one signal per row of feature_df without using future rows."""
        ...


class RuleBasedStrategy:
    """Deterministic causal EMA + RSI baseline strategy."""

    def __init__(self, name: str = "rule_based_ema_rsi") -> None:
        self.name = name

    def generate_signals(self, feature_df: pd.DataFrame) -> np.ndarray:
        n = len(feature_df)
        signals = np.full(n, LABEL_HOLD, dtype=int)
        if n == 0:
            return signals

        ema_diff = feature_df["ema_9_21_diff_atr"].to_numpy(dtype=float)
        rsi = feature_df["rsi_14"].to_numpy(dtype=float)

        valid = (~np.isnan(ema_diff)) & (~np.isnan(rsi))
        buy_mask = valid & (ema_diff > 0.1) & (rsi > 50.0) & (rsi < 70.0)
        sell_mask = valid & (ema_diff < -0.1) & (rsi < 50.0) & (rsi > 30.0)

        signals[buy_mask] = LABEL_BUY
        signals[sell_mask] = LABEL_SELL
        return signals


class ModelBundleStrategy:
    """Strategy backed by a Phase 4 joblib model bundle and calibrated probability thresholds."""

    def __init__(
        self,
        bundle: dict[str, Any],
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
        prob_margin: float | None = None,
        name: str | None = None,
    ) -> None:
        self.bundle = bundle
        self.model = bundle["model"]
        self.feature_names: list[str] = list(bundle["feature_names"])
        # Explicit arguments win; otherwise bundle-swept thresholds (0.60 legacy).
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
        self.name = name or str(bundle.get("model_version", "model_bundle"))

    def generate_signals(self, feature_df: pd.DataFrame) -> np.ndarray:
        n = len(feature_df)
        signals = np.full(n, LABEL_HOLD, dtype=int)
        if n == 0:
            return signals

        X = feature_df[self.feature_names].to_numpy(dtype=float)
        proba = _align_proba(self.model, X)
        p_buy = proba[:, LABEL_BUY]
        p_sell = proba[:, LABEL_SELL]

        p_hold = proba[:, LABEL_HOLD]
        buy_mask = (
            (p_buy >= self.buy_threshold)
            & (p_buy > p_sell)
            & ((p_buy - p_hold) >= self.prob_margin)
        )
        sell_mask = (
            (p_sell >= self.sell_threshold)
            & (p_sell > p_buy)
            & ((p_sell - p_hold) >= self.prob_margin)
        )

        signals[buy_mask] = LABEL_BUY
        signals[sell_mask] = LABEL_SELL
        return signals

