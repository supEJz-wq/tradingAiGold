"""Purged walk-forward hyperparameter search scored by thresholded expectancy.

Random search (no Optuna dependency) over XGBoost hyperparameters. Each
candidate is scored across expanding walk-forward folds using the
lower-confidence-bound of thresholded expectancy in R — the same quantity
used for threshold sweeping — so search optimizes trading value rather
than HOLD-dominated F1.
"""

from typing import Any

import numpy as np
import pandas as pd

from ai.evaluation.metrics import evaluate_predictions
from ai.training.calibration import align_proba
from ai.training.splits import walk_forward_splits
from ai.training.trainer import build_estimator, fit_estimator, threshold_predictions


def sample_xgboost_params(rng: np.random.Generator) -> dict[str, Any]:
    return {
        "n_estimators": int(rng.integers(80, 401)),
        "max_depth": int(rng.integers(2, 7)),
        "learning_rate": float(np.exp(rng.uniform(np.log(0.01), np.log(0.15)))),
        "subsample": float(rng.uniform(0.6, 1.0)),
        "colsample_bytree": float(rng.uniform(0.5, 1.0)),
        "reg_lambda": float(np.exp(rng.uniform(np.log(0.1), np.log(20.0)))),
        "reg_alpha": float(np.exp(rng.uniform(np.log(0.01), np.log(5.0)))),
        "min_child_weight": float(np.exp(rng.uniform(np.log(0.5), np.log(20.0)))),
        "gamma": float(rng.uniform(0.0, 1.0)),
    }


def evaluate_params_walk_forward(
    labeled_df: pd.DataFrame,
    feature_names: list[str],
    hyperparameters: dict[str, Any],
    model_type: str = "xgboost",
    n_splits: int = 3,
    embargo_bars: int = 16,
    buy_threshold: float = 0.60,
    sell_threshold: float = 0.60,
) -> dict[str, Any]:
    """Score one parameter set by mean LCB thresholded expectancy across folds."""
    ordered = labeled_df.sort_values("open_time_utc").reset_index(drop=True)
    folds = walk_forward_splits(ordered, n_splits=n_splits, embargo_bars=embargo_bars)
    fold_results: list[dict[str, Any]] = []
    scores: list[float] = []

    for fold_idx, (train_df, val_df) in enumerate(folds):
        if train_df["label"].nunique() < 2:
            continue
        model = build_estimator(model_type, feature_names, hyperparameters)
        fit_estimator(
            model,
            train_df[feature_names].to_numpy(dtype=float),
            train_df["label"].to_numpy(dtype=int),
            model_type,
            embargo_bars,
        )
        proba = align_proba(model, val_df[feature_names].to_numpy(dtype=float))
        pred = threshold_predictions(proba, buy_threshold, sell_threshold)
        metrics = evaluate_predictions(val_df, val_df["label"].to_numpy(dtype=int), pred, proba)
        expectancy = float(metrics["expectancy_r"])
        n_trades = int(metrics["trade_count"])
        if n_trades >= 2 and "long_r" in val_df.columns:
            rets = np.array(
                [
                    val_df["long_r"].to_numpy(dtype=float)[i]
                    if p == 1
                    else val_df["short_r"].to_numpy(dtype=float)[i]
                    for i, p in enumerate(pred)
                    if p in (1, 2)
                ]
            )
            se = float(np.std(rets, ddof=1) / np.sqrt(len(rets))) if len(rets) > 1 else 0.0
            score = expectancy - se
        elif n_trades == 0:
            score = float("-inf")
        else:
            score = expectancy
        scores.append(score)
        fold_results.append(
            {
                "fold": fold_idx,
                "trade_count": n_trades,
                "expectancy_r": expectancy,
                "profit_factor": metrics["profit_factor"],
                "win_rate": metrics["win_rate"],
                "score_lcb_r": round(score, 4) if np.isfinite(score) else None,
            }
        )

    mean_score = float(np.mean(scores)) if scores else float("-inf")
    return {
        "hyperparameters": hyperparameters,
        "score_lcb_r_mean": round(mean_score, 4) if np.isfinite(mean_score) else None,
        "folds": fold_results,
    }


def run_hyperparameter_search(
    labeled_df: pd.DataFrame,
    feature_names: list[str],
    n_iter: int = 20,
    seed: int = 42,
    model_type: str = "xgboost",
    n_splits: int = 3,
    embargo_bars: int = 16,
) -> dict[str, Any]:
    """Random-search XGBoost hyperparameters; return the best-scoring set."""
    rng = np.random.default_rng(seed)
    history: list[dict[str, Any]] = []
    best: dict[str, Any] | None = None
    best_score = float("-inf")

    for iteration in range(n_iter):
        params = sample_xgboost_params(rng)
        result = evaluate_params_walk_forward(
            labeled_df=labeled_df,
            feature_names=feature_names,
            hyperparameters=params,
            model_type=model_type,
            n_splits=n_splits,
            embargo_bars=embargo_bars,
        )
        result["iteration"] = iteration
        history.append(result)
        score = result["score_lcb_r_mean"]
        if score is not None and float(score) > best_score:
            best_score = float(score)
            best = result

    return {
        "best": best,
        "best_score_lcb_r": best_score if best is not None else None,
        "history": history,
        "n_iter": n_iter,
        "seed": seed,
    }
