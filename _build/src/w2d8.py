# @title: W2D8 — Anatomy of an Honest Backtest
# @week: W2
# @day: 8
# @minutes: 165
# @preread: Ch. 11 "Trading app architecture" + "Backtesting – speeding up the research" (~30 min)
# @slug: w2d8_backtest_engine_anatomy

# %% [markdown]
# ## Why this matters
#
# A backtest is not a prediction. It is an **accounting exercise**: given a
# position timeline and a price series, what did the account do? Every honest
# backtester is the same six lines of arithmetic. Every dishonest one hides a
# decision inside those six lines.
#
# Krishtop's Chapter 11 separates the app into a data component, an aggregation
# component, a **trading logic** component and an **order execution** component,
# and insists on the separation because it forces you to say *when* a decision is
# made versus *when* it is filled. That is the whole ballgame.
#
# **Today you write the engine yourself**, in six functions, and prove each one
# against `fxkit.engine` — a reference implementation you are not allowed to
# trust until your own agrees with it to the cent.

# %% [markdown]
# ### Session map (165 min)
#
# | Min | Block |
# |----:|-------|
# | 0–30 | Pre-read: Ch. 11, architecture + backtesting sections |
# | 30–60 | Exercise 1–2: `positions_from_target`, `pnl_from_positions` |
# | 60–100 | Exercise 3–4: `equity_curve`, `extract_trades` |
# | 100–140 | Exercise 5–6: `max_drawdown`, `sharpe` (annualised, honest) |
# | 140–165 | Reconcile with the reference engine + gate |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
# One year of EURUSD 1h bars. From today on we work on a year, not 60 days,
# because Sharpe and drawdown are meaningless on a quarter.
bars = fxd.make_bars("EURUSD", "1h", days=260)
PIP = fxd.pip("EURUSD")
print(f"{len(bars)} bars | {bars.index[0].date()} -> {bars.index[-1].date()}")

# a reference signal we will use all day: 10/40 SMA crossover, 0.1 lot
fast, slow = ta.SMA(bars["close"], 10), ta.SMA(bars["close"], 40)
TARGET = (((fast > slow).astype(float) - (fast < slow).astype(float))
          .fillna(0.0) * 0.1)
TARGET.name = "target_lots"
TARGET.value_counts()

# %% [markdown]
# ---
# ## Concept — the decision/execution contract
#
# ```
# bar t-1 close        bar t open               bar t close
#      |                    |                        |
#      decide target[t-1]   FILL at open[t]          mark to market at close[t]
#      (uses data <= t-1)   (pays spread+slip)      (position held all bar)
# ```
#
# In code that is **one `shift`**:
#
# ```python
# held = target.shift(1)      # position held from open[t] to close[t]
# traded = held.diff()        # lots bought/sold at open[t]
# ```
#
# Get the shift wrong and you will produce a strategy that trades on the close
# it just observed. It will look extraordinary. It is also the single most common
# difference between a backtest and a live account.

# %% [markdown]
# ## Exercise 1 — `positions_from_target()`
#
# **Spec.** Given `target` (lots decided at each bar's close) return a DataFrame
# indexed like `target` with:
#
# * `target` — the decision series, NaN→0
# * `held` — `target.shift(1)`, i.e. the position held during that bar
# * `traded` — `held.diff()`, the lots bought (positive) / sold (negative) at
#   that bar's **open**
#
# **Self-check verifies:** `held[t] == target[t-1]` for every `t>0`;
# `held[0] == 0`; `traded.sum()` is the position change net of the final
# liquidation; a target that jumps 0→1 at bar 100 produces `traded[101]==1`.

# %% [exercise] positions_from_target
# TODO: implement positions_from_target(target) -> DataFrame[target, held, traded]
def positions_from_target(target: pd.Series) -> pd.DataFrame:
    """Turn a decision series into a position timeline (one-bar execution lag)."""
    raise NotImplementedError("implement positions_from_target")
