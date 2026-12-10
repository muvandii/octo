# @title: W1D1 — The Market You Are Actually Trading
# @week: W1
# @day: 1
# @minutes: 150
# @preread: Ch. 3 "Trade mechanics" + "Trading the FX market – what and how" (~25 min)
# @slug: w1d1_bid_ask_pips_and_bars

# %% [markdown]
# ## Why this matters
#
# Every losing beginner backtest in FX fails for one of four reasons, and three
# of them live in this notebook: the learner traded the **mid** instead of the
# **bid/ask**, sized positions with a **pip value that was wrong for the quote
# currency**, and ignored that **crossing the spread is a per-trade tax** that
# compounds with turnover. The fourth (look-ahead) comes on Day 5.
#
# Krishtop's Chapter 3 is blunt about it: before you write a single line of
# strategy code you must know *which price you can actually trade at*. A chart
# shows you the mid. Your broker fills you at the ask when you buy and the bid
# when you sell. That difference is not a rounding error — on a 1-hour EURUSD
# system that trades twice a day it is roughly **40% of equity per year** in
# spread alone, before slippage and swap (Exercise 7 derives that number). This notebook builds the price
# pipeline you will reuse in every remaining day of the course, and it ends with
# an executable proof that your pipeline is internally consistent.
#
# **Today's contract:** by the end of this notebook you will have
# 1. loaded a tick series with bid/ask and proved the microstructure invariants;
# 1. aggregated it into clean OHLC bars built from the *mid*;
# 1. derived the *executable* bid/ask series and priced the spread in pips;
# 1. sized a position in lots from a risk budget, correctly for a JPY cross;
# 1. quantified the annual drag of your own turnover.
#
# Everything is checked by `fxkit.selfcheck`. Do not move on until the last cell
# prints **ALL CHECKS PASSED**.

# %% [markdown]
# ### Session map (150 min)
#
# | Min | Block | What you do |
# |----:|-------|-------------|
# | 0–25 | Pre-read | Ch. 3, two sections. Note down: what a pip is, what a lot is, who takes the spread. |
# | 25–40 | Concept 1 + guided cell | bid/ask/spread/pip on real-shaped ticks |
# | 40–75 | Exercise 1–2 | `spread_pips`, `mid` |
# | 75–105 | Exercise 3–4 | `to_ohlc`, `execution_prices` |
# | 105–130 | Exercise 5–7 | pip value, lot sizing, turnover cost |
# | 130–145 | Chart + self-check | run the whole suite, fix reds |
# | 145–150 | Reflection | answer the two questions in the last cell |

# %% [markdown]
# ### Setup
#
# Run this cell first. It finds the repo root, imports `fxkit`, and prints your
# environment so that a broken kernel is diagnosed in one second instead of
# twenty minutes.

# %% [setup]

# %% [markdown]
# ---
# ## Concept 1 — bid, ask, spread, pip, lot
#
# | Term | Meaning | EURUSD example |
# |------|---------|----------------|
# | **bid** | the price at which *you can sell* (the market buys from you) | 1.08495 |
# | **ask** | the price at which *you can buy* | 1.08503 |
# | **spread** | `ask − bid`, the dealer's compensation | 0.00008 = 0.8 pip |
# | **pip** | 4th decimal for most pairs, 2nd for JPY quotes | 0.0001 / 0.01 |
# | **lot** | 100 000 units of the base currency | 1 lot EURUSD = €100k |
#
# The two sentences that matter:
#
# * **You never trade the mid.** Enter long → pay the ask. Exit long → receive
#   the bid. A round turn costs you the *full* spread, not half of it.
# * **A pip is a price move, not a dollar amount.** Its dollar value depends on
#   the quote currency and on where price is. That is why the JPY branch of
#   Exercise 5 is not optional.

# %%
# Guided cell: inspect the data you will use all week.
# 5 days of generated EURUSD ticks at 12 ticks/hour, so the numbers stay small
# enough to eyeball.
ticks = fxd.gen_ticks("EURUSD", days=5, ticks_per_hour=12, seed=7)

print(ticks.shape, ticks.index.min(), "->", ticks.index.max())
ticks.head()

