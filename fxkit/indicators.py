"""
fxkit.indicators -- causal (no look-ahead) technical indicators.

The whole point of this module in the course is the ``causal`` contract:
every function returns a series aligned to the input where value[t] depends
ONLY on inputs at or before t.  The first ``n-1`` values are NaN, never
back-filled.  Week 1 Day 6 asks you to re-implement two of these yourself and
prove causality with ``fxkit.selfcheck.no_lookahead``.

Reference implementation is intentionally readable, not fast.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

__all__ = [
    "SMA", "EMA", "RSI", "ATR", "stoch", "donchian", "bollinger", "macd",
    "returns", "lag", "pct_rank", "frac_diff_weights",
    "frac_diff",
]


def SMA(series: pd.Series, n: int = 20) -> pd.Series:
    """Simple moving average, causal, min_periods=n."""
    n = int(n)
    return series.rolling(n, min_periods=n).mean().rename(f"SMA{n}")


def EMA(series: pd.Series, n: int = 20) -> pd.Series:
    """Exponential moving average (adjust=False -> true recursive form)."""
    return series.ewm(span=n, adjust=False, min_periods=n).mean().rename(f"EMA{n}")


def RSI(series: pd.Series, n: int = 14) -> pd.Series:
    """
    Wilder's RSI in [0, 100].

    Uses Wilder smoothing (alpha = 1/n), not a simple rolling mean -- the two
    differ enough to change signals, so the self-check pins the convention.
    """
    delta = series.diff()
    up = delta.clip(lower=0.0)
    dn = (-delta).clip(lower=0.0)
    au = up.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    ad = dn.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    rs = au / ad.replace(0.0, np.nan)
    out = 100.0 - 100.0 / (1.0 + rs)
    out = out.where(ad != 0, 100.0)
    return out.rename(f"RSI{n}")


def true_range(bars: pd.DataFrame) -> pd.Series:
    """max(H-L, |H-C_prev|, |L-C_prev|); first bar uses H-L."""
    h, l, c = bars["high"], bars["low"], bars["close"]
    pc = c.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    tr.iloc[0] = float(h.iloc[0] - l.iloc[0])
    return tr


def ATR(bars: pd.DataFrame, n: int = 14) -> pd.Series:
    """Average true range with Wilder smoothing."""
    return true_range(bars).ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean().rename(f"ATR{n}")


def stoch(bars: pd.DataFrame, n: int = 14, d: int = 3) -> pd.DataFrame:
    """Stochastic oscillator %K and %D (0-100), causal rolling windows."""
    hh = bars["high"].rolling(n, min_periods=n).max()
    ll = bars["low"].rolling(n, min_periods=n).min()
    k = 100.0 * (bars["close"] - ll) / (hh - ll).replace(0.0, np.nan)
    out = pd.DataFrame({"K": k, "D": k.rolling(d, min_periods=d).mean()})
    return out


def donchian(bars: pd.DataFrame, n: int = 20, exclude_current: bool = True) -> pd.DataFrame:
    """
    Donchian channel.

    ``exclude_current=True`` shifts the window by one bar so that the breakout
    level known at bar t's *open* was formed by bars t-n..t-1.  Using the
    unshifted channel is the classic self-deceiving backtest.
    """
    h = bars["high"].rolling(n, min_periods=n).max()
    l = bars["low"].rolling(n, min_periods=n).min()
    if exclude_current:
        h, l = h.shift(1), l.shift(1)
    return pd.DataFrame({"upper": h, "lower": l, "mid": (h + l) / 2})


def bollinger(series: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    """Bollinger bands using the population-free sample std (ddof=0)."""
    m = series.rolling(n, min_periods=n).mean()
    s = series.rolling(n, min_periods=n).std(ddof=0)
    return pd.DataFrame({"mid": m, "upper": m + k * s, "lower": m - k * s,
                         "z": (series - m) / s.replace(0.0, np.nan)})


def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    """MACD line, signal line and histogram (adjust=False EMAs)."""
    f = series.ewm(span=fast, adjust=False, min_periods=fast).mean()
    s = series.ewm(span=slow, adjust=False, min_periods=slow).mean()
    macd_line = f - s
    sig = macd_line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": macd_line, "signal": sig, "hist": macd_line - sig})


def returns(series: pd.Series, n: int = 1, log: bool = True) -> pd.Series:
    """Causal n-bar log (or simple) return."""
    if log:
        return np.log(series / series.shift(n))
    return series.pct_change(n)


def lag(series: pd.Series, n: int = 1) -> pd.Series:
    """Explicit positive lag, to make intent obvious in a signal cell."""
    if n < 0:
        raise ValueError("use lag(series, n>=1); negative lag is look-ahead")
    return series.shift(n)


def pct_rank(series: pd.Series, n: int = 252) -> pd.Series:
    """Rolling percentile rank of the latest value within its own window."""
    return series.rolling(n, min_periods=n).apply(
        lambda w: (w <= w[-1]).mean(), raw=True)


# ----------------------------------------------------------------------------
# Chapter 7's "digital filters" angle: fractional differentiation
# ----------------------------------------------------------------------------

def frac_diff_weights(d: float, thres: float = 1e-3) -> np.ndarray:
    """
    Fixed-width window fractional differentiation weights (Lopez de Prado).

    Returns weights w[0..k] with w[0]=1 applied as sum(w[i] * x[t-i]).
    """
    w = [1.0]
    while True:
        k = len(w)
        w_k = -w[-1] * (d - k + 1) / k
        if abs(w_k) < thres:
            break
        w.append(w_k)
        if k > 10_000:
            break
    return np.array(w)


def frac_diff(series: pd.Series, d: float = 0.4, thres: float = 1e-3) -> pd.Series:
    """Apply fixed-width fractional differencing (causal by construction)."""
    w = frac_diff_weights(d, thres)
    k = len(w)
    out = pd.Series(np.nan, index=series.index, dtype=float)
    vals = series.to_numpy(dtype=float)
    for t in range(k - 1, len(vals)):
        out.iloc[t] = float(np.dot(w, vals[t - k + 1:t + 1][::-1]))
    return out.rename(f"fracdiff_{d:g}")