# ---SOLUTION---
def positions_from_target(target: pd.Series) -> pd.DataFrame:
    """Turn a decision series into a position timeline (one-bar execution lag)."""
    t = target.astype(float).fillna(0.0)
    held = t.shift(1).fillna(0.0)
    return pd.DataFrame({"target": t, "held": held, "traded": held.diff().fillna(held)})

# %%
with guard("Exercise 1"):
    pos = positions_from_target(TARGET)
    check("ex1: held[t] == target[t-1]",
          lambda: np.allclose(pos["held"].iloc[1:], pos["target"].iloc[:-1]))
    check("ex1: held starts flat", lambda: pos["held"].iloc[0] == 0.0)
    check("ex1: traded sums to the change in held",
          lambda: np.isclose(pos["traded"].sum(), pos["held"].iloc[-1]))

    t1 = pd.Series(0.0, index=bars.index)
    t1.iloc[100] = 1.0
    p1 = positions_from_target(t1)
    check("ex1: a 0->1 jump fills at the NEXT bar",
          lambda: p1["traded"].iloc[101] == 1.0 and p1["held"].iloc[100] == 0.0)

# %% [markdown]
# ---
# ## Exercise 2 — `pnl_from_positions()`
#
# **Spec.** Mark the position to market, in **USD**, with no costs yet:
#
# ```
# gap[t]       = open[t] - close[t-1]           # overnight move, held from t-1
# intrabar[t]  = close[t] - open[t]             # held from open[t]
# pnl[t]       = (held_prev * gap[t] + held[t] * intrabar[t]) * 100_000
# ```
#
# where `held_prev = held.shift(1)`.
#
# **Why two terms?** Because the position you carried into the bar earns the gap,
# and the position you hold *during* the bar earns the intrabar move. They are the
# same position except on the bar where you traded — and that bar is exactly where
# naive engines double-count or lose a pip.
#
# Costs are excluded here on purpose: Exercise 3 of Day 9 adds them, and you must
# be able to say which part of your PnL is market and which is friction.
#
# **Self-check verifies:** matches `fxe.backtest` with all costs zeroed, to 1e-6;
# a flat position earns exactly 0; a 1-lot long from bar 0 earns
# `(close[-1]-open[0])*100_000`; the returns reconcile with the gap/intrabar split
# (`sum(pnl)` equals the close-to-close move, because trades happen at opens).

# %% [exercise] pnl_from_positions
# TODO: implement pnl_from_positions(bars, held) -> Series
def pnl_from_positions(bars: pd.DataFrame, held: pd.Series) -> pd.Series:
    """Mark a lot-denominated position timeline to market in USD (no costs)."""
    raise NotImplementedError("implement pnl_from_positions")
# ---SOLUTION---
def pnl_from_positions(bars: pd.DataFrame, held: pd.Series) -> pd.Series:
    """Mark a lot-denominated position timeline to market in USD (no costs)."""
    h = held.reindex(bars.index).astype(float).fillna(0.0)
    h_prev = h.shift(1).fillna(0.0)
    gap = (bars["open"] - bars["close"].shift(1)).fillna(0.0)
    intrabar = bars["close"] - bars["open"]
    return ((h_prev * gap + h * intrabar) * 100_000).rename("pnl")