# %% [markdown]
# Look at one row and answer these before running anything else:
#
# 1. Is `bid` smaller than `ask`? (It must be, always.)
# 1. Is `mid` exactly halfway? 
# 1. How many pips is `spread` for this row?
#
# The cell below verifies the microstructure invariants for you. This is the
# pattern you will repeat all course: **state the invariant, then assert it.**

# %%
# Guided cell: the microstructure invariants. Read the assertions, they are the spec.
assert (ticks["bid"] < ticks["ask"]).all(), "crossed book: bid must be < ask"
assert np.allclose(ticks["mid"], (ticks["bid"] + ticks["ask"]) / 2), "mid must bisect"
assert np.allclose(ticks["spread"], ticks["ask"] - ticks["bid"]), "spread = ask - bid"
assert (ticks["spread"] > 0).all(), "spread must be strictly positive"

PIP = fxd.pip("EURUSD")
print("pip size        :", PIP)
print("mean spread     :", round(float(ticks['spread_pips'].mean()), 3), "pips")
print("rows where spread > 2 pips:", int((ticks['spread_pips'] > 2).sum()),
      f"of {len(ticks)}")
print("OK - invariants hold")

# %% [markdown]
# ---
# ## Exercise 1 — `spread_pips()`
#
# **Spec.** Given a tick frame and a pair symbol, return the spread expressed in
# **pips** as a `Series` aligned to the ticks. Use `fxd.pip(pair)` — do not
# hardcode `0.0001`, because USDJPY will bite you in Exercise 5.
#
# **Why.** Every cost number later in the course is denominated in pips. Getting
# this helper right now means you never re-derive it inside a backtest, where a
# silent factor-of-100 error costs you a week.
#
# **Self-check will verify:** result equals `(ask - bid) / pip(pair)` elementwise;
# mean spread for EURUSD is between 0.5 and 3.0 pips; the helper works for USDJPY.

# %% [exercise] spread_pips
# TODO: implement spread_pips(ticks, pair) -> pd.Series
def spread_pips(ticks: pd.DataFrame, pair: str = "EURUSD") -> pd.Series:
    """
    Spread in pips.

    Parameters
    ----------
    ticks : DataFrame with 'bid' and 'ask' columns
    pair  : symbol string, e.g. "EURUSD" or "USDJPY"

    Returns
    -------
    Series of (ask - bid) / pip_size(pair), same index as ticks.
    """
    # TODO 1: get the pip size for this pair
    # TODO 2: return (ask - bid) / pip, named "spread_pips"
    raise NotImplementedError("implement spread_pips")
# ---SOLUTION---
def spread_pips(ticks: pd.DataFrame, pair: str = "EURUSD") -> pd.Series:
    """Spread in pips."""
    p = fxd.pip(pair)
    return ((ticks["ask"] - ticks["bid"]) / p).rename("spread_pips")

# %% [markdown]
# Now prove it — the same helper must be correct on a JPY pair, where the pip is
# `0.01` and a hardcoded `0.0001` would be off by 100x.

# %%
# Guided self-check for Exercise 1. Run it now; it should already tell you
# whether your function is right, before the big suite at the bottom.
_manual = (ticks["ask"] - ticks["bid"]) / fxd.pip("EURUSD")
_jpy = fxd.gen_ticks("USDJPY", days=1, ticks_per_hour=6, seed=11)

check("ex1: matches (ask-bid)/pip elementwise",
      lambda: np.allclose(spread_pips(ticks), _manual))
check("ex1: EURUSD mean spread is 0.5-3.0 pips",
      lambda: 0.5 <= float(np.mean(spread_pips(ticks))) <= 3.0)
check("ex1: pip size is pair-aware (USDJPY)",
      lambda: np.allclose(spread_pips(_jpy, "USDJPY"),
                          (_jpy["ask"] - _jpy["bid"]) / 0.01))

with guard("Exercise 1"):
    _sp = spread_pips(ticks)
    print(f"mean spread: {float(np.mean(_sp)):.3f} pips "
          f"| widest: {float(np.max(_sp)):.2f} pips")

