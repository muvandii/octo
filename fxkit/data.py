"""
fxkit.data -- synthetic-but-realistic FX bars, plus optional real-data loading.

Why synthetic data exists in this course
----------------------------------------
Free FX history has gaps, duplicated DST hours and mismatched conventions that
would waste a beginner's first week.  This module builds a *seeded* random walk
with FX-plausible micro-behaviour so that every learner gets byte-identical
numbers, the asserts in the notebooks are reproducible, and you can run the
whole course offline.  From Week 2 onward you may switch to real OANDA /
Dukascopy data (see ``load_csv``) without changing any downstream code.

The generator is honest about what it is: a toy.  Its *statistical* lesson is
that costs and look-ahead bugs dominate strategy PnL, not the price path.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

__all__ = [
    "PAIRS", "pip", "gen_ticks", "to_bars", "make_bars", "save_bars",
    "load_csv", "trading_mask", "pair_meta",
]

# pip size and typical spread (in price units) for the majors/some crosses
PAIRS: dict[str, dict] = {
    "EURUSD": dict(pip=0.0001, start=1.0850, spread_pips=0.8, digits=5),
    "GBPUSD": dict(pip=0.0001, start=1.2650, spread_pips=1.2, digits=5),
    "USDJPY": dict(pip=0.01, start=145.20, spread_pips=0.9, digits=3),
    "AUDUSD": dict(pip=0.0001, start=0.6600, spread_pips=1.1, digits=5),
}


def pair_meta(pair: str) -> dict:
    """Return pip size / start price / spread for a supported pair."""
    if pair not in PAIRS:
        raise KeyError(f"unsupported pair {pair!r}; choose from {sorted(PAIRS)}")
    return PAIRS[pair]


def pip(pair: str) -> float:
    """Pip size for ``pair`` (0.0001 for most, 0.01 for JPY quotes)."""
    return pair_meta(pair)["pip"]


# ----------------------------------------------------------------------------
# tick generator
# ----------------------------------------------------------------------------

def gen_ticks(pair: str = "EURUSD", start: str = "2023-01-02", days: int = 260,
              ticks_per_hour: int = 60, seed: int = 7, tz: str = "UTC",
              hour_vol_pips: float = 6.0,
              trend_pips_per_hour: float = 1.1) -> pd.DataFrame:
    """
    Generate a mid-price tick series with bid/ask.

    Model
    -----
    log-price follows a mean-reverting-per-regime random walk:
      * per-hour drift drawn from N(0, trend_pips)     -> slow trends
      * per-tick noise from N(0, sigma_tick)           -> microstructure
    Defaults give ~6 pips/hour (annualised ~9%), which is realistic for EURUSD.
      * weekend hours are dropped (FX closes Fri 22:00 -> Sun 21:00 UTC)
    spread fluctuates with a rough intraday U-shape and widens at night.

    Returns
    -------
    DataFrame with index=UTC DatetimeIndex and columns
        bid, ask, mid, spread, spread_pips
    """
    meta = pair_meta(pair)
    rng = np.random.default_rng(seed)

    n_hours = days * 24
    hours = pd.date_range(start=pd.Timestamp(start, tz=tz), periods=n_hours, freq="h")
    hours = hours[~((hours.day_of_week == 4) & (hours.hour >= 22))]
    hours = hours[~((hours.day_of_week == 5))]
    hours = hours[~((hours.day_of_week == 6) & (hours.hour < 21))]

    tph = int(ticks_per_hour)
    sub = pd.to_timedelta(np.arange(tph) * (3600 / tph), unit="s")
    raw = (hours.tz_convert("UTC").tz_localize(None).to_numpy()[:, None]
           + sub.to_numpy()[None, :]).ravel()
    idx = pd.DatetimeIndex(raw).tz_localize("UTC")

    n = len(idx)
    # convert an *hourly* volatility target into a per-tick log step
    sigma_tick = hour_vol_pips * meta["pip"] / meta["start"] / np.sqrt(tph)
    hour_drift = rng.normal(0.0, trend_pips_per_hour * meta["pip"] / meta["start"],
                            size=n_hours)
    # the drift is an hourly quantity -> spread it across the hour's ticks
    drift = np.repeat(hour_drift, tph)[:n] / tph

    steps = rng.normal(0.0, sigma_tick, size=n) + drift
    log_mid = np.log(meta["start"]) + np.cumsum(steps)
    mid = np.exp(log_mid)

    # intraday spread shape: tight at the London/NY overlap (13-16 UTC),
    # ~3x wider in the thin 22-02 UTC window
    hour_of_day = idx.hour.to_numpy()
    u = 1.0 - 0.50 * np.cos(2 * np.pi * (hour_of_day - 15) / 24.0)
    noise = rng.gamma(2.0, 0.5, size=n)
    # round to the broker's pipette grid: EURUSD dealers quote 0.1 pip, and a
    # spread of 0.7834 pips does not exist in the real world
    grid = meta["pip"] / 10.0                     # dealers quote 0.1 pip
    spread = meta["spread_pips"] * meta["pip"] * u * noise
    spread = np.round(spread / grid) * grid
    spread = np.clip(spread, 0.4 * meta["spread_pips"] * meta["pip"], None)

    half = spread / 2.0
    df = pd.DataFrame(
        {"bid": mid - half, "ask": mid + half, "mid": mid, "spread": spread,
         "spread_pips": spread / meta["pip"]},
        index=idx,
    )
    df.index.name = "time"
    return df


# ----------------------------------------------------------------------------
# tick -> bar aggregation (this is a Week-1 exercise in itself)
# ----------------------------------------------------------------------------

def to_bars(ticks: pd.DataFrame, rule: str = "1h", price: str = "mid") -> pd.DataFrame:
    """
    Aggregate ticks into OHLC bars using the *mid* for O/H/L/C and recording
    the average spread over the bar.  Bars with no ticks are dropped (that is
    correct for FX: no ticks means no market).

    Note the deliberate asymmetry: bars come from mid, while execution
    happens at bid/ask.  Keeping those separate is the single most common
    source of beginner backtest error.
    """
    m = ticks["mid"]
    g = m.resample(rule)
    out = pd.DataFrame({
        "open": g.first(),
        "high": g.max(),
        "low": g.min(),
        "close": g.last(),
        "ticks": g.count(),
    })
    out["spread"] = ticks["spread"].resample(rule).mean()
    out = out[out["ticks"] > 0]
    if price != "mid":
        raise ValueError("bars are always built from mid; execution uses bid/ask")
    return out


def make_bars(pair: str = "EURUSD", rule: str = "1h", days: int = 260,
              seed: int = 7, ticks_per_hour: int = 60) -> pd.DataFrame:
    """Convenience: ticks -> bars in one call, with a `spread_pips` column."""
    ticks = gen_ticks(pair, days=days, seed=seed, ticks_per_hour=ticks_per_hour)
    bars = to_bars(ticks, rule)
    bars["spread_pips"] = bars["spread"] / pip(pair)
    bars.index.name = "time"
    return bars


def save_bars(df: pd.DataFrame, path: str) -> str:
    """Write bars to CSV (index labelled `time`) and return the path."""
    out = df.copy()
    out.index.name = "time"
    out.to_csv(path, float_format="%.7g")
    return path


def load_csv(path: str, tz: str = "UTC") -> pd.DataFrame:
    """
    Load a bar CSV (yours, or exported from OANDA/Dukascopy/mplfinance).

    - parses the first column as a UTC timestamp
    - lowercases/sorts columns
    - tolerates `time`, `date`, `timestamp`, `datetime` as the time column
    """
    df = pd.read_csv(path)
    tcol = next((c for c in df.columns if c.lower() in
                 ("time", "date", "timestamp", "datetime", "gmt time")), None)
    if tcol is None:
        raise ValueError("no time column found")
    idx = pd.to_datetime(df[tcol], utc=True, errors="coerce")
    df = df.drop(columns=[tcol]).set_axis(idx, axis=0)
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    df = df[~df.index.isna()].sort_index()
    return df


# ----------------------------------------------------------------------------
# market calendar helper
# ----------------------------------------------------------------------------

def trading_mask(index: pd.DatetimeIndex) -> pd.Series:
    """True where the FX market is open (Sun 21:00 UTC .. Fri 22:00 UTC)."""
    idx = pd.DatetimeIndex(index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    else:
        idx = idx.tz_convert("UTC")
    dow, hh = idx.day_of_week, idx.hour
    open_ = ~(((dow == 4) & (hh >= 22)) | (dow == 5) | ((dow == 6) & (hh < 21)))
    return pd.Series(open_, index=index, name="is_open")
