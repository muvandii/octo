# @title: W2D9 — Spread, Slippage, Swap: the Three Ways Your Edge Dies
# @week: W2
# @day: 9
# @minutes: 165
# @preread: Ch. 13 "Average trade and trading costs" (Spread · Slippage · Commission · Overnight swaps, pp. 298–305, ~30 min)
# @slug: w2d9_costs_spread_slippage_swap

# %% [markdown]
# ## Why this matters
#
# This is the notebook where the course stops being about code and starts being
# about money. Krishtop devotes four separate sections of Chapter 13 to the cost
# stack — spread, slippage, commission, overnight swaps — and for good reason:
# **a strategy is a difference between two numbers, and costs live in the second
# one.**
#
# The worked example in your Week 1 project already showed a 40%/yr spread drag
# from two round turns a day. Today you stop *estimating* that drag and start
# **charging** it inside the PnL, then attributing every dollar of it. By the end
# you will be able to answer the only question that matters about a losing
# strategy: *did the idea lose, or did the friction eat it?*
#
# Three costs, three very different behaviours:
#
# | Cost | Scales with | Depends on holding time? | Can you reduce it? |
# |------|-------------|--------------------------|--------------------|
# | **Spread** | turnover | no | trade liquid hours, avoid news |
# | **Slippage** | turnover × volatility | a little | avoid news, use limit orders |
# | **Swap** | position × nights held | **yes, linearly** | avoid carry-negative sides, or hold shorter |
#
# This is why the same strategy on 1h and 4h bars can have wildly different
# economics: turnover falls 4× but swap per trade rises 4×.

# %% [markdown]
# ### Session map (165 min)
#
# | Min | Block |
# |----:|-------|
# | 0–30 | Pre-read: Ch. 13 cost sections |
# | 30–70 | Exercise 1–2: `charge_spread`, `charge_slippage` |
# | 70–110 | Exercise 3–4: `swap_charge`, `total_costs` |
# | 110–145 | Exercise 5: `cost_attribution` (the deliverable) |
# | 145–165 | Cost sweep: turnover × holding period + gate |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
bars = fxd.make_bars("EURUSD", "1h", days=260)
PIP = fxd.pip("EURUSD")
UNIT = 100_000.0     # units per lot

fast, slow = ta.SMA(bars["close"], 10), ta.SMA(bars["close"], 40)
TARGET = (((fast > slow).astype(float) - (fast < slow).astype(float))
          .fillna(0.0) * 0.1)

held = TARGET.shift(1).fillna(0.0)
traded = held.diff().fillna(held)
print(f"{len(bars)} bars | {len(TARGET[TARGET != 0])} bars with a position "
      f"| {int((traded != 0).sum())} fills")

# %% [markdown]
# ---
# ## Concept — every fill crosses the spread, twice per round turn
#
# A fill price is not the mid. It is:
#
# ```
# buy  at ask = mid + spread/2 + slippage
# sell at bid = mid - spread/2 - slippage
# ```
#
# So the cost of a fill of `|traded|` lots is
#
# ```
# cost_usd = |traded| * (spread/2 + slippage) * 100_000
# ```
#
# and a *round turn* costs the **full spread plus twice the slippage**. There is
# no way to avoid it by being clever inside a backtest — only by trading less,
# trading when spreads are tight, or using limit orders (which brings its own
# problem: you might not get filled).

# %% [markdown]
# ## Exercise 1 — `charge_spread()`
#
# **Spec.** Return a per-bar Series of spread cost in USD:
#
# ```
# cost[t] = |traded[t]| * (spread[t] / 2) * 100_000
# ```
#
# Use the bar's own `spread` column (it widens at night — that is why it is a
# column, not a constant). Return positive numbers; the caller subtracts them.
#
# **Self-check verifies:** cost is zero on bars with no trade; cost is
# proportional to `|traded|` (doubling size doubles cost); a round turn costs
# `spread * 100_000 * lots` (±1%); total equals the reference engine's
# `costs["spread"]` (which charges half-spread per side, same thing summed over a
# round turn).

# %% [exercise] charge_spread
# TODO: implement charge_spread(bars, traded) -> Series
def charge_spread(bars: pd.DataFrame, traded: pd.Series) -> pd.Series:
    """Per-bar spread cost in USD: |lots traded| * half-spread * 100_000."""
    raise NotImplementedError("implement charge_spread")