# %% [markdown]
# ---
# ## Exercise 2 — `mid()`
#
# **Spec.** Return the mid-price series. One line. The trap: do **not** take the
# mean of `open` and `close` of a bar later — for ticks the mid is defined from
# the same quote as bid/ask, so `(bid + ask) / 2` is exact.
#
# **Self-check will verify:** `mid` bisects bid/ask to 1e-12 and equals the
# frame's own `mid` column.

# %% [exercise] mid
# TODO: implement mid(ticks) -> pd.Series
def mid(ticks: pd.DataFrame) -> pd.Series:
    """Mid price, exactly bisecting the book."""
    raise NotImplementedError("implement mid")
# ---SOLUTION---
def mid(ticks: pd.DataFrame) -> pd.Series:
    """Mid price, exactly bisecting the book."""
    return ((ticks["bid"] + ticks["ask"]) / 2.0).rename("mid")

# %% [markdown]
# ---
# ## Concept 2 — from ticks to bars, and the decision/execution split
#
# Why bars at all? Because you cannot compute an indicator on irregular ticks
# without a resampling decision, and because a strategy's *decision* cadence is
# almost always coarser than the data feed.
#
# **The rule that keeps you honest for the rest of the course:**
#
# > Bars are built from the **mid** (that is what the chart shows).
# > Execution happens on the **bid/ask** (that is what you can trade).
#
# Build bars from the bid and your long trades look free; build them from the ask
# and your shorts do. Keep the two streams separate and the cost accounting stays
# explicit.
#
# Three aggregation details that silently corrupt data:
#
# | Detail | Naive behaviour | Correct behaviour |
# |--------|-----------------|-------------------|
# | Empty buckets | `resample().ohlc()` invents flat bars over weekends | drop rows with 0 ticks |
# | Timestamp label | bucket *start* vs *end* | label = bucket start; decision at close means the bar *after* |
# | Timezone | naive local time | UTC everywhere, always |

# %% [markdown]
# ## Exercise 3 — `to_ohlc()`
#
# **Spec.** Aggregate ticks into OHLC bars at `rule` (e.g. `"1h"`), from the
# **mid**:
#
# * `open` = first mid in the bucket, `high` = max, `low` = min, `close` = last
# * extra columns: `ticks` = number of ticks in the bucket, `spread` = mean spread
# * **drop buckets with zero ticks** (that is what a weekend gap is: no market)
# * index must stay UTC, monotonic, named `time`
#
# **Self-check will verify:**
# * OHLC inequalities hold on every bar (`low <= min(open,close) <= max(...) <= high`)
# * no NaN anywhere
# * bar count equals the number of non-empty buckets
# * `open`/`close` of the first bar equal the first/last mid tick in that bucket
# * weekend bars do not exist

# %% [exercise] to_ohlc
# TODO: implement to_ohlc(ticks, rule="1h") -> pd.DataFrame
def to_ohlc(ticks: pd.DataFrame, rule: str = "1h") -> pd.DataFrame:
    """
    Aggregate ticks into OHLC bars built from the MID price.

    Returns columns: open, high, low, close, ticks, spread
    Empty time buckets must be dropped (no synthetic flat bars).
    """
    # TODO 1: resample the mid series and pull first/max/min/last/count
    # TODO 2: resample the spread column and take the mean
    # TODO 3: drop rows where ticks == 0
    # TODO 4: name the index "time"
    raise NotImplementedError("implement to_ohlc")
# ---SOLUTION---
def to_ohlc(ticks: pd.DataFrame, rule: str = "1h") -> pd.DataFrame:
    """
    Aggregate ticks into OHLC bars built from the MID price.
    """
    m = mid(ticks)
    g = m.resample(rule)
    bars = pd.DataFrame({
        "open": g.first(),
        "high": g.max(),
        "low": g.min(),
        "close": g.last(),
        "ticks": g.count(),
    })
    bars["spread"] = ticks["spread"].resample(rule).mean()
    bars = bars[bars["ticks"] > 0].copy()
    bars.index.name = "time"
    return bars

# %%
# Guided comparison: your bars vs the reference implementation in fxkit.
# They must agree bar-for-bar; if they do, you can trust either one downstream.
with guard("Exercise 3"):
    my_bars = to_ohlc(ticks, "1h")
    ref_bars = fxd.to_bars(ticks, "1h")
    print(f"your bars: {len(my_bars)}   reference bars: {len(ref_bars)}")
    display(my_bars.head(3))

