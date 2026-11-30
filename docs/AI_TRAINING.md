# AI Training Methodology (Phase 4)

- **Labeling:** `ai/labeling/triple_barrier.py` (`BUY=1`, `SELL=2`, `HOLD=0`) using ATR-scaled SL/TP barriers over a fixed future `M15` horizon with spread cost included.
- **Ambiguous Intrabar Rule:** If both TP and SL are breached within the same future candle, the barrier evaluator conservatively resolves the outcome as `SL` first (never optimistic).
- **Splitting:** `ai/training/splits.py` uses strict chronological 60% / 20% / 20% splits with an embargo gap (`>= horizon_bars`) between adjacent splits, plus expanding-window walk-forward validation on `train + val` only.
- **Candidate Models:** `rule_based`, `logistic_regression` (imputed + standardized + balanced class weights), and `xgboost` (`multi:softprob`), each runnable on `M15_ONLY` or `MTF` (`M15+H1+H4+D1`).
- **Model Registry & Approval:** Artifacts are saved to `storage/models/<version>/model.joblib` via `joblib` and registered in `AIModels` with `ApprovalStatus = "PENDING_REVIEW"` and `IsActive = False`. Newly trained models are never auto-activated.