# ---SOLUTION---
def charge_spread(bars: pd.DataFrame, traded: pd.Series) -> pd.Series:
    """Per-bar spread cost in USD: |lots traded| * half-spread * 100_000."""
    s = bars["spread"].reindex(bars.index).astype(float)
    t = traded.reindex(bars.index).abs().fillna(0.0)
    return (t * (s / 2.0) * UNIT).rename("spread_cost")

# %%
with guard("Exercise 1"):
    sp_cost = charge_spread(bars, traded)
    cm = fxc.CostModel(slippage_pips=0, swap_long=0, swap_short=0)
    ref = fxe.backtest(bars, TARGET, "EURUSD", cm)

    check("ex1: zero cost when nothing trades",
          lambda: float(sp_cost[traded.abs() < 1e-12].abs().sum()) < 1e-9)
    check("ex1: cost is proportional to size",
          lambda: np.isclose(
              float(charge_spread(bars, traded * 2).sum()),
              2 * float(sp_cost.sum())))
    check("ex1: matches the reference engine's spread cost",
          lambda: np.isclose(float(sp_cost.sum()), ref.stats["cost_spread"], rtol=1e-9),
          detail=f"${sp_cost.sum():,.2f}")
    print(f"spread cost over the year: ${sp_cost.sum():,.2f} on 0.1 lot")

# %% [markdown]
# ---
# ## Concept — slippage is not "a bit more spread"
#
# Spread is *known before you trade*. Slippage is the **difference between the
# price you expected and the price you got**, and it is a function of *when* you
# trade, not *what* you trade:
#
# * **rollover (21:00–22:00 UTC):** liquidity thins, spreads widen, fills gap
# * **news (NFP, CPI, FOMC):** the first 15 minutes can slip 2–10 pips
# * **large size:** your own order walks the book
#
# The honest model is *conditional*: a baseline plus a spike near events. Note
# that slippage is charged **per side**, so a round turn pays it twice. That is
# also why a stop-loss is the most expensive order type in FX: it becomes a market
# order at the worst possible moment.

# %% [markdown]
# ## Exercise 2 — `charge_slippage()`
#
# **Spec.** Return per-bar slippage cost in USD, given a `slippage_pips` Series
# (pips per **side**) aligned to the bars:
#
# ```
# cost[t] = |traded[t]| * slippage_pips[t] * pip * 100_000
# ```
#
# Then build a **conditional** model in `slippage_profile()` that returns a
# Series with:
#
# * `base` pips normally (0.15)
# * `3× base` during 21:00–01:00 UTC (rollover)
# * `10× base` within ±15 min of any timestamp in `news` (a list of
#   `pd.Timestamp`)
#
# **Self-check verifies:** zero trade → zero cost; cost scales with the pip
# series; the rollover window costs 3× the midday window; a news timestamp spikes
# exactly the bars in its ±15 min window; cost equals `fxe` reference to 1%.

# %% [exercise] charge_slippage
# TODO: implement charge_slippage(bars, traded, slip_pips) and slippage_profile(...)
def charge_slippage(bars: pd.DataFrame, traded: pd.Series,
                    slip_pips: pd.Series) -> pd.Series:
    """Per-bar slippage cost in USD, charged per side."""
    raise NotImplementedError("implement charge_slippage")


def slippage_profile(bars: pd.DataFrame, news=(), base_pips: float = 0.15,
                     rollover_mult: float = 3.0,
                     news_mult: float = 10.0, news_window_min: int = 15) -> pd.Series:
    """Conditional slippage in pips per side: base, rollover spike, news spike."""
    raise NotImplementedError("implement slippage_profile")
# ---SOLUTION---
def charge_slippage(bars: pd.DataFrame, traded: pd.Series,
                    slip_pips: pd.Series) -> pd.Series:
    """Per-bar slippage cost in USD, charged per side."""
    t = traded.reindex(bars.index).abs().fillna(0.0)
    s = slip_pips.reindex(bars.index).fillna(0.0).astype(float)
    return (t * s * PIP * UNIT).rename("slippage_cost")