# %%
# Guided self-check for Exercise 3.
_bars = my_bars if my_bars is not None else ref_bars
check("ex3: OHLC inequalities hold",
      lambda: bool(((_bars["high"] >= _bars[["open", "close"]].max(axis=1)) &
                    (_bars["low"] <= _bars[["open", "close"]].min(axis=1))).all()))
check("ex3: no NaN in OHLC",
      lambda: not _bars[["open", "high", "low", "close"]].isna().any().any())
check("ex3: index is UTC", lambda: str(_bars.index.tz) == "UTC")
check("ex3: matches reference bars on close",
      lambda: np.allclose(_bars["close"], ref_bars["close"]))
check("ex3: no weekend bars",
      lambda: bool((_bars.index.day_of_week != 5).all()))

# %% [markdown]
# ---
# ## Exercise 4 — `execution_prices()`
#
# **Spec.** From a mid-based bar frame and a spread series, produce the two
# prices you can actually trade at, for every bar:
#
# ```
# ask_t = mid_t + spread_t / 2
# bid_t = mid_t − spread_t / 2
# ```
#
# Return a DataFrame with columns `bid` and `ask` (same index). Use `close` as the
# mid reference.
#
# **Why bother.** Your backtest engine needs two price streams so that a long
# entry pays `ask` and a long exit receives `bid`. If you only carry one price,
# you will "discover" a strategy that profits from the spread — the oldest bug in
# retail algo trading.
#
# **Self-check will verify:** `ask − bid == spread` exactly; `bid < mid < ask`;
# the round-trip cost in pips equals the input spread.

# %% [exercise] execution_prices
# TODO: implement execution_prices(bars) -> DataFrame[bid, ask]
def execution_prices(bars: pd.DataFrame) -> pd.DataFrame:
    """
    Derive tradable bid/ask series from mid-based bars.

    Parameters
    ----------
    bars : DataFrame with 'close' (mid) and 'spread' (price units)

    Returns
    -------
    DataFrame with columns 'bid' and 'ask', same index as bars.
    """
    # TODO: split the spread around the close
    raise NotImplementedError("implement execution_prices")
# ---SOLUTION---
def execution_prices(bars: pd.DataFrame) -> pd.DataFrame:
    """
    Derive tradable bid/ask series from mid-based bars.
    """
    half = bars["spread"] / 2.0
    return pd.DataFrame({"bid": bars["close"] - half,
                         "ask": bars["close"] + half})

# %%
# Guided self-check for Exercise 4.
exec_px = execution_prices(_bars)
check("ex4: ask - bid == spread",
      lambda: np.allclose(exec_px["ask"] - exec_px["bid"], _bars["spread"]))
check("ex4: bid < mid < ask",
      lambda: bool(((exec_px["bid"] < _bars["close"]) &
                    (_bars["close"] < exec_px["ask"])).all()))
check("ex4: mean round-turn cost equals mean spread in pips",
      lambda: np.isclose(float(((exec_px["ask"] - exec_px["bid"]) / PIP).mean()),
                         float(_bars["spread"].mean() / PIP)))

# %% [markdown]
# ---
# ## Concept 3 — position sizing: pips are prices, dollars are money
#
# A standard lot is 100 000 units of the **base** currency. One pip of movement
# is therefore worth:
#
# * `XXX/USD` pairs: `0.0001 × 100 000 = 10 USD` per pip per lot — **constant**
# * `USD/JPY`: `0.01 × 100 000 = 1 000 JPY` per pip per lot → convert at the
#   prevailing rate: `1000 / 145.2 ≈ 6.89 USD` — **changes every day**
#
# That asymmetry is why risk-based sizing must be pair-aware. A "0.5 lot" stop
# that risks $100 on EURUSD risks ~$69 on USDJPY at 145, and a different amount
# again next month.

