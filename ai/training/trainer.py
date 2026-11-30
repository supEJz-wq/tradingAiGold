from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from ai.evaluation.metrics import evaluate_predictions
from ai.features.pipeline import FEATURE_COLUMNS, FEATURE_SET_VERSION
from ai.labeling.triple_barrier import LABEL_BUY, LABEL_HOLD, LABEL_SELL
from ai.training.splits import chronological_split, walk_forward_splits

M15_ONLY_COLUMNS: list[str] = [
    c
    for c in FEATURE_COLUMNS
    if not c.startswith(("h1_", "h4_", "d1_", "dist_to_prev_d1_", "mtf_"))
]


class RuleBasedBaselineModel:
    """Simple interpretable EMA + RSI baseline model."""

    def __init__(self, feature_names: list[str]) -> None:
        self.feature_names = feature_names
        self.ema_idx = feature_names.index("ema_9_21_diff_atr")
        self.rsi_idx = feature_names.index("rsi_14")

    def fit(self, X: np.ndarray, y: np.ndarray) -> "RuleBasedBaselineModel":
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        n = len(X)
        proba = np.zeros((n, 3), dtype=float)
        ema_diff = np.nan_to_num(X[:, self.ema_idx], nan=0.0)
        rsi = np.nan_to_num(X[:, self.rsi_idx], nan=50.0)

        buy_mask = (ema_diff > 0.1) & (rsi > 50.0) & (rsi < 70.0)
        sell_mask = (ema_diff < -0.1) & (rsi < 50.0) & (rsi > 30.0)
        hold_mask = ~(buy_mask | sell_mask)

        proba[hold_mask, LABEL_HOLD] = 0.70
        proba[hold_mask, LABEL_BUY] = 0.15
        proba[hold_mask, LABEL_SELL] = 0.15

        proba[buy_mask, LABEL_BUY] = 0.65
        proba[buy_mask, LABEL_HOLD] = 0.25
        proba[buy_mask, LABEL_SELL] = 0.10

        proba[sell_mask, LABEL_SELL] = 0.65
        proba[sell_mask, LABEL_HOLD] = 0.25
        proba[sell_mask, LABEL_BUY] = 0.10
        return proba

    def predict(self, X: np.ndarray) -> np.ndarray:
        return np.argmax(self.predict_proba(X), axis=1)


def _align_proba(model: Any, X: np.ndarray) -> np.ndarray:
    """Ensure predicted probability columns always map to [HOLD=0, BUY=1, SELL=2]."""
    raw_proba = model.predict_proba(X)
    if hasattr(model, "classes_"):
        classes = list(model.classes_)
    elif hasattr(model, "named_steps") and "clf" in model.named_steps:
        classes = list(model.named_steps["clf"].classes_)
    else:
        return raw_proba

    if classes == [0, 1, 2]:
        return raw_proba

    aligned = np.zeros((len(X), 3), dtype=float)
    for col_idx, cls_val in enumerate(classes):
        if int(cls_val) in (0, 1, 2):
            aligned[:, int(cls_val)] = raw_proba[:, col_idx]
    row_sums = aligned.sum(axis=1, keepdims=True)
    row_sums[row_sums == 0.0] = 1.0
    return aligned / row_sums


def build_estimator(
    model_type: str,
    feature_names: list[str],
    hyperparameters: dict[str, Any] | None = None,
) -> Any:
    params = hyperparameters or {}
    if model_type == "rule_based":
        return RuleBasedBaselineModel(feature_names)
    if model_type == "logistic_regression":
        return Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                (
                    "clf",
                    LogisticRegression(
                        C=float(params.get("C", 1.0)),
                        max_iter=int(params.get("max_iter", 1000)),
                        class_weight="balanced",
                        random_state=42,
                    ),
                ),
            ]
        )
    if model_type == "xgboost":
        return Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "clf",
                    XGBClassifier(
                        n_estimators=int(params.get("n_estimators", 120)),
                        max_depth=int(params.get("max_depth", 4)),
                        learning_rate=float(params.get("learning_rate", 0.05)),
                        subsample=float(params.get("subsample", 0.8)),
                        colsample_bytree=float(params.get("colsample_bytree", 0.8)),
                        objective="multi:softprob",
                        num_class=3,
                        eval_metric="mlogloss",
                        random_state=42,
                        n_jobs=2,
                    ),
                ),
            ]
        )
    raise ValueError(f"Unsupported model_type: {model_type}")