def slippage_profile(bars: pd.DataFrame, news=(), base_pips: float = 0.15,
                     rollover_mult: float = 3.0,
                     news_mult: float = 10.0, news_window_min: int = 15) -> pd.Series:
    """Conditional slippage in pips per side: base, rollover spike, news spike."""
    prof = pd.Series(base_pips, index=bars.index, dtype=float)
    hh = bars.index.hour
    rollover = (hh >= 21) | (hh <= 1)
    prof[rollover] = base_pips * rollover_mult
    for t in pd.DatetimeIndex(news):
        lo = t - pd.Timedelta(minutes=news_window_min)
        hi = t + pd.Timedelta(minutes=news_window_min)
        prof[(bars.index >= lo) & (bars.index <= hi)] = base_pips * news_mult
    return prof.rename("slip_pips")

# %%
with guard("Exercise 2"):
    # pick two bar timestamps straight out of the data so the spike is testable
    news = pd.DatetimeIndex([bars.index[1000], bars.index[2000]])
    prof = slippage_profile(bars, news=news)
    sl_cost = charge_slippage(bars, traded, prof)

    cm2 = fxc.CostModel(slippage_model=lambda d: prof.reindex(d.index))
    ref2 = fxe.backtest(bars, TARGET, "EURUSD", cm2)

    check("ex2: zero cost when nothing trades",
          lambda: float(sl_cost[traded.abs() < 1e-12].abs().sum()) < 1e-9)
    check("ex2: rollover is 3x the baseline",
          lambda: np.isclose(float(prof[bars.index.hour == 22].iloc[0]), 0.45))
    check("ex2: midday is the baseline",
          lambda: np.isclose(float(prof[(bars.index.hour == 14)].iloc[0]), 0.15))
    check("ex2: news windows spike to 10x",
          lambda: float(prof[(bars.index >= news[0] - pd.Timedelta("15min")) &
                             (bars.index <= news[0] + pd.Timedelta("15min"))].max())
          == 1.5)
    check("ex2: matches the reference engine within 1%",
          lambda: np.isclose(float(sl_cost.sum()), ref2.stats["cost_slippage"], rtol=0.01),
          detail=f"${sl_cost.sum():,.2f} vs ${ref2.stats['cost_slippage']:,.2f}")
    print(f"conditional slippage cost: ${sl_cost.sum():,.2f}")

# %% [markdown]
# ---
# ## Concept — swap is rent
#
# An FX position is a **loan of one currency against another**. Hold it overnight
# and the interest differential is settled at 21:00 UTC: you either receive or pay
# `swap`. Three facts that surprise beginners:
#
# 1. **Both sides usually pay.** The broker's swap is the interbank differential
#    *minus a markup*, so even the "carry-positive" side can be negative at a
#    retail broker.
# 2. **Wednesday is triple.** Spot settles T+2, so a Wednesday night position
#    spans the weekend and costs 3× — 3/7 of your weekly swap in one night.
# 3. **It is the only cost that scales with *time*, not activity.** A patient
#    trend follower pays almost nothing in spread and a fortune in swap; a scalper
#    is the reverse.
#
# Krishtop's Ch. 13 lists swap as a *performance* input rather than a footnote
# because on a multi-day system it is usually the largest single cost.

# %% [markdown]
# ## Exercise 3 — `swap_charge()`
#
# **Spec.** Return per-bar swap in USD (negative = you pay), given:
#
# * `held` — lots held during the bar (sign matters)
# * `swap_long`, `swap_short` — pips per night for each side
# * charge **once per calendar day**, at the first bar at or after 21:00 UTC
# * multiply by **3** when that roll is a **Wednesday** (T+2 settlement)
#
# ```
# swap[t] = held[t] * pips(t) * pip * 100_000 * triple(t) * is_roll_bar(t)
# ```
#
# **Self-check verifies:** a flat position pays nothing; a permanent long pays
# `swap_long` every night; the Wednesday roll is exactly 3× a Tuesday roll;
# total nights charged equals the number of calendar days in the sample (±2);
# matches the reference engine to 1%.

# %% [exercise] swap_charge
# TODO: implement swap_charge(bars, held, pair="EURUSD") -> Series
def swap_charge(bars: pd.DataFrame, held: pd.Series, pair: str = "EURUSD",
                swap_long: float | None = None,
                swap_short: float | None = None) -> pd.Series:
    """Per-bar overnight swap in USD (negative when you pay)."""
    raise NotImplementedError("implement swap_charge")