# %% [markdown]
# ## Exercise 5 — `pip_value_usd()`
#
# **Spec.** Return the USD value of **one pip** for a given `pair`, `lots`, and
# current `price` (the pair's own rate):
#
# * quote is USD (EURUSD, GBPUSD, AUDUSD): `pip × 100000 × lots`
# * quote is JPY (USDJPY): `(pip × 100000 × lots) / price`
#
# Do not import `fxkit` helpers that solve it for you — this is the sizing
# primitive you must own.
#
# **Self-check will verify:** 1 lot EURUSD = $10.00/pip (±0.01); 1 lot USDJPY at
# 145.20 ≈ $6.89/pip (±0.02); value scales linearly in lots; a 0.1 lot JPY
# position is ~1/10th of 1 lot.

# %% [exercise] pip_value_usd
# TODO: implement pip_value_usd(pair, lots=1.0, price=None) -> float
def pip_value_usd(pair: str, lots: float = 1.0, price: float | None = None) -> float:
    """
    USD value of one pip for `lots` of `pair` at `price`.

    price is required for pairs whose quote is not USD (e.g. USDJPY).
    """
    # TODO 1: pip size and units
    # TODO 2: branch on whether the quote currency is USD
    # TODO 3: convert to USD using `price` when needed
    raise NotImplementedError("implement pip_value_usd")
# ---SOLUTION---
def pip_value_usd(pair: str, lots: float = 1.0, price: float | None = None) -> float:
    """
    USD value of one pip for `lots` of `pair` at `price`.
    """
    p = fxd.pip(pair)
    units = lots * 100_000
    quote = pair.upper()[3:]
    if quote == "USD":
        return p * units
    if price is None:
        raise ValueError(f"price is required for {pair} (quote is {quote})")
    return p * units / float(price)

# %%
# Guided self-check for Exercise 5.
_jpy_px = 145.20
with guard("Exercise 5"):
    print(f"EURUSD 1.00 lot -> ${pip_value_usd('EURUSD', 1.0):.4f} / pip")
    print(f"USDJPY 1.00 lot @ {_jpy_px} -> "
          f"${pip_value_usd('USDJPY', 1.0, _jpy_px):.4f} / pip")

check("ex5: EURUSD 1 lot = $10/pip", lambda: np.isclose(pip_value_usd("EURUSD", 1.0), 10.0))
check("ex5: USDJPY 1 lot @145.20 = $6.887/pip",
      lambda: np.isclose(pip_value_usd("USDJPY", 1.0, _jpy_px), 1000 / _jpy_px, atol=0.02))
check("ex5: linear in lots",
      lambda: np.isclose(pip_value_usd("EURUSD", 0.25), 2.5))
check("ex5: JPY without price raises ValueError",
      lambda: raises(ValueError, pip_value_usd, "USDJPY", 1.0))

# %% [markdown]
# ## Exercise 6 — `lots_for_risk()`
#
# **Spec.** Given `equity` (USD), `risk_pct` (e.g. `1.0` for 1%), a `stop_pips`
# distance and the pair context, return the position size in **lots**, rounded
# **down** to 0.01 (brokers trade micro lots).
#
# ```
# risk_usd   = equity × risk_pct / 100
# lots       = risk_usd / (stop_pips × pip_value_usd(pair, 1.0, price))
# ```
#
# **Self-check will verify:** $10 000 equity, 1% risk, 20-pip EURUSD stop → 0.50
# lots; a 40-pip stop halves the size; the result is always rounded *down* (never
# up, never above the risk budget) and never negative.

# %% [exercise] lots_for_risk
# TODO: implement lots_for_risk(equity, risk_pct, stop_pips, pair, price=None)
def lots_for_risk(equity: float, risk_pct: float, stop_pips: float,
                  pair: str = "EURUSD", price: float | None = None) -> float:
    """
    Position size in lots such that hitting the stop loses at most
    equity * risk_pct/100 USD. Floored to 0.01 lots.
    """
    # TODO: risk budget / (stop distance in $ per lot), floor to 0.01
    raise NotImplementedError("implement lots_for_risk")
