"""Permutation ablation for fitted bundles: how much each feature matters.

Shuffling one column at a time on held-out data and measuring the log-loss
increase identifies noise features (near-zero or negative importance) that
can be dropped from the next feature-set version.
"""

from typing import Any

import numpy as np

from ai.training.calibration import align_proba


def _log_loss(y_true: np.ndarray, proba: np.ndarray, eps: float = 1e-12) -> float:
    clipped = np.clip(proba, eps, 1.0)
    return float(-np.mean(np.log(clipped[np.arange(len(y_true)), y_true])))


def permutation_ablation(
    model: Any,
    X: np.ndarray,
    y: np.ndarray,
    feature_names: list[str],
    n_repeats: int = 3,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Return per-feature mean log-loss increase when the column is shuffled."""
    rng = np.random.default_rng(seed)
    X = np.asarray(X, dtype=float)
    baseline = _log_loss(y, align_proba(model, X))
    results: list[dict[str, Any]] = []
    for col_idx, name in enumerate(feature_names):
        increases: list[float] = []
        for _ in range(n_repeats):
            shuffled = np.array(X, copy=True)
            shuffled[:, col_idx] = rng.permutation(shuffled[:, col_idx])
            increases.append(_log_loss(y, align_proba(model, shuffled)) - baseline)
        results.append(
            {
                "feature": name,
                "logloss_increase_mean": round(float(np.mean(increases)), 6),
                "logloss_increase_std": round(float(np.std(increases)), 6),
            }
        )
    results.sort(key=lambda r: r["logloss_increase_mean"], reverse=True)
    return results