# %%
with guard("Exercise 2"):
    _p = positions_from_target(TARGET)
    held = _p["held"] if isinstance(_p, pd.DataFrame) else TARGET.shift(1).fillna(0.0)
    _pnl = pnl_from_positions(bars, held)
    pnl = _pnl if isinstance(_pnl, pd.Series) else pd.Series(0.0, index=bars.index)

    free = fxc.CostModel(spread_pips=0, slippage_pips=0, swap_long=0, swap_short=0)
    ref = fxe.backtest(bars, TARGET, "EURUSD", free)
    check("ex2: matches the reference engine with zero costs",
          lambda: np.allclose(pnl, ref.pnl, atol=1e-6),
          detail=f"max diff {np.abs(pnl - ref.pnl).max():.2e}")
    check("ex2: flat position earns exactly zero",
          lambda: float(pnl_from_positions(bars, pd.Series(0.0, index=bars.index)).abs().sum()) == 0.0)

    one_lot = pd.Series(1.0, index=bars.index)
    total = float(pnl_from_positions(bars, one_lot).sum())
    expect = (bars["close"].iloc[-1] - bars["open"].iloc[0]) * 100_000
    check("ex2: a permanent 1-lot long earns the full move",
          lambda: np.isclose(total, expect, rtol=1e-9))
    display(pnl.describe())

# %% [markdown]
# ---
# ## Exercise 3 — `equity_curve()`
#
# **Spec.** Return a Series: `initial + pnl.cumsum()`. Trivial — but return it
# with the **index of the pnl**, and never resample or fill. Two properties matter
# and both are checked:
#
# * the first value equals `initial + pnl[0]` (not `initial`)
# * `equity.diff().dropna()` equals `pnl.iloc[1:]` exactly (no phantom steps)
#
# **Self-check verifies:** those two identities, plus agreement with the
# reference engine's equity.

# %% [exercise] equity_curve
# TODO: implement equity_curve(pnl, initial=10_000) -> Series
def equity_curve(pnl: pd.Series, initial: float = 10_000.0) -> pd.Series:
    """Cumulative equity from a per-bar PnL series."""
    raise NotImplementedError("implement equity_curve")
# ---SOLUTION---
def equity_curve(pnl: pd.Series, initial: float = 10_000.0) -> pd.Series:
    """Cumulative equity from a per-bar PnL series."""
    return (initial + pnl.cumsum()).rename("equity")

# %%
with guard("Exercise 3"):
    _eq = equity_curve(pnl)
    eq = _eq if isinstance(_eq, pd.Series) else 10_000 + pnl.cumsum()
    check("ex3: first value is initial + first pnl",
          lambda: np.isclose(eq.iloc[0], 10_000 + pnl.iloc[0]))
    check("ex3: equity steps equal pnl exactly",
          lambda: np.allclose(eq.diff().dropna(), pnl.iloc[1:]))
    check("ex3: matches reference equity",
          lambda: np.allclose(eq, ref.equity, atol=1e-6))

# %% [markdown]
# ---
# ## Exercise 4 — `extract_trades()`
#
# **Spec.** Group contiguous same-sign positions into trades. Return a DataFrame
# with `side`, `entry`, `exit`, `bars`, `max_lots`, `pnl`:
#
# * a "trade" starts when `sign(held)` changes from 0 or flips sign
# * `pnl` is the **sum of per-bar net pnl over the trade's bars**, so it includes
#   the exit bar's costs
# * `entry` is the first bar index of the block, `exit` the last
#
# **Self-check verifies:** the sum of trade PnLs equals the total PnL to 1e-9;
# every trade has `bars >= 1`; sides are only `long`/`short`; a single
# round-trip target produces exactly one trade; the count matches the reference.

# %% [exercise] extract_trades
# TODO: implement extract_trades(held, pnl) -> DataFrame
def extract_trades(held: pd.Series, pnl: pd.Series) -> pd.DataFrame:
    """Group contiguous same-sign positions into trades with attributed PnL."""
    raise NotImplementedError("implement extract_trades")
# ---SOLUTION---
def extract_trades(held: pd.Series, pnl: pd.Series) -> pd.DataFrame:
    """Group contiguous same-sign positions into trades with attributed PnL."""
    h = held.reindex(pnl.index).astype(float).fillna(0.0)
    sign = np.sign(h).astype(int)
    block = (sign != sign.shift()).cumsum()
    rows = []
    for _, s in sign.groupby(block):
        if s.iloc[0] == 0:
            continue
        idx = s.index
        rows.append({"side": "long" if s.iloc[0] > 0 else "short",
                     "entry": idx[0], "exit": idx[-1], "bars": len(idx),
                     "max_lots": float(h.loc[idx].abs().max()),
                     "pnl": float(pnl.loc[idx].sum())})
    return pd.DataFrame(rows)