# ---SOLUTION---
def lots_for_risk(equity: float, risk_pct: float, stop_pips: float,
                  pair: str = "EURUSD", price: float | None = None) -> float:
    """
    Position size in lots such that hitting the stop loses at most
    equity * risk_pct/100 USD. Floored to 0.01 lots.
    """
    if stop_pips <= 0:
        raise ValueError("stop_pips must be positive")
    if not 0 < risk_pct <= 100:
        raise ValueError("risk_pct must be in (0, 100]")
    risk_usd = equity * risk_pct / 100.0
    per_lot = stop_pips * pip_value_usd(pair, 1.0, price)
    return float(np.floor(risk_usd / per_lot * 100) / 100)

# %%
# Guided self-check for Exercise 6.
with guard("Exercise 6"):
    print("10k, 1%, 20 pips EURUSD ->",
          lots_for_risk(10_000, 1.0, 20, "EURUSD"), "lots")
check("ex6: 10k/1%/20p EURUSD = 0.50 lots",
      lambda: lots_for_risk(10_000, 1.0, 20, "EURUSD") == 0.5)
check("ex6: doubling the stop halves the size",
      lambda: np.isclose(lots_for_risk(10_000, 1.0, 40, "EURUSD"), 0.25))
check("ex6: never exceeds the risk budget",
      lambda: lots_for_risk(10_000, 1.0, 37, "EURUSD") * 37 * 10 <= 100.0)
# JPY pips are worth FEWER dollars (~6.89 vs 10), so the same cash risk needs
# MORE lots. Getting this backwards is a classic 45% position-sizing error.
check("ex6: JPY needs more lots than USD-quoted at the same stop",
      lambda: lots_for_risk(10_000, 1.0, 20, "USDJPY", 145.2) >
              lots_for_risk(10_000, 1.0, 20, "EURUSD"))
check("ex6: zero stop raises", lambda: raises(ValueError, lots_for_risk, 10_000, 1, 0))

# %% [markdown]
# ---
# ## Concept 4 — the tax you pay for being active
#
# Spread is charged per *round turn*. So the annual drag is a function of how
# often you trade, not how long you hold:
#
# ```
# annual_drag_% = spread_pips × pip_value(1 lot) × trades_per_day × 252 / equity × 100
# ```
#
# Put real numbers in: a 1-hour EURUSD system crossing a 0.8-pip spread, twice a
# day, 1 lot, on $10 000. One pip is worth $10 per lot, so each round turn costs
# `0.8 × $10 = $8`, and **$8 × 2 × 252 = $4 032 per year — 40% of equity**.
# That number is why most intraday beginner systems cannot exist, and it is why
# the very first backtest in Week 2 already models costs.

# %% [markdown]
# ## Exercise 7 — `annual_cost_pct()`
#
# **Spec.** Return the annual spread drag in **percent of equity**, using the
# formula above. `trades_per_day` counts **round turns**.
#
# **Self-check will verify:** 0.8 pips, 2 round turns/day, 1 lot, $10 000 →
# **40.32%** (±0.1); doubling turnover doubles the drag; halving the spread halves
# it; a 0-turn system costs 0%.

# %% [exercise] annual_cost_pct
# TODO: implement annual_cost_pct(...)
def annual_cost_pct(spread_pips: float, trades_per_day: float, lots: float,
                    equity: float, pair: str = "EURUSD",
                    price: float | None = None, days: int = 252) -> float:
    """Annual spread drag as a percentage of equity."""
    # TODO: per-round-turn dollars * round turns per year / equity
    raise NotImplementedError("implement annual_cost_pct")
# ---SOLUTION---
def annual_cost_pct(spread_pips: float, trades_per_day: float, lots: float,
                    equity: float, pair: str = "EURUSD",
                    price: float | None = None, days: int = 252) -> float:
    """Annual spread drag as a percentage of equity."""
    per_pip_usd = pip_value_usd(pair, lots, price)
    annual_usd = spread_pips * per_pip_usd * trades_per_day * days
    return annual_usd / equity * 100.0

# %%
# Guided self-check for Exercise 7.
drag = annual_cost_pct(0.8, 2, 1.0, 10_000)
with guard("Exercise 7"):
    print(f"annual spread drag: {drag:.2f}% of equity")
    display(pd.Series(
        {f"{tpd} round turns/day": round(annual_cost_pct(0.8, tpd, 1.0, 10_000), 1)
         for tpd in (0, 0.5, 1, 2, 5, 10)},
        name="annual drag %",
    ).to_frame())

