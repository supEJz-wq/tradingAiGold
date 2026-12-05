import numpy as np
import pandas as pd


def add_technical_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Compute causal technical indicators and candlestick features on an OHLCV DataFrame."""
    out = df.copy()
    out = out.sort_values("open_time_utc").reset_index(drop=True)

    close = out["close"].astype(float)
    high = out["high"].astype(float)
    low = out["low"].astype(float)
    open_p = out["open"].astype(float)

    # Exponential Moving Averages
    out["ema_9"] = close.ewm(span=9, adjust=False, min_periods=9).mean()
    out["ema_21"] = close.ewm(span=21, adjust=False, min_periods=21).mean()
    out["ema_50"] = close.ewm(span=50, adjust=False, min_periods=50).mean()

    # Wilder RSI 14
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / 14.0, adjust=False, min_periods=14).mean()
    avg_loss = loss.ewm(alpha=1.0 / 14.0, adjust=False, min_periods=14).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out["rsi_14"] = 100.0 - (100.0 / (1.0 + rs))
    out.loc[(avg_loss == 0.0) & (avg_gain > 0.0), "rsi_14"] = 100.0
    out.loc[(avg_loss == 0.0) & (avg_gain == 0.0), "rsi_14"] = 50.0

    # Wilder ATR 14
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["atr_14"] = tr.ewm(alpha=1.0 / 14.0, adjust=False, min_periods=14).mean()
    out["atr_pct"] = out["atr_14"] / close.replace(0.0, np.nan)

    # EMA spreads normalized by ATR
    safe_atr = out["atr_14"].replace(0.0, np.nan)
    out["ema_9_21_diff_atr"] = (out["ema_9"] - out["ema_21"]) / safe_atr
    out["ema_21_50_diff_atr"] = (out["ema_21"] - out["ema_50"]) / safe_atr

    # Momentum & Rate of Change
    out["roc_5"] = close.pct_change(periods=5)
    out["roc_14"] = close.pct_change(periods=14)
    out["momentum_5"] = close - close.shift(5)
    out["momentum_14"] = close - close.shift(14)

    # Rolling volatility & volatility ratio
    returns = close.pct_change()
    out["rolling_vol_20"] = returns.rolling(window=20, min_periods=20).std()
    atr_ma_50 = pd.Series(
        out["atr_14"].rolling(window=50, min_periods=20).mean(), index=out.index
    )
    out["volatility_ratio"] = out["atr_14"] / atr_ma_50.replace(0.0, np.nan)

    # Candlestick ratios
    bar_range = (high - low).replace(0.0, np.nan)
    body = (close - open_p).abs()
    upper_wick = high - np.maximum(open_p, close)
    lower_wick = np.minimum(open_p, close) - low

    out["body_ratio"] = (body / bar_range).fillna(0.0)
    out["upper_wick_ratio"] = (upper_wick / bar_range).fillna(0.0)
    out["lower_wick_ratio"] = (lower_wick / bar_range).fillna(0.0)
    out["candle_direction"] = np.sign(close - open_p).astype(int)

    # Trend direction from EMA alignment
    bull = (out["ema_9"] > out["ema_21"]) & (out["ema_21"] > out["ema_50"])
    bear = (out["ema_9"] < out["ema_21"]) & (out["ema_21"] < out["ema_50"])
    out["trend_dir"] = np.where(bull, 1, np.where(bear, -1, 0))

    return out

