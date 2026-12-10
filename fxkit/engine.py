"""
fxkit.engine -- a small, honest, vectorised FX backtester.

Design contract (read this before you use it in Week 2+)
--------------------------------------------------------
1. DECIDE on bar t's close.  TRADE at bar t+1's open.  ``target`` is therefore
   shifted by one bar inside the engine, so any signal you compute with
   information up to and including bar t is executed no earlier than t+1.
2. BARS come from mid prices.  EXECUTION crosses the spread: a buy fills at
   ask, a sell at bid.  The engine charges half-spread + slippage per side.
3. POSITIONS persist across bars.  A target of 0 means flat.
4. PnL is computed in the QUOTE currency and converted to USD unless the
   quote *is* USD (JPY pairs are divided by the prevailing rate).
5. Swap is applied once per calendar day at the 21:00 UTC roll (3x on Wed).

Everything the engine charges is reported separately:
``spread_cost``, ``slippage_cost``, ``commission``, ``swap_cost``.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .costs import LOT, CostModel

__all__ = ["BacktestResult", "backtest", "buy_and_hold", "perf_stats",
           "drawdown", "extract_trades", "sweep", "walk_forward"]


@dataclass
class BacktestResult:
    bars: pd.DataFrame
    position: pd.Series          # lots held, indexed like bars
    pnl: pd.Series               # per-bar USD pnl (net of costs)
    equity: pd.Series
    costs: pd.DataFrame          # per-bar cost attribution
    trades: pd.DataFrame
    stats: dict
    meta: dict = field(default_factory=dict)

    @property
    def net_profit(self) -> float:
        return float(self.equity.iloc[-1] - self.equity.iloc[0])

    def summary(self) -> pd.Series:
        return pd.Series(self.stats)


# ----------------------------------------------------------------------------
# core
# ----------------------------------------------------------------------------

def _quote_is_usd(pair: str) -> bool:
    return pair.upper().endswith("USD")


def backtest(bars: pd.DataFrame, target: pd.Series, pair: str = "EURUSD",
             cost: CostModel | None = None, initial: float = 10_000.0,
             units_per_lot: float = LOT, shift: int = 1) -> BacktestResult:
    """
    Run a position-target backtest.

    Parameters
    ----------
    bars : DataFrame
        Must have open/high/low/close.  Optional ``spread`` column (price units).
    target : Series
        Desired position in LOTS, decided at each bar's close.  Values > 0 long,
        < 0 short, 0 flat.  Aligned to ``bars.index`` by reindex+ffill.
    pair : str
        Used for pip size and swap table.
    cost : CostModel
        All cost assumptions.  Defaults to a spread+slip model with no commission.
    initial : float
        Starting equity in USD.
    shift : int
        Execution delay in bars. 1 = next open (recommended). 0 = same bar open.
    """
    from .data import pip as _pip

    cost = cost or CostModel()
    p = _pip(pair)

    # keep the bar's own spread column: costs must use the spread that was
    # actually quoted on that bar, not a constant
    keep = [c for c in ("open", "high", "low", "close", "spread") if c in bars.columns]
    bars = bars[keep].copy()
    tgt = target.reindex(bars.index).astype(float).fillna(0.0)

    # --- position timeline -------------------------------------------------
    pos = tgt.shift(shift).fillna(0.0)          # held from open_t -> close_t
    pos_prev = pos.shift(1).fillna(0.0)         # held from close_{t-1} -> open_t
    dpos = pos.diff().fillna(pos)               # traded at open_t

    # --- price pnl ---------------------------------------------------------
    gap = bars["open"] - bars["close"].shift(1)
    gap.iloc[0] = 0.0
    intrabar = bars["close"] - bars["open"]
    price_move = pos_prev * gap + pos * intrabar
    pnl_quote = price_move * units_per_lot

    # --- costs -------------------------------------------------------------
    spread = cost.spread_series(bars, pair)
    slip = cost.slippage_series(bars, pair)
    half_spread_cost = dpos.abs() * (spread / 2.0) * units_per_lot
    slippage_cost = dpos.abs() * slip * units_per_lot
    commission = dpos.abs() * cost.commission_per_lot

    # --- swap --------------------------------------------------------------
    sl, ss = cost.swaps(pair)
    pv = pos.to_numpy(dtype=float)
    swap_pips = np.where(pv > 0, sl, np.where(pv < 0, ss, 0.0))
    swap_pips = np.where(pv == 0.0, 0.0, swap_pips)   # flat pays nothing
    # one charge per calendar day at the first bar at/after 21:00 UTC
    hours = bars.index.hour
    day = bars.index.normalize()
    rolled = pd.Series((hours >= 21), index=bars.index).groupby(day).transform(
        lambda s: s & ~s.shift(1, fill_value=False))
    mult = np.where(bars.index.day_of_week.to_numpy() == 2, 3.0, 1.0)  # Wed triple
    # sign matters: a short pays swap_short, and a positive swap is a credit.
    # Do NOT take abs() here -- that would charge every side the long rate.
    swap_cost = (pv * swap_pips * p * units_per_lot
                 * rolled.astype(float).to_numpy() * mult)

    # --- convert to USD ----------------------------------------------------
    if _quote_is_usd(pair):
        fx = 1.0
    elif pair.upper().endswith("JPY"):
        fx = 1.0 / bars["close"]          # pnl_jpy -> pnl_usd
    else:
        fx = 1.0
    to_usd = np.asarray(fx if np.isscalar(fx) else fx, dtype=float)

    pnl = pnl_quote * to_usd - half_spread_cost * to_usd - slippage_cost * to_usd \
        - commission - swap_cost * to_usd

    costs = pd.DataFrame({
        "spread": half_spread_cost * to_usd,
        "slippage": slippage_cost * to_usd,
        "commission": commission,
        "swap": swap_cost * to_usd,
    })
    equity = initial + pnl.cumsum()

    trades = extract_trades(pos, pnl, bars, initial)
    stats = perf_stats(equity, pnl, bars, trades, costs, initial)

    return BacktestResult(
        bars=bars, position=pos, pnl=pnl, equity=equity, costs=costs,
        trades=trades, stats=stats,
        meta={"pair": pair, "cost": cost.describe(pair), "initial": initial,
              "shift": shift, "bars": len(bars)},
    )


# ----------------------------------------------------------------------------
# trades + stats
# ----------------------------------------------------------------------------

def extract_trades(pos: pd.Series, pnl: pd.Series, bars: pd.DataFrame,
                   initial: float = 10_000.0) -> pd.DataFrame:
    """
    Group contiguous same-sign positions into trades.

    A trade's PnL is the sum of per-bar net pnl while the position was open,
    including the exit bar's costs.  Partial scale-outs therefore appear as
    separate trades only when the sign actually flips to flat.
    """
    sign = np.sign(pos.fillna(0.0)).astype(int)
    block = (sign != sign.shift()).cumsum()
    rows = []
    for b, s in sign.groupby(block):
        if s.iloc[0] == 0:
            continue
        idx = s.index
        rows.append({
            "side": "long" if s.iloc[0] > 0 else "short",
            "entry": idx[0],
            "exit": idx[-1],
            "bars": len(idx),
            "max_lots": float(pos.loc[idx].abs().max()),
            "pnl": float(pnl.loc[idx].sum()),
        })
    df = pd.DataFrame(rows)
    if len(df):
        df["return_pct"] = df["pnl"] / initial * 100.0  # vs starting equity
    return df


def drawdown(equity: pd.Series) -> pd.Series:
    """Peak-to-trough drawdown as a negative percentage series."""
    peak = equity.cummax()
    return (equity / peak - 1.0) * 100.0


def perf_stats(equity: pd.Series, pnl: pd.Series, bars: pd.DataFrame,
               trades: pd.DataFrame, costs: pd.DataFrame,
               initial: float) -> dict:
    """The metric set this course grades on.  All return values are floats."""
    n = len(equity)
    total = float(equity.iloc[-1] - initial)
    ret_pct = total / initial * 100.0
    dd = drawdown(equity)
    max_dd = float(dd.min()) if n else 0.0

    daily = pnl.resample("1D").sum()
    daily = daily[daily != 0]
    if len(daily) > 2 and daily.std(ddof=1) > 0:
        sharpe = float(daily.mean() / daily.std(ddof=1) * np.sqrt(252))
    else:
        sharpe = 0.0

    wins = trades[trades["pnl"] > 0] if len(trades) else trades
    losses = trades[trades["pnl"] < 0] if len(trades) else trades
    gross_win = float(wins["pnl"].sum()) if len(wins) else 0.0
    gross_loss = float(-losses["pnl"].sum()) if len(losses) else 0.0
    pf = gross_win / gross_loss if gross_loss > 0 else float("inf") if gross_win else 0.0

    hours = max((bars.index[-1] - bars.index[0]).total_seconds() / 3600.0, 1.0)

    return {
        "bars": float(n),
        "net_profit": total,
        "return_pct": ret_pct,
        "max_dd_pct": max_dd,
        "n_trades": float(len(trades)),
        "win_rate": float(len(wins) / len(trades) * 100) if len(trades) else 0.0,
        "profit_factor": float(pf),
        "avg_trade": float(trades["pnl"].mean()) if len(trades) else 0.0,
        "sharpe": sharpe,
        "cost_spread": float(costs["spread"].sum()),
        "cost_slippage": float(costs["slippage"].sum()),
        "cost_commission": float(costs["commission"].sum()),
        "cost_swap": float(costs["swap"].sum()),
        "cost_total": float(costs.sum().sum()),
        "gross_profit": total + float(costs.sum().sum()),
        "years": hours / (24 * 365.0),
    }


def buy_and_hold(bars: pd.DataFrame, pair: str = "EURUSD",
                 lots: float = 1.0) -> pd.Series:
    """Benchmark equity for a constant long, with one round of spread cost."""
    from .data import pip as _pip
    p = _pip(pair)
    move = (bars["close"] - bars["close"].iloc[0]) * lots * LOT
    spread = bars["spread"] if "spread" in bars.columns else p
    cost = float(spread.iloc[0]) * lots * LOT
    return move - cost


# ----------------------------------------------------------------------------
# research helpers (Week 4)
# ----------------------------------------------------------------------------

def sweep(bars: pd.DataFrame, strategy_fn, grid: dict, pair: str,
          cost: CostModel | None = None, initial: float = 10_000.0) -> pd.DataFrame:
    """
    Grid-search a strategy.

    ``strategy_fn(bars, **params) -> target Series``.  Returns one row per
    parameter combination with the headline metrics, which is exactly what
    Week 4's parameter-sweep notebook plots as a heatmap.
    """
    from itertools import product

    keys = list(grid)
    rows = []
    for combo in product(*[grid[k] for k in keys]):
        params = dict(zip(keys, combo))
        tgt = strategy_fn(bars, **params)
        res = backtest(bars, tgt, pair=pair, cost=cost, initial=initial)
        row = dict(params)
        row.update({k: res.stats[k] for k in
                    ("return_pct", "max_dd_pct", "n_trades", "win_rate",
                     "profit_factor", "sharpe", "cost_total")})
        rows.append(row)
    return pd.DataFrame(rows)


def walk_forward(bars: pd.DataFrame, strategy_fn, grid: dict, pair: str,
                 n_splits: int = 4, oos_frac: float = 0.3,
                 cost: CostModel | None = None,
                 objective: str = "profit_factor",
                 initial: float = 10_000.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Anchored walk-forward: optimise on IS, score on the next OOS window.

    Returns (folds, oos_stitched) where ``folds`` has one row per fold with the
    chosen params and IS/OOS metrics.  This is the honest alternative to a
    single in-sample grid search, and is graded in Week 4.
    """
    n = len(bars)
    fold_edges = np.linspace(int(n * (1 - oos_frac)), n, n_splits + 1).astype(int)
    rows, oos_parts = [], []
    for k in range(n_splits):
        test_start, test_end = fold_edges[k], fold_edges[k + 1]
        train = bars.iloc[:test_start]
        test = bars.iloc[test_start:test_end]
        if len(train) < 200 or len(test) < 50:
            continue
        is_grid = sweep(train, strategy_fn, grid, pair, cost, initial)
        best = is_grid.sort_values(objective, ascending=False).iloc[0]
        # cast back to plain python types: numpy ints break rolling(min_periods=)
        params = {c: (int(best[c]) if float(best[c]).is_integer() else float(best[c]))
                  for c in grid}
        # carry the optimised params into OOS (no refit)
        tgt = strategy_fn(test, **params)
        res = backtest(test, tgt, pair=pair, cost=cost, initial=initial)
        rows.append({**params, "fold": k,
                     "is_pf": float(best["profit_factor"]),
                     "is_ret": float(best["return_pct"]),
                     "oos_pf": res.stats["profit_factor"],
                     "oos_ret": res.stats["return_pct"],
                     "oos_dd": res.stats["max_dd_pct"],
                     "oos_trades": res.stats["n_trades"]})
        oos_parts.append(res.pnl)
    folds = pd.DataFrame(rows)
    stitched = pd.concat(oos_parts) if oos_parts else pd.Series(dtype=float)
    return folds, stitched
