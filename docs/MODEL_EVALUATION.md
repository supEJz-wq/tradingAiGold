# Model Evaluation (Phase 4)

Implemented in `ai/evaluation/metrics.py` (`evaluate_predictions`):

- **Classification Metrics:** Macro Precision, Macro Recall, Macro F1, and per-class Precision/Recall for `HOLD`, `BUY`, and `SELL`.
- **Calibration Metrics:** Multiclass Brier Score and `BUY` binary Brier Score.
- **Out-of-Sample Trading Proxy Metrics:** Trade count, trade frequency, win rate, net return (R-multiples), expectancy (R), profit factor, and maximum drawdown (R).
- **Test-Set Discipline:** The final 20% chronological test partition is evaluated once per training run and never used for hyperparameter selection or walk-forward tuning.

