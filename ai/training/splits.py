from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class ChronologicalSplits:
    train_df: pd.DataFrame
    val_df: pd.DataFrame
    test_df: pd.DataFrame


def chronological_split(
    df: pd.DataFrame,
    train_frac: float = 0.60,
    val_frac: float = 0.20,
    embargo_bars: int = 16,
) -> ChronologicalSplits:
    """Split a time-sorted DataFrame chronologically with embargo gaps."""
    ordered = df.sort_values("open_time_utc").reset_index(drop=True)
    n = len(ordered)
    if n < (embargo_bars * 2 + 30):
        raise ValueError(
            f"Insufficient rows ({n}) for chronological split with embargo={embargo_bars}."
        )

    train_end = int(n * train_frac)
    val_start = train_end + embargo_bars
    val_end = val_start + int(n * val_frac)
    test_start = val_end + embargo_bars

    if test_start >= n:
        raise ValueError("Dataset too small after applying embargo gaps between splits.")

    return ChronologicalSplits(
        train_df=ordered.iloc[:train_end].copy(),
        val_df=ordered.iloc[val_start:val_end].copy(),
        test_df=ordered.iloc[test_start:].copy(),
    )


def walk_forward_splits(
    df: pd.DataFrame,
    n_splits: int = 3,
    embargo_bars: int = 16,
) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
    """Generate expanding-window walk-forward (train, val) folds with embargo gaps."""
    ordered = df.sort_values("open_time_utc").reset_index(drop=True)
    n = len(ordered)
    fold_size = n // (n_splits + 1)
    if fold_size <= embargo_bars + 5:
        return []

    folds: list[tuple[pd.DataFrame, pd.DataFrame]] = []
    for k in range(1, n_splits + 1):
        train_end = fold_size * k
        val_start = train_end + embargo_bars
        val_end = min(val_start + fold_size, n)
        if val_start < val_end:
            folds.append((ordered.iloc[:train_end].copy(), ordered.iloc[val_start:val_end].copy()))
    return folds