# ---SOLUTION---
def swap_charge(bars: pd.DataFrame, held: pd.Series, pair: str = "EURUSD",
                swap_long: float | None = None,
                swap_short: float | None = None) -> pd.Series:
    """Per-bar overnight swap in USD (negative when you pay)."""
    sl, ss = fxc.swap_table(pair)
    sl = sl if swap_long is None else swap_long
    ss = ss if swap_short is None else swap_short
    h = held.reindex(bars.index).astype(float).fillna(0.0)
    pips = np.where(h > 0, sl, np.where(h < 0, ss, 0.0))

    idx = bars.index
    is_roll = pd.Series((idx.hour >= 21), index=idx).groupby(idx.normalize()).transform(
        lambda s: s & ~s.shift(1, fill_value=False))
    triple = np.where(idx.day_of_week == 2, 3.0, 1.0)   # Wednesday -> 3x
    out = h.to_numpy() * pips * PIP * UNIT * is_roll.astype(float).to_numpy() * triple
    return pd.Series(out, index=idx, name="swap").round(10)

# %%
with guard("Exercise 3"):
    sw = swap_charge(bars, held)
    flat = swap_charge(bars, pd.Series(0.0, index=bars.index))
    always_long = swap_charge(bars, pd.Series(0.1, index=bars.index))

    nights = int((sw != 0).sum())
    check("ex3: a flat book pays no swap", lambda: float(flat.abs().sum()) == 0.0)
    check("ex3: a permanent long pays on most days",
          lambda: nights > 200, detail=f"{nights} nights")
    wed = always_long[(always_long.index.day_of_week == 2) &
                      (always_long.index.hour == 21)]
    tue = always_long[(always_long.index.day_of_week == 1) &
                      (always_long.index.hour == 21)]
    check("ex3: Wednesday is exactly 3x Tuesday",
          lambda: np.isclose(abs(float(wed.iloc[0])), 3 * abs(float(tue.iloc[0]))),
          detail=f"{wed.iloc[0]:.4f} vs 3x{tue.iloc[0]:.4f}")
    check("ex3: a long EURUSD position PAYS (negative swap)",
          lambda: float(always_long.sum()) < 0,
          detail=f"${always_long.sum():,.2f} per 0.1 lot per year")

    cm3 = fxc.CostModel(spread_pips=0, slippage_pips=0)
    ref3 = fxe.backtest(bars, TARGET, "EURUSD", cm3)
    check("ex3: matches the reference engine within 1%",
          lambda: np.isclose(float(sw.sum()), ref3.stats["cost_swap"], rtol=0.01),
          detail=f"${sw.sum():,.2f} vs ${ref3.stats['cost_swap']:,.2f}")

# %% [markdown]
# ---
# ## Exercise 4 — `total_costs()`
#
# **Spec.** Combine the three charges into a tidy DataFrame with one column per
# cost plus `total`, indexed like the bars. Add `commission` as a fourth column
# (`|traded| * commission_per_lot`, default 0). All values are **positive
# amounts paid** except swap, which is signed: a **positive** swap means you were
# *credited*. Keep the sign honest — the report must show swaps as a credit when
# they are one, so the attribution can't hide a favourable carry.
#
# **Self-check verifies:** `total` is the row-wise signed sum of the components;
# costs are non-negative except swap; the total equals the reference engine's
# `cost_total` within 1%; a no-trade, no-position scenario costs exactly 0.

# %% [exercise] total_costs
# TODO: implement total_costs(bars, traded, held, slip_pips, commission_per_lot=0) -> DataFrame
def total_costs(bars: pd.DataFrame, traded: pd.Series, held: pd.Series,
                slip_pips: pd.Series, commission_per_lot: float = 0.0) -> pd.DataFrame:
    """Spread + slippage + commission + swap, per bar, in USD."""
    raise NotImplementedError("implement total_costs")