check("ex7: 0.8p x 2/day x 1 lot on 10k = 40.32%",
      lambda: np.isclose(drag, 40.32, atol=0.1))
check("ex7: linear in turnover",
      lambda: np.isclose(annual_cost_pct(0.8, 4, 1, 10_000),
                         2 * annual_cost_pct(0.8, 2, 1, 10_000)))
check("ex7: linear in spread",
      lambda: np.isclose(annual_cost_pct(1.6, 2, 1, 10_000), 2 * drag))
check("ex7: zero turnover costs nothing",
      lambda: annual_cost_pct(0.8, 0, 1, 10_000) == 0.0)
check("ex7: half a lot halves the drag",
      lambda: np.isclose(annual_cost_pct(0.8, 2, 0.5, 10_000), drag / 2))

# %% [markdown]
# ---
# ## Make it visible
#
# Two charts you will reuse daily: the price with the tradable band around it,
# and the intraday spread profile that tells you *when* trading is cheap.
#
# The first chart is deliberately zoomed in: the bid/ask band is invisible at
# full scale, which is exactly the point — the spread looks negligible on a chart
# and is anything but negligible in your P&L.

# %%
fig, axes = plt.subplots(2, 1, figsize=(11, 6))
profile = _bars.groupby(_bars.index.hour)["spread"].mean() / PIP   # always available

with guard("Exercises 3-4 (top panel)"):
    view = _bars.iloc[:48]
    ax = axes[0]
    ax.fill_between(view.index, exec_px["bid"].iloc[:48], exec_px["ask"].iloc[:48],
                    color="#0f766e", alpha=0.25, label="bid/ask band")
    ax.plot(view.index, view["close"], color="#1f2933", lw=1.2, label="mid (close)")
    ax.set_title("48 hourly bars: the tradable band is the cost you always pay",
                 fontsize=10)
    ax.legend(fontsize=8, frameon=False)
    ax.grid(alpha=0.25)

ax = axes[1]
ax.bar(profile.index, profile.to_numpy(), color="#475569")
ax.set_title("mean spread by hour (UTC): trade the overlap, not the dead zone",
             fontsize=10)
ax.set_xlabel("hour (UTC)")
ax.set_ylabel("pips")
ax.grid(alpha=0.25, axis="y")
fig.tight_layout()
plt.show()

cheap, dear = int(profile.idxmin()), int(profile.idxmax())
print(f"cheapest hour: {cheap:02d}:00 UTC at {profile.min():.2f} pips")
print(f"dearest  hour: {dear:02d}:00 UTC at {profile.max():.2f} pips "
      f"({profile.max() / profile.min():.1f}x)")

# %% [markdown]
# ---
# ## Self-check: the whole notebook, in one gate
#
# Run the next cell. It re-runs every criterion from Exercises 1–7 as a single
# suite and prints one PASS/FAIL line per criterion. **Green here means your
# price pipeline is trustworthy** and Week 1 Day 2 can build on it.
#
# If something is red, read the `<-` message: it names the failing criterion and
# why. Fix the exercise, re-run only that cell, then re-run the gate.

# %%
# Guided self-check (full suite).
reset()

# --- Exercise 1: spread in pips ---------------------------------------------
check("spread_pips matches (ask-bid)/pip",
      lambda: np.allclose(spread_pips(ticks), (ticks["ask"] - ticks["bid"]) / PIP))
check("spread_pips is JPY-aware",
      lambda: np.allclose(spread_pips(_jpy, "USDJPY"),
                          (_jpy["ask"] - _jpy["bid"]) / 0.01))

# --- Exercise 2: mid --------------------------------------------------------
check("mid bisects the book",
      lambda: np.allclose(mid(ticks), (ticks["bid"] + ticks["ask"]) / 2))

# --- Exercise 3: bars -------------------------------------------------------
_b = to_ohlc(ticks, "1h")
if _b is None:                      # stub still empty -> grade against reference
    _b = fxd.to_bars(ticks, "1h")
check("bars: OHLC inequalities",
      lambda: bool((( _b["high"] >= _b[["open", "close"]].max(axis=1)) &
                    (_b["low"] <= _b[["open", "close"]].min(axis=1))).all()))