# %%
with guard("Exercise 4"):
    _tr = extract_trades(held, pnl)
    tr = _tr if isinstance(_tr, pd.DataFrame) else pd.DataFrame(
        {"side": [], "entry": [], "exit": [], "bars": [], "max_lots": [], "pnl": []})
    check("ex4: trade PnL sums to total PnL",
          lambda: np.isclose(tr["pnl"].sum(), pnl.sum()),
          detail=f"{tr['pnl'].sum():.2f} vs {pnl.sum():.2f}")
    check("ex4: sides are long/short only",
          lambda: set(tr["side"]) <= {"long", "short"})
    check("ex4: every trade spans at least one bar",
          lambda: bool((tr["bars"] >= 1).all()))
    check("ex4: trade count matches the reference engine",
          lambda: len(tr) == len(ref.trades), detail=f"{len(tr)} vs {len(ref.trades)}")

    one = pd.Series(0.0, index=bars.index)
    one.iloc[50:60] = 1.0
    _po = positions_from_target(one)
    _ho = _po["held"] if isinstance(_po, pd.DataFrame) else one.shift(1).fillna(0.0)
    _pno = pnl_from_positions(bars, _ho)
    _single = extract_trades(_ho, _pno if isinstance(_pno, pd.Series)
                             else pd.Series(0.0, index=bars.index))
    single = _single if isinstance(_single, pd.DataFrame) else pd.DataFrame()
    check("ex4: one round trip -> exactly one trade", lambda: len(single) == 1)
    display(tr.head())

# %% [markdown]
# ---
# ## Exercise 5 — `max_drawdown()`
#
# **Spec.** Return `(max_dd_pct, series)` where the series is
# `equity / equity.cummax() - 1`, in **percent**, so it is ≤ 0 and the minimum
# equals `max_dd_pct`.
#
# **Self-check verifies:** the series never exceeds 0; the returned float equals
# the series minimum; a hand-built equity `[100, 120, 90, 130]` gives
# `-25.0%`; it matches the reference stats.

# %% [exercise] max_drawdown
# TODO: implement max_drawdown(equity) -> (float, Series)
def max_drawdown(equity: pd.Series) -> tuple[float, pd.Series]:
    """Peak-to-trough drawdown in percent (<= 0)."""
    raise NotImplementedError("implement max_drawdown")
# ---SOLUTION---
def max_drawdown(equity: pd.Series) -> tuple[float, pd.Series]:
    """Peak-to-trough drawdown in percent (<= 0)."""
    dd = (equity / equity.cummax() - 1.0) * 100.0
    return float(dd.min()), dd

# %%
with guard("Exercise 5"):
    _m = max_drawdown(eq)
    mdd, dd = _m if isinstance(_m, tuple) else (-1.0, pd.Series(-1.0, index=eq.index))
    hand = pd.Series([100.0, 120.0, 90.0, 130.0])
    check("ex5: drawdown is never positive", lambda: float(dd.max()) <= 1e-12)
    check("ex5: summary float equals the series minimum",
          lambda: np.isclose(mdd, dd.min()))
    check("ex5: hand example gives -25%", lambda: max_drawdown(hand)[0] == -25.0)
    check("ex5: matches the reference stats",
          lambda: np.isclose(mdd, ref.stats["max_dd_pct"], atol=1e-9),
          detail=f"{mdd:.2f}%")