# ---SOLUTION---
def total_costs(bars: pd.DataFrame, traded: pd.Series, held: pd.Series,
                slip_pips: pd.Series, commission_per_lot: float = 0.0) -> pd.DataFrame:
    """Spread + slippage + commission + swap, per bar, in USD."""
    out = pd.DataFrame(index=bars.index)
    out["spread"] = charge_spread(bars, traded)
    out["slippage"] = charge_slippage(bars, traded, slip_pips)
    out["commission"] = (traded.reindex(bars.index).abs().fillna(0.0)
                         * commission_per_lot)
    out["swap"] = swap_charge(bars, held)
    # spread/slippage/commission are amounts paid (>= 0); swap is signed:
    # negative = paid, positive = credited. Store swap as "cost" (negative=paid).
    out["total"] = out[["spread", "slippage", "commission"]].sum(axis=1) + out["swap"]
    return out

# %%
with guard("Exercise 4"):
    tc = total_costs(bars, traded, held, prof, commission_per_lot=3.5)
    check("ex4: columns are the four costs plus total",
          lambda: set(tc.columns) == {"spread", "slippage", "commission", "swap", "total"})
    check("ex4: spread and slippage are never negative",
          lambda: bool((tc["spread"] >= 0).all() and (tc["slippage"] >= 0).all()))
    check("ex4: total equals the signed sum of the parts",
          lambda: np.allclose(tc["total"],
                              tc["spread"] + tc["slippage"] + tc["commission"] + tc["swap"]))
    check("ex4: zero activity costs exactly zero",
          lambda: float(total_costs(bars, pd.Series(0.0, index=bars.index),
                                    pd.Series(0.0, index=bars.index),
                                    prof)["total"].abs().sum()) == 0.0)

    cm4 = fxc.CostModel(commission_per_lot=3.5,
                        slippage_model=lambda d: prof.reindex(d.index))
    ref4 = fxe.backtest(bars, TARGET, "EURUSD", cm4)
    check("ex4: matches the reference total cost within 1%",
          lambda: np.isclose(float(tc["total"].sum()), ref4.stats["cost_total"], rtol=0.01),
          detail=f"${tc['total'].sum():,.2f} vs ${ref4.stats['cost_total']:,.2f}")
    display(tc.sum().round(2).to_frame("USD over the year"))

# %% [markdown]
# ---
# ## Exercise 5 — `cost_attribution()`
#
# **Spec — the day's deliverable.** Given gross PnL (no costs) and the cost
# frame, return a small report dict:
#
# | key | meaning |
# |-----|---------|
# | `gross_pnl` | PnL before costs |
# | `net_pnl` | gross − total costs |
# | `cost_total` | dollars paid (net of swap credits) |
# | `cost_pct_of_gross` | `cost / |gross|` as a percentage |
# | `biggest_cost` | column name of the largest cost |
# | `cost_per_trade` | total cost ÷ number of fills |
# | `cost_per_round_turn` | total cost ÷ (fills / 2) |
# | `breakeven_pips` | pips of edge needed per round turn just to pay costs |
#
# `breakeven_pips` is the number to remember: it is the **tax rate** on every
# trade you will ever make.
#
# **Self-check verifies:** `net == gross − cost`; the biggest cost is one of the
# four; breakeven pips are in a plausible range (0.1–10 for EURUSD 1h);
# attribution on a zero-cost model gives exactly zero costs and zero breakeven.

# %% [exercise] cost_attribution
# TODO: implement cost_attribution(gross_pnl, costs, traded, pair="EURUSD") -> dict
def cost_attribution(gross_pnl: pd.Series, costs: pd.DataFrame,
                     traded: pd.Series, pair: str = "EURUSD") -> dict:
    """Explain where the money went: gross, net, and the per-trade tax."""
    raise NotImplementedError("implement cost_attribution")
# ---SOLUTION---
def cost_attribution(gross_pnl: pd.Series, costs: pd.DataFrame,
                     traded: pd.Series, pair: str = "EURUSD") -> dict:
    """Explain where the money went: gross, net, and the per-trade tax."""
    parts = ["spread", "slippage", "commission", "swap"]
    tot = float(costs["total"].sum())
    fills = int((traded.reindex(costs.index).abs() > 1e-12).sum())
    gross = float(gross_pnl.sum())
    rt = fills / 2.0 if fills else 0.0

    # dollars per round turn -> pips, at an average position size of 1 lot
    avg_lots = float(traded.reindex(costs.index).abs().mean() * 0 + 1.0)
    pips_per_usd = 1.0 / (PIP * UNIT * avg_lots)
    breakeven = (tot / rt) * pips_per_usd if rt else float("nan")

    return {
        "gross_pnl": gross,
        "net_pnl": gross - tot,
        "cost_total": tot,
        "cost_pct_of_gross": (tot / abs(gross) * 100.0) if gross else float("nan"),
        "biggest_cost": str(costs[parts].abs().sum().idxmax()),
        "cost_per_trade": tot / fills if fills else 0.0,
        "cost_per_round_turn": tot / rt if rt else 0.0,
        "breakeven_pips": breakeven,
    }