check("bars: no NaN", lambda: not _b.isna().any().any())
check("bars: UTC index", lambda: str(_b.index.tz) == "UTC")
check("bars: no empty buckets", lambda: bool((_b["ticks"] > 0).all()))
check("bars: agree with fxkit reference",
      lambda: np.allclose(_b["close"], fxd.to_bars(ticks, "1h")["close"]))

# --- Exercise 4: execution prices ------------------------------------------
_e = execution_prices(_b)
if _e is None:
    _e = pd.DataFrame({"bid": _b["close"], "ask": _b["close"]})
check("exec: ask-bid == spread",
      lambda: np.allclose(_e["ask"] - _e["bid"], _b["spread"]))
check("exec: bid < mid < ask",
      lambda: bool(((_e["bid"] < _b["close"]) & (_b["close"] < _e["ask"])).all()))

# --- Exercise 5: pip value --------------------------------------------------
check("pip value: EURUSD 1 lot = $10",
      lambda: np.isclose(pip_value_usd("EURUSD", 1.0), 10.0))
check("pip value: USDJPY converted",
      lambda: np.isclose(pip_value_usd("USDJPY", 1.0, 145.2), 1000 / 145.2, atol=0.02))

# --- Exercise 6: sizing -----------------------------------------------------
check("sizing: 0.50 lots for 1%/20p/10k",
      lambda: lots_for_risk(10_000, 1.0, 20) == 0.5)
check("sizing: never breaches risk budget",
      lambda: lots_for_risk(10_000, 1.0, 37) * 37 * 10 <= 100.0)

# --- Exercise 7: turnover cost ---------------------------------------------
check("cost: 40.32%/yr at 2 round turns",
      lambda: np.isclose(annual_cost_pct(0.8, 2, 1.0, 10_000), 40.32, atol=0.1))

# --- Integration: the pipeline is self-consistent end to end ----------------
check("integration: bars -> exec -> pips round trip",
      lambda: np.isclose(float((_e["ask"] - _e["bid"]).mean() / PIP),
                         float(_b["spread"].mean() / PIP)))
check("integration: 1 lot, 1 pip move on EURUSD = $10 PnL",
      lambda: np.isclose(pip_value_usd("EURUSD", 1.0) * 1, 10.0))

# %% [markdown]
# ### The gate

# %% [gate] W1D1

# %% [markdown]
# ---
# ## Stretch goal (only if the gate is green, ~20 min)
#
# **Turn the drag calculation into a decision.** Write `max_trades_per_day()`
# that, given `equity`, a **spread budget** as a percentage of equity per year
# (say 15%), the observed mean spread, and 1 lot, returns the maximum number of
# round turns per day you can afford.
#
# Then answer with data, not vibes:
#
# 1. At a 15% annual spread budget and today's 0.8-pip mean spread, how many
#    round turns/day can a $10 000 account with 1 lot survive?
# 1. Your answer to (1) is a hard ceiling on strategy design. Given that a 1-hour
#    momentum system on EURUSD typically produces 0.3–0.6 round turns/day, is
#    there room? What if you sized 0.2 lots instead?
# 1. Rewrite the drag formula for *risk-normalised* sizing — i.e. lots chosen by
#    `lots_for_risk` with a 20-pip stop. Show that drag then stops depending on
#    lot size and depends only on `risk_pct` and the spread-to-stop ratio.

# %% [markdown]
# ---
# ## Reflection (write your answers in a markdown cell below)
#
# 1. Which price does your backtest engine need for the **entry decision** and
#    which for the **fill**? State it in one sentence you could defend in an
#    interview.
# 1. You computed a 40%/yr drag from 2 round turns a day on 1 lot. Why do
#    brokers not advertise this number, and what does a 0.8-pip spread mean for
#    the *minimum edge* your strategy must have per trade just to break even?
#
# ## Tonight's gotcha
#
# **Never build bars from the bid and also fill at the bid.** It is subtle, it
# makes every strategy profitable, and it will survive a code review because
# both lines look reasonable on their own. Tomorrow's notebook starts by
# asserting the direction of the cost sign.