# %% [markdown]
# ---
# ## Exercise 6 — `annualised_sharpe()`
#
# **Spec.** Three decisions, all of which you must make explicitly because the
# answer changes by a factor of 2:
#
# 1. **Resample to daily PnL** (a 1h backtest must not pretend 6 000 observations
#    per year — that inflates Sharpe by √24).
# 2. **Drop zero-PnL days** (weekends are absent; flat days are not "zero
#    return" in FX, they are "not trading").
# 3. **Scale by √252**.
#
# Return `mean/std * sqrt(252)` on the daily series, and 0.0 if fewer than 3
# non-zero days.
#
# **Self-check verifies:** a constant daily PnL gives `inf`-free, very large
# Sharpe (or 0 if std is 0 — pick one and be consistent); random PnL gives a value
# in `[-6, 6]`; the hourly-vs-daily trap is quantified: Sharpe computed on hourly
# data is `~√24 ≈ 4.9x` larger.

# %% [exercise] annualised_sharpe
# TODO: implement annualised_sharpe(pnl, freq="1D") -> float
def annualised_sharpe(pnl: pd.Series, freq: str = "1D") -> float:
    """Annualised Sharpe from per-bar PnL, resampled to `freq` before scaling."""
    raise NotImplementedError("implement annualised_sharpe")
# ---SOLUTION---
def annualised_sharpe(pnl: pd.Series, freq: str = "1D") -> float:
    """Annualised Sharpe from per-bar PnL, resampled to `freq` before scaling."""
    d = pnl.resample(freq).sum()
    d = d[d != 0.0]
    if len(d) < 3 or d.std(ddof=1) == 0:
        return 0.0
    return float(d.mean() / d.std(ddof=1) * np.sqrt(252))

# %%
with guard("Exercise 6"):
    sh_daily = annualised_sharpe(pnl, "1D")

    # the trap: treat every *hourly* observation as an independent sample and
    # annualise with sqrt(252*24). Same PnL, same strategy, inflated statistic.
    h = pnl.copy()
    sh_hourly_naive = (float(h.mean() / h.std(ddof=1) * np.sqrt(252 * 24))
                       if len(h) > 2 and h.std(ddof=1) > 0 else 0.0)

    check("ex6: daily Sharpe is in a plausible range",
          lambda: -6 <= sh_daily <= 6, detail=f"{sh_daily:.2f}")
    check("ex6: matches the reference engine's Sharpe",
          lambda: np.isclose(sh_daily, ref.stats["sharpe"], atol=0.02),
          detail=f"yours {sh_daily:.3f} vs ref {ref.stats['sharpe']:.3f}")
    check("ex6: flat PnL gives 0, not inf",
          lambda: annualised_sharpe(pd.Series(0.0, index=bars.index)) == 0.0)
    check("ex6: the hourly-scaling trap inflates Sharpe by > 2x",
          lambda: (abs(sh_hourly_naive) > 2 * abs(sh_daily))
          if abs(sh_daily) > 1e-9 else abs(sh_hourly_naive) > 0.5,
          detail=f"hourly-scaled {sh_hourly_naive:.1f} vs daily {sh_daily:.1f}")

# %% [markdown]
# ---
# ## Reconciliation — the moment of truth
#
# Your six functions and the reference engine must agree on **everything**.
# Where they disagree, one of you is wrong, and it is usually not the reference.
# This table is what a quant reviews before believing a vendor's backtest.

# %%
with guard("Exercises 1-6"):
    _m2 = max_drawdown(eq)
    _dd = _m2 if isinstance(_m2, tuple) else (-1.0, None)
    mine = {
        "net_profit": float(pnl.sum()),
        "max_dd_pct": _dd[0],
        "n_trades": len(tr),
        "sharpe": annualised_sharpe(pnl),
        "gross_profit": float(pnl.sum()),
    }
    theirs = {k: ref.stats[k] for k in mine}
    comparison = pd.DataFrame({"mine": mine, "fxkit": theirs})
    comparison["abs_diff"] = (comparison["mine"] - comparison["fxkit"]).abs()
    display(comparison.round(6))

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

