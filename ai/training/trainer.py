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
from ai.training.calibration import (
    IsotonicCalibratedModel,
    fit_isotonic_calibration,
    sweep_thresholds,
    uniqueness_weights,
)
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


def threshold_predictions(
    proba: np.ndarray,
    buy_threshold: float = 0.60,
    sell_threshold: float = 0.60,
    prob_margin: float = 0.0,
) -> np.ndarray:
    """Map probabilities to labels using the same rule as inference/backtesting.

    Mirrors ``SignalPredictor`` and ``ModelBundleStrategy``: BUY only when
    ``P(BUY) >= buy_threshold``, ``P(BUY) > P(SELL)`` and
    ``P(BUY) - P(HOLD) >= prob_margin`` (SELL symmetric), otherwise HOLD.
    Plain argmax overstates trade counts vs. live execution.
    """
    pred = np.full(len(proba), LABEL_HOLD, dtype=int)
    p_hold = proba[:, LABEL_HOLD]
    p_buy = proba[:, LABEL_BUY]
    p_sell = proba[:, LABEL_SELL]
    pred[(p_buy >= buy_threshold) & (p_buy > p_sell) & ((p_buy - p_hold) >= prob_margin)] = (
        LABEL_BUY
    )
    pred[(p_sell >= sell_threshold) & (p_sell > p_buy) & ((p_sell - p_hold) >= prob_margin)] = (
        LABEL_SELL
    )
    return pred


def build_sample_weights(
    y: np.ndarray,
    model_type: str,
    horizon_bars: int,
) -> np.ndarray | None:
    """Uniqueness weights (+ inverse class frequency for XGBoost only).

    LogisticRegression already uses ``class_weight='balanced'`` internally,
    so it receives uniqueness weights only. Rule-based models ignore weights.
    """
    if model_type == "rule_based":
        return None
    return uniqueness_weights(
        n=len(y),
        horizon_bars=horizon_bars,
        y=y,
        balanced_classes=(model_type == "xgboost"),
    )


def fit_estimator(
    model: Any,
    X: np.ndarray,
    y: np.ndarray,
    model_type: str,
    horizon_bars: int,
) -> Any:
    """Fit an estimator with overlap-uniqueness sample weights when supported."""
    weights = build_sample_weights(y, model_type, horizon_bars)
    if weights is None:
        model.fit(X, y)
    elif hasattr(model, "named_steps"):
        model.fit(X, y, clf__sample_weight=weights)
    else:
        model.fit(X, y, sample_weight=weights)
    return model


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
                        reg_lambda=float(params.get("reg_lambda", 1.0)),
                        reg_alpha=float(params.get("reg_alpha", 0.0)),
                        min_child_weight=float(params.get("min_child_weight", 1.0)),
                        gamma=float(params.get("gamma", 0.0)),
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
    refit_on_all: bool = False
    buy_threshold: float = 0.60
    sell_threshold: float = 0.60
    prob_margin: float = 0.0
    calibrated: bool = False