def get_feature_columns(feature_scope: str) -> list[str]:
    if feature_scope == "M15_ONLY":
        return list(M15_ONLY_COLUMNS)
    if feature_scope == "MTF":
        return list(FEATURE_COLUMNS)
    raise ValueError(f"Unsupported feature_scope: {feature_scope}")


@dataclass
class TrainingOutcome:
    model: Any
    feature_names: list[str]
    feature_set_version: str
    model_type: str
    feature_scope: str
    hyperparameters: dict[str, Any]
    train_start_utc: Any
    train_end_utc: Any
    val_start_utc: Any
    val_end_utc: Any
    test_start_utc: Any
    test_end_utc: Any
    metrics: dict[str, Any]


def train_and_evaluate(
    labeled_df: pd.DataFrame,
    model_type: str = "xgboost",
    feature_scope: str = "MTF",
    embargo_bars: int = 16,
    hyperparameters: dict[str, Any] | None = None,
) -> TrainingOutcome:
    """Train a candidate model chronologically and evaluate on val, walk-forward, and test."""
    feature_names = get_feature_columns(feature_scope)
    splits = chronological_split(labeled_df, embargo_bars=embargo_bars)

    X_train = splits.train_df[feature_names].to_numpy(dtype=float)
    y_train = splits.train_df["label"].to_numpy(dtype=int)

    X_val = splits.val_df[feature_names].to_numpy(dtype=float)
    y_val = splits.val_df["label"].to_numpy(dtype=int)

    X_test = splits.test_df[feature_names].to_numpy(dtype=float)
    y_test = splits.test_df["label"].to_numpy(dtype=int)

    # Walk-forward evaluation on train+val only (never touching final test set)
    train_val_df = pd.concat([splits.train_df, splits.val_df], ignore_index=True)
    wf_folds = walk_forward_splits(train_val_df, n_splits=3, embargo_bars=embargo_bars)
    wf_f1s: list[float] = []
    for wf_train, wf_val in wf_folds:
        if wf_train["label"].nunique() < 2 and model_type != "rule_based":
            continue
        wf_model = build_estimator(model_type, feature_names, hyperparameters)
        wf_model.fit(
            wf_train[feature_names].to_numpy(dtype=float),
            wf_train["label"].to_numpy(dtype=int),
        )
        wf_proba = _align_proba(wf_model, wf_val[feature_names].to_numpy(dtype=float))
        wf_pred = np.argmax(wf_proba, axis=1)
        wf_metrics = evaluate_predictions(
            wf_val, wf_val["label"].to_numpy(dtype=int), wf_pred, wf_proba
        )
        wf_f1s.append(wf_metrics["f1_macro"])

    model = build_estimator(model_type, feature_names, hyperparameters)
    model.fit(X_train, y_train)

    val_proba = _align_proba(model, X_val)
    val_pred = np.argmax(val_proba, axis=1)
    val_metrics = evaluate_predictions(splits.val_df, y_val, val_pred, val_proba)

    # Untouched final test evaluation
    test_proba = _align_proba(model, X_test)
    test_pred = np.argmax(test_proba, axis=1)
    test_metrics = evaluate_predictions(splits.test_df, y_test, test_pred, test_proba)

    metrics = {
        "validation": val_metrics,
        "test": test_metrics,
        "walk_forward_f1_mean": round(float(np.mean(wf_f1s)), 4) if wf_f1s else None,
        "walk_forward_folds": len(wf_f1s),
    }

    return TrainingOutcome(
        model=model,
        feature_names=feature_names,
        feature_set_version=FEATURE_SET_VERSION,
        model_type=model_type,
        feature_scope=feature_scope,
        hyperparameters=hyperparameters or {},
        train_start_utc=pd.Timestamp(splits.train_df["open_time_utc"].iloc[0]).to_pydatetime(),
        train_end_utc=pd.Timestamp(splits.train_df["open_time_utc"].iloc[-1]).to_pydatetime(),
        val_start_utc=pd.Timestamp(splits.val_df["open_time_utc"].iloc[0]).to_pydatetime(),
        val_end_utc=pd.Timestamp(splits.val_df["open_time_utc"].iloc[-1]).to_pydatetime(),
        test_start_utc=pd.Timestamp(splits.test_df["open_time_utc"].iloc[0]).to_pydatetime(),
        test_end_utc=pd.Timestamp(splits.test_df["open_time_utc"].iloc[-1]).to_pydatetime(),
        metrics=metrics,
    )