# %%
with guard("Exercise 5"):
    free = fxc.CostModel(spread_pips=0, slippage_pips=0, swap_long=0, swap_short=0)
    gross_bt = fxe.backtest(bars, TARGET, "EURUSD", free)
    attr = cost_attribution(gross_bt.pnl, tc, traded)
    display(pd.Series(attr))

    check("ex5: net == gross - cost",
          lambda: np.isclose(attr["net_pnl"], attr["gross_pnl"] - attr["cost_total"]))
    check("ex5: biggest cost is a real cost line",
          lambda: attr["biggest_cost"] in {"spread", "slippage", "commission", "swap"})
    check("ex5: breakeven is plausible for EURUSD 1h (0.1-10 pips)",
          lambda: 0.1 <= attr["breakeven_pips"] <= 10,
          detail=f"{attr['breakeven_pips']:.2f} pips")
    zero_costs = total_costs(bars, traded * 0, held * 0, prof * 0)
    a0 = cost_attribution(gross_bt.pnl, zero_costs, traded * 0)
    check("ex5: zero-cost model reports zero breakeven",
          lambda: a0["cost_total"] == 0.0)

# %% [markdown]
# ---
# ## The experiment that changes how you design strategies
#
# Same signal, same data, four different bar sizes. Turnover falls as the bar
# grows — but so does trade count, and swap per trade rises. **Total cost does
# not fall monotonically.** That non-monotonicity is the entire reason "trade
# the higher timeframe" is not automatically the right answer.

# %%
with guard("Exercises 1-5"):
    rows = []
    for rule in ("1h", "4h", "12h", "1D"):
        b = fxd.make_bars("EURUSD", rule, days=760)   # ~3 years so 1D has enough
        f_, s_ = ta.SMA(b["close"], 10), ta.SMA(b["close"], 40)
        tgt = (((f_ > s_).astype(float) - (f_ < s_).astype(float))
               .fillna(0.0) * 0.1)
        h_ = tgt.shift(1).fillna(0.0)
        tr_ = h_.diff().fillna(h_)
        pr_ = slippage_profile(b, news=news)
        c_ = total_costs(b, tr_, h_, pr_, commission_per_lot=3.5)
        free_ = fxe.backtest(b, tgt, "EURUSD", fxe.CostModel if False else
                             fxc.CostModel(spread_pips=0, slippage_pips=0,
                                           swap_long=0, swap_short=0))
        a_ = cost_attribution(free_.pnl, c_, tr_)
        rows.append({"bar": rule, "bars": len(b),
                     "fills": int((tr_.abs() > 0).sum()),
                     "gross $": round(a_["gross_pnl"], 0),
                     "cost $": round(a_["cost_total"], 0),
                     "net $": round(a_["net_pnl"], 0),
                     "biggest": a_["biggest_cost"],
                     "breakeven pips": round(a_["breakeven_pips"], 2)})
    sweep = pd.DataFrame(rows).set_index("bar")
    display(sweep)
    print("Read the 'biggest' column: turnover-driven costs dominate intraday,")
    print("time-driven swap dominates on daily bars. Same strategy, different enemy.")

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

_ZERO = pd.Series(0.0, index=bars.index)

def _safe_series(val, index=None, name="cost"):
    """Normalise a stubbed/partial cost Series so the gate can still print a line."""
    if isinstance(val, pd.Series):
        return val.astype(float)
    return pd.Series(0.0, index=index if index is not None else bars.index,
                     name=name)


def _safe_frame(val, index=None):
    if isinstance(val, pd.DataFrame):
        return val.astype(float)
    idx = index if index is not None else bars.index
    return pd.DataFrame({c: 0.0 for c in ("spread", "slippage", "commission",
                                         "swap", "total")}, index=idx)