def train_and_evaluate(
    labeled_df: pd.DataFrame,
    model_type: str = "xgboost",
    feature_scope: str = "MTF",
    embargo_bars: int = 16,
    hyperparameters: dict[str, Any] | None = None,
    refit_on_all: bool = False,
    calibrate: bool = True,
) -> TrainingOutcome:
    """Train a candidate model chronologically and evaluate on val, walk-forward, and test.

    The base model is fit on the train split with label-overlap uniqueness
    weights. When ``calibrate`` is set (XGBoost/Logistic only), per-class
    isotonic calibrators are fit on the held-out validation split, and
    buy/sell probability thresholds plus a probability margin are swept on
    that same validation split to maximize lower-confidence-bound expectancy
    in R. The test split is only ever scored with the resulting calibrated
    model and swept thresholds, so ``test_thresholded`` stays honest.

    With ``refit_on_all=True`` the split metrics above still describe the
    train-split model used for selection, but the returned (shipped) model is
    refit on 100% of ``labeled_df`` wrapped in the validation-fitted
    calibrators, so forward inference uses the freshest regimes. Such a
    model has no untouched evaluation set: only forward paper trading from
    the refit date onward is honest evidence for it.
    """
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
        fit_estimator(
            wf_model,
            wf_train[feature_names].to_numpy(dtype=float),
            wf_train["label"].to_numpy(dtype=int),
            model_type,
            embargo_bars,
        )
        wf_proba = _align_proba(wf_model, wf_val[feature_names].to_numpy(dtype=float))
        wf_pred = np.argmax(wf_proba, axis=1)
        wf_metrics = evaluate_predictions(
            wf_val, wf_val["label"].to_numpy(dtype=int), wf_pred, wf_proba
        )
        wf_f1s.append(wf_metrics["f1_macro"])

    base_model = build_estimator(model_type, feature_names, hyperparameters)
    fit_estimator(base_model, X_train, y_train, model_type, embargo_bars)

    # Isotonic calibration on the held-out validation split (never train).
    calibrators: dict[int, Any] = {}
    calibrated_model: Any = base_model
    is_calibrated = False
    if calibrate and model_type in ("xgboost", "logistic_regression"):
        calibrated_model = fit_isotonic_calibration(base_model, X_val, y_val)
        calibrators = dict(calibrated_model.calibrators)
        is_calibrated = bool(calibrators)
        if not is_calibrated:
            calibrated_model = base_model

    val_proba = _align_proba(calibrated_model, X_val)
    val_pred = np.argmax(val_proba, axis=1)
    val_metrics = evaluate_predictions(splits.val_df, y_val, val_pred, val_proba)

    # Sweep buy/sell thresholds + margin on validation expectancy (in R).
    buy_thr, sell_thr, prob_margin, thr_details = sweep_thresholds(
        val_proba, splits.val_df
    )

    # Untouched final test evaluation with calibrated model + swept thresholds.
    test_proba = _align_proba(calibrated_model, X_test)
    test_pred = np.argmax(test_proba, axis=1)
    test_metrics = evaluate_predictions(splits.test_df, y_test, test_pred, test_proba)

    # Inference-consistent metrics: SignalPredictor/ModelBundleStrategy trade
    # only above the swept probability thresholds, never on argmax.
    val_thr_pred = threshold_predictions(val_proba, buy_thr, sell_thr, prob_margin)
    val_thr_metrics = evaluate_predictions(splits.val_df, y_val, val_thr_pred, val_proba)
    test_thr_pred = threshold_predictions(test_proba, buy_thr, sell_thr, prob_margin)
    test_thr_metrics = evaluate_predictions(splits.test_df, y_test, test_thr_pred, test_proba)

    metrics = {
        "validation": val_metrics,
        "test": test_metrics,
        "validation_thresholded": val_thr_metrics,
        "test_thresholded": test_thr_metrics,
        "thresholded_buy": round(float(buy_thr), 4),
        "thresholded_sell": round(float(sell_thr), 4),
        "prob_margin": round(float(prob_margin), 4),
        "threshold_selection": thr_details,
        "calibrated": bool(is_calibrated),
        "calibrated_classes": sorted(int(c) for c in calibrators),
        "walk_forward_f1_mean": round(float(np.mean(wf_f1s)), 4) if wf_f1s else None,
        "walk_forward_folds": len(wf_f1s),
        "refit_on_all": bool(refit_on_all),
    }
    if is_calibrated:
        metrics["validation_thresholded_note"] = (
            "Validation probabilities/thresholds were used to fit calibration "
            "and sweep thresholds, so validation_thresholded is in-sample for "
            "those steps; test_thresholded remains untouched."
        )

    shipped_model: Any = calibrated_model
    if refit_on_all:
        refit_base = build_estimator(model_type, feature_names, hyperparameters)
        fit_estimator(
            refit_base,
            labeled_df[feature_names].to_numpy(dtype=float),
            labeled_df["label"].to_numpy(dtype=int),
            model_type,
            embargo_bars,
        )
        shipped_model = (
            IsotonicCalibratedModel(base_model=refit_base, calibrators=calibrators)
            if is_calibrated
            else refit_base
        )
        metrics["refit_rows"] = int(len(labeled_df))
        metrics["refit_note"] = (
            "Shipped model refit on train+val+test after selection, wrapped in "
            "the validation-fitted calibrators with swept thresholds; split "
            "metrics describe the pre-refit model."
        )

    return TrainingOutcome(
        model=shipped_model,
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
        refit_on_all=bool(refit_on_all),
        buy_threshold=float(buy_thr),
        sell_threshold=float(sell_thr),
        prob_margin=float(prob_margin),
        calibrated=bool(is_calibrated),
    )

