from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, f1_score, precision_score, recall_score

from ai.labeling.triple_barrier import LABEL_BUY, LABEL_HOLD, LABEL_SELL


def evaluate_predictions(
    df: pd.DataFrame,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_proba: np.ndarray,
) -> dict[str, Any]:
    """Compute classification, probability calibration, and trading proxy metrics."""
    labels = [LABEL_HOLD, LABEL_BUY, LABEL_SELL]
    precision_fn: Any = precision_score
    recall_fn: Any = recall_score
    f1_fn: Any = f1_score

    precision_macro = float(
        precision_fn(y_true, y_pred, labels=labels, average="macro", zero_division=0)
    )
    recall_macro = float(
        recall_fn(y_true, y_pred, labels=labels, average="macro", zero_division=0)
    )
    f1_macro = float(f1_fn(y_true, y_pred, labels=labels, average="macro", zero_division=0))

    per_class: dict[str, dict[str, float]] = {}
    p_per = np.asarray(
        precision_fn(y_true, y_pred, labels=labels, average=None, zero_division=0),
        dtype=float,
    )
    r_per = np.asarray(
        recall_fn(y_true, y_pred, labels=labels, average=None, zero_division=0),
        dtype=float,
    )
    for idx, name in enumerate(("HOLD", "BUY", "SELL")):
        per_class[name] = {
            "precision": round(float(p_per[idx]), 4),
            "recall": round(float(r_per[idx]), 4),
        }

    # Multiclass Brier score (mean squared error of one-hot probabilities)
    one_hot = np.eye(3)[y_true.astype(int)]
    multiclass_brier = float(np.mean(np.sum((y_proba - one_hot) ** 2, axis=1)))

    # Binary Brier for BUY class as calibration indicator
    buy_brier = float(brier_score_loss((y_true == LABEL_BUY).astype(int), y_proba[:, LABEL_BUY]))

    # Trading proxy metrics from realized R-multiples
    long_r = df["long_r"].to_numpy(dtype=float) if "long_r" in df.columns else np.zeros(len(df))
    short_r = df["short_r"].to_numpy(dtype=float) if "short_r" in df.columns else np.zeros(len(df))

    trade_returns: list[float] = []
    for i, sig in enumerate(y_pred):
        if sig == LABEL_BUY:
            trade_returns.append(float(long_r[i]))
        elif sig == LABEL_SELL:
            trade_returns.append(float(short_r[i]))

    trade_count = len(trade_returns)
    if trade_count > 0:
        arr = np.array(trade_returns, dtype=float)
        net_return_r = float(np.sum(arr))
        expectancy_r = float(np.mean(arr))
        wins = arr[arr > 0]
        losses = arr[arr < 0]
        win_rate = float(len(wins) / trade_count)
        gross_profit = float(np.sum(wins))
        gross_loss = float(np.abs(np.sum(losses)))
        profit_factor = float(gross_profit / gross_loss) if gross_loss > 0 else float(gross_profit)

        equity = np.cumsum(arr)
        peaks = np.maximum.accumulate(np.insert(equity, 0, 0.0))[1:]
        drawdowns = peaks - equity
        max_drawdown_r = float(np.max(drawdowns)) if len(drawdowns) > 0 else 0.0
    else:
        net_return_r = 0.0
        expectancy_r = 0.0
        win_rate = 0.0
        profit_factor = 0.0
        max_drawdown_r = 0.0

    return {
        "sample_count": len(y_true),
        "precision_macro": round(precision_macro, 4),
        "recall_macro": round(recall_macro, 4),
        "f1_macro": round(f1_macro, 4),
        "per_class": per_class,
        "brier_multiclass": round(multiclass_brier, 4),
        "brier_buy": round(buy_brier, 4),
        "trade_count": int(trade_count),
        "trade_frequency": round(trade_count / max(1, len(y_true)), 4),
        "win_rate": round(win_rate, 4),
        "net_return_r": round(net_return_r, 4),
        "expectancy_r": round(expectancy_r, 4),
        "profit_factor": round(profit_factor, 4),
        "max_drawdown_r": round(max_drawdown_r, 4),
    }
