"""Probability calibration, threshold sweeping, and label-overlap weighting.

Placed in its own module (not ``trainer``) so the calibrated wrapper class is
importable at unpickle time from any entry point.
"""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

from ai.labeling.triple_barrier import LABEL_BUY, LABEL_HOLD, LABEL_SELL


def align_proba(model: Any, X: np.ndarray) -> np.ndarray:
    """Return probabilities with columns ordered [HOLD=0, BUY=1, SELL=2]."""
    raw_proba = model.predict_proba(X)
    if hasattr(model, "classes_"):
        classes = list(model.classes_)
    elif hasattr(model, "named_steps") and "clf" in model.named_steps:
        classes = list(model.named_steps["clf"].classes_)
    else:
        return np.asarray(raw_proba, dtype=float)

    if classes == [0, 1, 2]:
        return np.asarray(raw_proba, dtype=float)

    aligned = np.zeros((len(X), 3), dtype=float)
    for col_idx, cls_val in enumerate(classes):
        if int(cls_val) in (0, 1, 2):
            aligned[:, int(cls_val)] = raw_proba[:, col_idx]
    row_sums = aligned.sum(axis=1, keepdims=True)
    row_sums[row_sums == 0.0] = 1.0
    return aligned / row_sums


class IsotonicCalibratedModel:
    """One-vs-rest isotonic calibration wrapped around a fitted base model.

    Fitted on a chronological validation split that the base model never saw,
    so the calibrators map raw scores to empirical frequencies honestly.
    """

    classes_ = np.array([LABEL_HOLD, LABEL_BUY, LABEL_SELL])

    def __init__(
        self,
        base_model: Any,
        calibrators: dict[int, IsotonicRegression] | None = None,
    ) -> None:
        self.base_model = base_model
        self.calibrators: dict[int, IsotonicRegression] = calibrators or {}

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        raw = align_proba(self.base_model, np.asarray(X, dtype=float))
        calibrated = np.array(raw, dtype=float, copy=True)
        for cls_idx, calibrator in self.calibrators.items():
            calibrated[:, cls_idx] = calibrator.predict(
                np.clip(raw[:, cls_idx], 0.0, 1.0)
            )
        calibrated = np.clip(calibrated, 0.0, None)
        row_sums = calibrated.sum(axis=1, keepdims=True)
        empty = row_sums[:, 0] <= 0.0
        if np.any(empty):
            calibrated[empty, :] = 0.0
            calibrated[empty, LABEL_HOLD] = 1.0
            row_sums[empty] = 1.0
        return calibrated / row_sums

    def predict(self, X: np.ndarray) -> np.ndarray:
        return np.argmax(self.predict_proba(X), axis=1)


def fit_isotonic_calibration(
    base_model: Any,
    X_cal: np.ndarray,
    y_cal: np.ndarray,
    min_class_samples: int = 20,
) -> IsotonicCalibratedModel:
    """Fit per-class isotonic calibrators on held-out (validation) data."""
    raw = align_proba(base_model, X_cal)
    calibrators: dict[int, IsotonicRegression] = {}
    for cls_idx in (LABEL_HOLD, LABEL_BUY, LABEL_SELL):
        target = (y_cal == cls_idx).astype(float)
        n_pos = int(target.sum())
        n_neg = int(len(target) - n_pos)
        if n_pos < min_class_samples or n_neg < min_class_samples:
            continue
        calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        calibrator.fit(np.clip(raw[:, cls_idx], 0.0, 1.0), target)
        calibrators[cls_idx] = calibrator
    return IsotonicCalibratedModel(base_model=base_model, calibrators=calibrators)


#: Threshold assigned to a direction whose best validation LCB expectancy is
#: non-positive (see ``sweep_thresholds``). Deliberately above the sweep
#: candidate range so the direction effectively never fires live.
DISABLED_THRESHOLD = 0.99


def _direction_score(returns: np.ndarray) -> float:
    """Lower-confidence-bound expectancy: mean minus one standard error."""
    if len(returns) == 0:
        return float("-inf")
    mean = float(np.mean(returns))
    if len(returns) < 2:
        return mean
    se = float(np.std(returns, ddof=1) / np.sqrt(len(returns)))
    return mean - se


