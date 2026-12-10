"""
fxkit.costs -- the three costs that kill naive FX backtests.

    spread    : pay half the spread on entry AND half on exit (full spread round turn)
    slippage  : worse-than-quoted fills, worst around news and thin hours
    swap      : overnight financing, credited or debited at the 21:00 UTC roll
    commission: per-lot fee (ECN accounts); zero on pure-spread accounts

All models are deliberately simple and *explicit*: every number you feed in
appears in your PnL attribution, so you can answer "where did my edge go?".
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

__all__ = ["CostModel", "slippage_model", "swap_table", "LOT"]

LOT = 100_000  # units per standard lot

# Annualised-ish swap rates in *pips per night per lot* for a typical broker
# (negative = you pay).  Real brokers quote in account currency; the shape
# matters more than the level for the lesson.
SWAP_PIPS = {
    "EURUSD": (-0.85, -0.25),   # (long, short)
    "GBPUSD": (-0.95, -0.15),
    "USDJPY": (+0.35, -1.10),   # carry: long USDJPY is *credited*
    "AUDUSD": (-0.65, -0.45),
}
_WEDNESDAY_TRIPLE = 3.0  # most brokers charge 3x swap on Wednesday (T+2 settle)


def swap_table(pair: str = "EURUSD") -> tuple[float, float]:
    """(swap_long_pips_per_night, swap_short_pips_per_night)."""
    return SWAP_PIPS.get(pair, (-0.8, -0.4))


@dataclass
class CostModel:
    """
    Container for every cost assumption in a backtest.

    If ``spread_pips`` is None the engine uses the per-bar spread column,
    which is the honest choice: spread widens at night and around news.

    Parameters
    ----------
    spread_pips : float | None
        Fixed spread in pips, or None to use the data's own spread column.
    slippage_pips : float
        Extra adverse price, per side, on every fill.
    commission_per_lot : float
        Account-currency fee charged per lot per side (ECN). 0 on spread accounts.
    swap_long, swap_short : float | None
        Pips per night.  None -> look up ``swap_table(pair)``.
    slippage_model : callable | None
        fn(bars) -> Series of pip slippage; overrides the constant when given.
    """
    spread_pips: float | None = None
    slippage_pips: float = 0.15
    commission_per_lot: float = 0.0
    swap_long: float | None = None
    swap_short: float | None = None
    slippage_model: object = None

    # ---- resolved helpers -------------------------------------------------
    def swaps(self, pair: str) -> tuple[float, float]:
        sl, ss = swap_table(pair)
        return (sl if self.swap_long is None else self.swap_long,
                ss if self.swap_short is None else self.swap_short)

    def spread_series(self, bars: pd.DataFrame, pair: str) -> pd.Series:
        """Spread in price units per bar."""
        from .data import pip as _pip
        p = _pip(pair)
        if self.spread_pips is not None:
            return pd.Series(self.spread_pips * p, index=bars.index)
        if "spread" in bars.columns:
            return bars["spread"].astype(float)
        return pd.Series(0.8 * p, index=bars.index)

    def slippage_series(self, bars: pd.DataFrame, pair: str) -> pd.Series:
        from .data import pip as _pip
        p = _pip(pair)
        if callable(self.slippage_model):
            return self.slippage_model(bars) * p
        if self.slippage_model is not None:
            raise TypeError("slippage_model must be callable or None")
        # default: constant, plus a factor for the thin 21-01 UTC window
        base = pd.Series(self.slippage_pips, index=bars.index, dtype=float)
        thin = (bars.index.hour >= 21) | (bars.index.hour <= 1)
        return (self.slippage_pips + thin.astype(float) * self.slippage_pips) * p

    def describe(self, pair: str) -> str:
        sl, ss = self.swaps(pair)
        sp = "data" if self.spread_pips is None else f"{self.spread_pips:g}"
        return (f"spread={sp}p slip={self.slippage_pips:g}p "
                f"comm=${self.commission_per_lot:g}/lot swap=({sl:+.2f},{ss:+.2f})p")


def slippage_model(news_times: pd.DatetimeIndex | None = None,
                   base_pips: float = 0.15, news_pips: float = 1.5,
                   window_min: int = 15):
    """
    Build a callable slippage model that spikes around known event times.

    >>> model = slippage_model(pd.DatetimeIndex(["2023-03-10 13:30"], tz="UTC"))
    >>> cm = CostModel(slippage_model=model)
    """
    def fn(bars: pd.DataFrame) -> pd.Series:
        s = pd.Series(base_pips, index=bars.index, dtype=float)
        if news_times is not None and len(news_times):
            nb = pd.DatetimeIndex(news_times)
            if bars.index.tz is None:
                nb = nb.tz_localize(None)
            else:
                nb = nb.tz_convert(bars.index.tz)
            for t in nb:
                lo = t - pd.Timedelta(minutes=window_min)
                hi = t + pd.Timedelta(minutes=window_min)
                s.loc[(bars.index >= lo) & (bars.index <= hi)] = news_pips
        return s
    return fn