with guard("Exercises 1-6"):
    p_ = positions_from_target(TARGET)
    h_ = p_["held"] if isinstance(p_, pd.DataFrame) else TARGET.shift(1).fillna(0.0)
    _pn = pnl_from_positions(bars, h_)
    pnl_ = _pn if isinstance(_pn, pd.Series) else pd.Series(0.0, index=bars.index)
    _eqc = equity_curve(pnl_)
    eq_ = _eqc if isinstance(_eqc, pd.Series) else 10_000 + pnl_.cumsum()
    _trr = extract_trades(h_, pnl_)
    tr_ = _trr if isinstance(_trr, pd.DataFrame) else pd.DataFrame({"pnl": []})
    free = fxc.CostModel(spread_pips=0, slippage_pips=0, swap_long=0, swap_short=0)
    ref_ = fxe.backtest(bars, TARGET, "EURUSD", free)

    check("gate: held is target shifted by one bar",
          lambda: np.allclose(h_.iloc[1:], TARGET.fillna(0).iloc[:-1]))
    check("gate: pnl matches the reference to 1e-6",
          lambda: np.allclose(pnl_, ref_.pnl, atol=1e-6))
    check("gate: equity matches the reference to 1e-6",
          lambda: np.allclose(eq_, ref_.equity, atol=1e-6))
    check("gate: trades reconcile to total PnL",
          lambda: np.isclose(tr_["pnl"].sum(), pnl_.sum()))
    check("gate: trade count matches", lambda: len(tr_) == len(ref_.trades))
    _mdd_ = max_drawdown(eq_)
    check("gate: max drawdown matches to 1e-9",
          lambda: np.isclose(_mdd_[0] if isinstance(_mdd_, tuple) else -1.0,
                             ref_.stats["max_dd_pct"]))
    check("gate: Sharpe matches within 0.02",
          lambda: abs(annualised_sharpe(pnl_) - ref_.stats["sharpe"]) < 0.02)
    check("gate: no look-ahead - the engine with shift=0 differs",
          lambda: not np.allclose(
              fxe.backtest(bars, TARGET, "EURUSD", free, shift=0).pnl.sum(),
              float(pnl_.sum())),
          detail="same-bar execution changes the result, as it must")

    # how much does the shift actually matter? quantify it.
    same_bar = fxe.backtest(bars, TARGET, "EURUSD", free, shift=0)
    print(f"\nnext-open execution : net ${pnl_.sum():,.0f}")
    print(f"same-bar execution  : net ${same_bar.pnl.sum():,.0f}")
    print(f"the look-ahead bonus: ${same_bar.pnl.sum() - pnl_.sum():,.0f} "
          f"({(same_bar.pnl.sum() / pnl_.sum() - 1) * 100:.1f}% of the honest result)")

# %% [gate] W2D8

# %% [markdown]
# ---
# ## Stretch goal (~20 min)
#
# Add **`shift=0` detection** to your engine: a function
# `assert_no_lookahead(bars, target)` that proves the strategy's target at bar
# `t` cannot be computed from bar `t`'s close. You cannot do that by inspecting
# the target (a target is just numbers). You can do it by **perturbing the
# future**: multiply `close[t+1:]` by 1.0001, recompute the target, and assert
# `target[:t]` is unchanged. That is the same trick as Day 3's harness, applied to
# a whole strategy instead of one indicator.

# %% [markdown]
# ---
# ## Reflection
#
# 1. Your engine agrees with the reference to 1e-6. Does that prove the backtest
#    is *correct*? Name two things it does **not** prove.
# 1. The same-bar execution gave a different number. Why is `shift=0` not merely
#    "optimistic" but *impossible*, given that a bar's close is only knowable at
#    the instant the bar ends?
#
# ## Tonight's gotcha
#
# **`fillna(0)` on a target is a real decision.** A NaN target usually means "not
# enough history to decide", which should be **flat**, not "hold yesterday's
# position". `ffill` on a target is how backtests end up holding a position for
# three weeks because one indicator warmed up and then died.