def sweep_thresholds(
    proba: np.ndarray,
    df: pd.DataFrame,
    candidates: np.ndarray | None = None,
    margins: tuple[float, ...] = (0.0, 0.05, 0.10, 0.15),
    min_trades: int | None = None,
    fallback_threshold: float = 0.60,
) -> tuple[float, float, float, dict[str, Any]]:
    """Pick buy/sell thresholds (+probability margin) maximizing WF-style expectancy.

    Each direction is swept independently on validation probabilities using
    the continuous ``long_r``/``short_r`` columns, scoring candidates by the
    lower confidence bound of mean R so tiny-sample extremes cannot win.
    Returns ``(buy_threshold, sell_threshold, margin, details)``.

    Guard: a direction whose best LCB expectancy is non-positive is
    disabled (``DISABLED_THRESHOLD``) instead of shipping the least-bad
    losing threshold — otherwise live signals fire constantly on a side
    with no edge (e.g. sell at 0.35 with −0.27R validation expectancy).
    """
    if candidates is None:
        candidates = np.round(np.arange(0.35, 0.851, 0.05), 2)
    if min_trades is None:
        min_trades = int(min(200, max(30, round(0.02 * len(df)))))

    long_r = (
        df["long_r"].to_numpy(dtype=float)
        if "long_r" in df.columns
        else np.zeros(len(df))
    )
    short_r = (
        df["short_r"].to_numpy(dtype=float)
        if "short_r" in df.columns
        else np.zeros(len(df))
    )
    p_hold = proba[:, LABEL_HOLD]
    p_buy = proba[:, LABEL_BUY]
    p_sell = proba[:, LABEL_SELL]

    details: dict[str, Any] = {"min_trades": int(min_trades), "directions": {}}
    chosen: dict[str, tuple[float, float]] = {}

    for direction, p_dir, p_opp, returns in (
        ("BUY", p_buy, p_sell, long_r),
        ("SELL", p_sell, p_buy, short_r),
    ):
        best: tuple[float, float, float, int, float] | None = None
        for margin in margins:
            margin_ok = (p_dir - p_hold) >= margin
            for thr in candidates:
                mask = (p_dir >= thr) & (p_dir > p_opp) & margin_ok
                n_trades = int(mask.sum())
                if n_trades < min_trades:
                    continue
                rets = returns[mask]
                score = _direction_score(rets)
                # Tie-break toward higher threshold / larger margin (fewer,
                # higher-quality trades) via the secondary tuple elements.
                candidate = (score, float(thr), float(margin), n_trades, float(np.mean(rets)))
                if best is None or candidate[:3] > best[:3]:
                    best = candidate
        if best is None:
            chosen[direction] = (fallback_threshold, 0.0)
            details["directions"][direction] = {
                "threshold": fallback_threshold,
                "margin": 0.0,
                "trade_count": 0,
                "expectancy_r": None,
                "fallback": True,
                "disabled": False,
            }
        else:
            score, thr, margin, n_trades, expectancy = best
            disabled = score <= 0
            if disabled:
                thr, margin = DISABLED_THRESHOLD, 0.0
            chosen[direction] = (thr, margin)
            details["directions"][direction] = {
                "threshold": thr,
                "margin": margin,
                "trade_count": n_trades,
                "expectancy_r": round(expectancy, 4),
                "score_lcb_r": round(score, 4),
                "fallback": False,
                "disabled": disabled,
            }

    buy_thr, buy_margin = chosen["BUY"]
    sell_thr, sell_margin = chosen["SELL"]
    return float(buy_thr), float(sell_thr), float(max(buy_margin, sell_margin)), details


def uniqueness_weights(
    n: int,
    horizon_bars: int,
    y: np.ndarray | None = None,
    balanced_classes: bool = False,
) -> np.ndarray:
    """Weights inversely proportional to label-window overlap (uniqueness).

    Bar ``i``'s label spans ``[i, i+horizon)``; bars inside many other bars'
    windows are highly correlated duplicates in triple-barrier labelling, so
    each bar is weighted by ``1 / concurrency`` averaged over its window.
    Optionally multiplied by inverse class-frequency weights.
    """
    if n <= 0:
        return np.zeros(0, dtype=float)
    horizon = max(1, int(horizon_bars))
    # Concurrency profile via a difference array.
    diff = np.zeros(n + horizon + 1, dtype=float)
    ends = np.minimum(np.arange(n) + horizon, n)
    diff[:n] += 1.0
    np.add.at(diff, ends, -1.0)
    concurrency = np.cumsum(diff)[:n]
    concurrency[concurrency <= 0] = 1.0

    weights = np.zeros(n, dtype=float)
    csum = np.concatenate([[0.0], np.cumsum(1.0 / concurrency)])
    for i in range(n):
        end = min(i + horizon, n)
        weights[i] = (csum[end] - csum[i]) / max(1, end - i)

    # Normalize to mean 1 so effective sample size / regularization is stable.
    mean_w = float(np.mean(weights)) if n else 1.0
    if mean_w > 0:
        weights = weights / mean_w

    if balanced_classes and y is not None:
        classes, counts = np.unique(y, return_counts=True)
        class_weight = {
            int(cls): len(y) / (len(classes) * count) for cls, count in zip(classes, counts)
        }
        cw = np.array([class_weight[int(v)] for v in y], dtype=float)
        weights = weights * cw
        mean_w = float(np.mean(weights))
        if mean_w > 0:
            weights = weights / mean_w
    return weights