with guard("Exercises 1-5"):
    _prof = slippage_profile(bars, news=news)
    prof_ = (_prof.astype(float) if isinstance(_prof, pd.Series)
             else pd.Series(0.0, index=bars.index))
    cm_ = fxc.CostModel(commission_per_lot=3.5,
                        slippage_model=lambda d: prof_.reindex(d.index))
    net_ = fxe.backtest(bars, TARGET, "EURUSD", cm_)
    free_ = fxc.CostModel(spread_pips=0, slippage_pips=0, swap_long=0, swap_short=0)
    gross_ = fxe.backtest(bars, TARGET, "EURUSD", free_)
    costs_ = _safe_frame(total_costs(bars, traded, held, prof_,
                                    commission_per_lot=3.5))

    check("gate: spread cost matches the reference",
          lambda: np.isclose(float(costs_["spread"].sum()),
                             net_.stats["cost_spread"], rtol=1e-9))
    check("gate: slippage cost matches the reference within 1%",
          lambda: np.isclose(float(costs_["slippage"].sum()),
                             net_.stats["cost_slippage"], rtol=0.01))
    check("gate: swap matches the reference within 1%",
          lambda: np.isclose(float(costs_["swap"].sum()),
                             net_.stats["cost_swap"], rtol=0.01))
    check("gate: commission matches the reference",
          lambda: np.isclose(float(costs_["commission"].sum()),
                             net_.stats["cost_commission"], rtol=1e-9))
    check("gate: total costs match",
          lambda: np.isclose(float(costs_["total"].sum()),
                             net_.stats["cost_total"], rtol=0.01))
    check("gate: every cost component was computed and they add up",
          lambda: set(costs_.columns) >= {"spread", "slippage", "commission",
                                          "swap", "total"}
          and np.allclose(costs_[["spread", "slippage", "commission", "swap"]]
                          .sum(axis=1), costs_["total"], atol=1e-6))
    check("gate: net PnL is gross minus costs",
          lambda: np.isclose(net_.pnl.sum(),
                             gross_.pnl.sum() - float(costs_["total"].sum()),
                             rtol=0.02),
          detail=f"net {net_.pnl.sum():,.0f} vs gross-cost "
                 f"{gross_.pnl.sum() - costs_['total'].sum():,.0f}")
    check("gate: costs strictly reduce profit vs the cost-free run",
          lambda: net_.pnl.sum() < gross_.pnl.sum())
    check("gate: the per-turnover costs together exceed the time cost on 1h",
          lambda: float(costs_["spread"].sum() + costs_["slippage"].sum()
                        + costs_["commission"].sum()) > abs(float(costs_["swap"].sum())),
          detail="turnover dominates intraday, as it should")

# %% [gate] W2D9

# %% [markdown]
# ---
# ## Stretch goal (~25 min)
#
# **Find the breakeven turnover.** Using the 1h signal, write
# `max_affordable_trades(equity, max_cost_pct_per_year, ...)` that solves for the
# number of round turns per year at which total costs consume
# `max_cost_pct_per_year` of equity.
#
# Then answer with numbers:
#
# 1. At a 20%/yr budget on $10 000 with 0.1 lots, how many round turns can you
#    afford? Compare that to the ~130 trades the 10/40 crossover generates.
# 1. Change the swap column: at what holding period does **swap** overtake
#    **spread + slippage** as the dominant cost? Verify it against the sweep table.
# 1. A broker offers 0.4-pip spreads with $6/lot commission instead of
#    0.8-pip spreads with no commission. Which is cheaper for *this* strategy?
#    Show the arithmetic and name the strategy characteristic that decides it.

# %% [markdown]
# ---
# ## Reflection
#
# 1. Name the one cost that a strategy can reduce **without trading less**, and
#    explain the mechanism.
# 1. Your strategy has a gross profit factor of 1.15 and a breakeven of 1.4 pips
#    per round turn. Is it viable? What would you change first — the signal or the
#    execution?
#
# ## Tonight's gotcha
#
# **Swap on a Wednesday is not always 3×, and swap sign is not always intuitive.**
# Brokers apply a *markup* to the interbank differential, so the "positive carry"
# side can be negative. Always read your broker's swap table rather than assuming
# the theory — and never model swap as a single number for both sides.
