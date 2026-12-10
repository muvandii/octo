# @title: W4D23 — Execution: Limits, Latency, and Filling at Size
# @week: W4
# @day: 23
# @minutes: 180
# @preread: Ch. 10 "Types of orders and their simulation" (~30 min)
# @slug: w4d23_execution_limits_latency

# %% [markdown]
# ## Why this matters
#
# Every backtest in this course has pretended that when the signal fires, you get
# filled at the next bar's open. Real execution has three frictions that model does
# not capture:
#
# 1. **Your price may not trade.** A limit order at a level the market touches for
#    one tick is not necessarily *your* fill. Queue position is real.
# 1. **Your order arrives late.** Between decision and arrival, the book moves. At
#    one hour per bar in FX, "latency" is not microseconds — it is the difference
#    between the close you saw and the price 30 seconds later during a data release.
# 1. **Size moves price.** A 0.1-lot order is invisible; 50 lots is not. Slippage
#    grows faster than linearly with size, because you eat levels.
#
# Krishtop (Ch. 10) separates the *order* from the *simulation of the order*. This
# notebook builds the simulation: how limits fill, what latency costs, and how
# slippage scales with size. Then you will measure whether the "improvement" from
# limit orders is real or an artefact of optimistic fills.

# %% [markdown]
# ### Session map (180 min)
#
# | Min | Block |
# |----:|-------|
# | 0–30 | Pre-read: Ch. 10 order types, TIF, compound orders |
# | 30–70 | Ex 1–2: `limit_fill`, `apply_limit_entries` |
# | 70–115 | Ex 3–4: `latency_cost`, `size_slippage` |
# | 115–160 | Market vs limit sweep with a fill-rate honesty check |
# | 160–180 | Gate + reflection |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
bars = fxd.make_bars("EURUSD", "1h", days=520)
PIP = fxd.pip("EURUSD")
ATR14 = ta.ATR(bars, 14)

fast, slow = ta.SMA(bars["close"], 20), ta.SMA(bars["close"], 80)
SIGNAL = np.sign(fast - slow).fillna(0.0) * 0.1

print(f"{len(bars)} bars | median bar range "
      f"{float(((bars['high'] - bars['low']) / PIP).median()):.1f} pips")

# %% [markdown]
# ---
# ## Concept — the execution taxonomy
#
# | order | fills when | you pay | you risk |
# |-------|-----------|---------|----------|
# | **market** | immediately | bid/ask + slippage | the price moving away |
# | **limit** | price reaches your level | your level (or better) | **not filling at all** |
# | **stop** | price crosses your level | worse than your level | gap-throughs |
# | **stop-limit** | both conditions | your limit or better | not filling in a fast market |
#
# The central asymmetry: **market orders guarantee execution and not price; limit
# orders guarantee price and not execution.** Any comparison between them must
# therefore report the **fill rate** — a limit strategy that fills 30% of the time
# and looks profitable is not a strategy, it is a selection of the trades where the
# market came to you.

# %% [markdown]
# ## Exercise 1 — `limit_fill()`
#
# **Spec.**
#
# ```python
# limit_fill(bar, level, side, tif_bars=1) -> float | None
# ```
#
# Given one bar (`open/high/low/close`) and a resting limit order:
#
# * **buy** limit fills if `bar.low <= level`; fill price `min(bar.open, level)`
#   (if the bar *opens* below your level you get the better open)
# * **sell** limit fills if `bar.high >= level`; fill price `max(bar.open, level)`
# * return `None` when no touch — and let `tif_bars` be handled by the caller
#   (this function is single-bar)
# * raise `ValueError` for an unknown side
#
# **Graded:** a bar that trades through the level fills at the level; a gap-open
# through the level fills at the *open* (better); a bar that never touches returns
# None; buy and sell are mirror images; an unknown side raises.

# %% [exercise] limit_fill
def limit_fill(bar: pd.Series, level: float, side: str) -> float | None:
    """Fill price of a resting limit order on one bar, or None if untouched."""
    raise NotImplementedError("implement limit_fill")
# ---SOLUTION---
def limit_fill(bar: pd.Series, level: float, side: str) -> float | None:
    """Fill price of a resting limit order on one bar, or None if untouched."""
    side = side.lower()
    if side == "buy":
        if float(bar["low"]) <= level:
            return float(min(bar["open"], level))
        return None
    if side == "sell":
        if float(bar["high"]) >= level:
            return float(max(bar["open"], level))
        return None
    raise ValueError(f"unknown side: {side!r}")

# %%
with guard("Exercise 1"):
    b = pd.Series({"open": 1.0850, "high": 1.0860, "low": 1.0830, "close": 1.0845})
    gap = pd.Series({"open": 1.0820, "high": 1.0835, "low": 1.0810, "close": 1.0830})
    far = pd.Series({"open": 1.0900, "high": 1.0910, "low": 1.0890, "close": 1.0905})

    check("ex1: a touched buy limit fills at the level",
          lambda: limit_fill(b, 1.0840, "buy") == 1.0840)
    check("ex1: a gap-open through the level fills at the better open",
          lambda: limit_fill(gap, 1.0840, "buy") == 1.0820)
    check("ex1: an untouched buy limit returns None",
          lambda: limit_fill(far, 1.0840, "buy") is None)
    check("ex1: sell mirrors buy",
          lambda: limit_fill(b, 1.0855, "sell") == 1.0855
          and limit_fill(far, 1.0855, "sell") == 1.0900)
    check("ex1: an untouched sell limit returns None",
          lambda: limit_fill(b, 1.0870, "sell") is None)
    check("ex1: an unknown side raises",
          lambda: raises(ValueError, limit_fill, b, 1.0840, "sideways"))

# %% [markdown]
# ## Exercise 2 — `apply_limit_entries()`
#
# **Spec.** Turn a market-order target into a limit-order target:
#
# ```python
# apply_limit_entries(bars, target, offset_pips=5.0, tif_bars=3,
#                     pair="EURUSD") -> dict
# ```
#
# For each change in `target` at bar `i`:
#
# 1. the limit level is `close[i] ∓ offset` (buy below, sell above)
# 1. look at bars `i+1 … i+tif_bars` for a touch via `limit_fill`
# 1. on a fill, the new position starts at that bar; on expiry, **the trade is
#    skipped** (the target stays as it was)
#
# Return `{"target": Series, "n_signals": int, "n_filled": int,
# "fill_rate": float, "avg_wait_bars": float}`.
#
# **Graded:** the returned target has no value the input did not have; fewer or
# equal signals fill than were generated; the fill rate is a probability and equals
# `n_filled / n_signals`; the average wait is at least 1 bar; a zero offset fills
# everything (a zero-offset limit is a market order in disguise).

# %% [exercise] apply_limit_entries
def apply_limit_entries(bars: pd.DataFrame, target: pd.Series,
                        offset_pips: float = 5.0, tif_bars: int = 3,
                        pair: str = "EURUSD") -> dict:
    """Convert market-order entries into limit-order entries with a fill report."""
    raise NotImplementedError("implement apply_limit_entries")
# ---SOLUTION---
def apply_limit_entries(bars: pd.DataFrame, target: pd.Series,
                        offset_pips: float = 5.0, tif_bars: int = 3,
                        pair: str = "EURUSD") -> dict:
    """Convert market-order entries into limit-order entries with a fill report."""
    pip = fxd.pip(pair)
    tgt = target.reindex(bars.index).fillna(0.0)
    out = pd.Series(0.0, index=bars.index)
    cur = 0.0
    n_signals = n_filled = 0
    waits = []
    i = 0
    n = len(bars)
    vals = tgt.to_numpy()
    while i < n:
        if vals[i] != cur:
            n_signals += 1
            want = vals[i]
            side = "buy" if want > cur else "sell"
            ref = float(bars["close"].iloc[i])
            level = ref - offset_pips * pip if side == "buy" else ref + offset_pips * pip
            filled_at = None
            for k in range(i + 1, min(i + 1 + int(tif_bars), n)):
                px = limit_fill(bars.iloc[k], level, side)
                if px is not None:
                    filled_at, wait = k, k - i
                    break
            if filled_at is not None:
                n_filled += 1
                waits.append(wait)
                out.iloc[filled_at:] = want       # position changes there
                cur = want
                i = filled_at + 1
            else:
                i += 1                            # skipped; keep current position
            continue
        out.iloc[i] = cur
        i += 1
    out = out.ffill().fillna(0.0)
    return {"target": out, "n_signals": int(n_signals), "n_filled": int(n_filled),
            "fill_rate": float(n_filled / n_signals) if n_signals else 0.0,
            "avg_wait_bars": float(np.mean(waits)) if waits else float("nan")}

# %%
with guard("Exercise 2"):
    _lim = apply_limit_entries(bars, SIGNAL, offset_pips=5.0, tif_bars=3)
    lim = _lim if isinstance(_lim, dict) else {
        "target": SIGNAL * 0.0, "n_signals": 0, "n_filled": 0,
        "fill_rate": 0.0, "avg_wait_bars": float("nan")}
    _zero = apply_limit_entries(bars, SIGNAL, offset_pips=0.0, tif_bars=3)
    zero = _zero if isinstance(_zero, dict) else {"fill_rate": 0.0}

    check("ex2: the result carries the fill report",
          lambda: {"target", "n_signals", "n_filled", "fill_rate",
                   "avg_wait_bars"} <= set(lim))
    check("ex2: the limit target only uses values from the input",
          lambda: set(pd.unique(lim["target"])) <= set(pd.unique(SIGNAL)))
    check("ex2: fill rate equals filled over signals",
          lambda: lim["n_signals"] == 0 or np.isclose(
              lim["fill_rate"], lim["n_filled"] / lim["n_signals"]))
    check("ex2: not everything fills at a 5-pip offset",
          lambda: lim["n_filled"] < lim["n_signals"] or lim["n_signals"] == 0,
          detail=f"{lim['n_filled']}/{lim['n_signals']} filled")
    check("ex2: the average wait is at least one bar",
          lambda: np.isnan(lim["avg_wait_bars"]) or lim["avg_wait_bars"] >= 1.0)
    check("ex2: zero offset behaves like a market order",
          lambda: zero["fill_rate"] >= lim["fill_rate"] - 1e-12,
          detail=f"0 pip {zero['fill_rate']:.2f} vs 5 pip {lim['fill_rate']:.2f}")

# %% [markdown]
# ---
# ## Concept — what latency actually costs
#
# At a 1-hour bar, a "signal at the close" already costs you the next bar's open
# (the `shift=1` convention used everywhere in this course). Execution latency is
# *additional*: your order reaches the venue `L` bars later still.
#
# The honest way to measure it is not to reason about it but to **replay the same
# signal with extra delay** and see what the PnL does. That measures the cost of
# being late *given this signal's autocorrelation* — which is the only number that
# matters and the one you cannot guess.

# %% [markdown]
# ## Exercise 3 — `latency_cost()`
#
# **Spec.**
#
# ```python
# latency_cost(bars, target, pair="EURUSD", latencies=(0,1,2,4,8)) -> DataFrame
# ```
#
# For each latency `L`, run the backtest on `target.shift(L)` with a standard
# `CostModel` and return columns `latency, net_pnl, ret_pct, max_dd_pct,
# n_trades, pnl_vs_zero`.
#
# **Graded:** one row per latency; latency 0 reproduces the plain backtest; net PnL
# is not increasing in latency for a momentum signal (the day-20 signal has positive
# autocorrelation, so delay hurts); `pnl_vs_zero` is 0 at latency 0.

# %% [exercise] latency_cost
def latency_cost(bars: pd.DataFrame, target: pd.Series, pair: str = "EURUSD",
                 latencies=(0, 1, 2, 4, 8)) -> pd.DataFrame:
    """Net PnL when the order arrives L bars after the decision."""
    raise NotImplementedError("implement latency_cost")
# ---SOLUTION---
def latency_cost(bars: pd.DataFrame, target: pd.Series, pair: str = "EURUSD",
                 latencies=(0, 1, 2, 4, 8)) -> pd.DataFrame:
    """Net PnL when the order arrives L bars after the decision."""
    rows, zero = [], None
    for L in latencies:
        t = target.shift(int(L)).fillna(0.0) if L else target
        r = fxe.backtest(bars, t, pair, fxc.CostModel(), initial=10_000)
        net = float(r.stats["net_profit"])
        if zero is None:
            zero = net
        rows.append({"latency": int(L), "net_pnl": net,
                     "ret_pct": float(r.stats["return_pct"]),
                     "max_dd_pct": float(r.stats["max_dd_pct"]),
                     "n_trades": int(len(r.trades)),
                     "pnl_vs_zero": net - zero})
    return pd.DataFrame(rows)

# %%
with guard("Exercise 3"):
    _lat = latency_cost(bars, SIGNAL)
    lat = _lat if isinstance(_lat, pd.DataFrame) else pd.DataFrame(
        {"latency": [0, 1, 2, 4, 8], "net_pnl": [0.0] * 5, "ret_pct": [0.0] * 5,
         "max_dd_pct": [0.0] * 5, "n_trades": [0] * 5, "pnl_vs_zero": [0.0] * 5})
    display(lat.round(2))
    _plain = fxe.backtest(bars, SIGNAL, "EURUSD", fxc.CostModel(), initial=10_000)

    check("ex3: five latencies, one row each",
          lambda: len(lat) == 5 and list(lat["latency"]) == [0, 1, 2, 4, 8])
    check("ex3: latency 0 reproduces the plain backtest",
          lambda: np.isclose(float(lat["net_pnl"].iloc[0]),
                             float(_plain.stats["net_profit"])))
    check("ex3: pnl_vs_zero is zero at latency 0",
          lambda: float(lat["pnl_vs_zero"].iloc[0]) == 0.0)
    check("ex3: delay does not improve a trend signal's PnL",
          lambda: float(lat["net_pnl"].iloc[-1]) <= float(lat["net_pnl"].iloc[0]),
          detail=f"{lat['net_pnl'].iloc[0]:.2f} -> {lat['net_pnl'].iloc[-1]:.2f}")

# %% [markdown]
# ---
# ## Concept — slippage at size
#
# Retail slippage is roughly flat: 0.1 pips per order at any size you can trade.
# Institutional slippage is a **function of size relative to available liquidity**,
# and it is close to square-root: doubling the order costs ~1.41× per unit, not
# 2×. The standard model is
#
# ```
# slippage_pips = k * sqrt(lots / typical_lots)
# ```
#
# with `k` calibrated to the venue. For a 0.1-lot retail account `k ≈ 0.05`; for a
# 10-lot order in a quiet hour `k ≈ 1.0`. The important lesson is not the constant:
# it is that **slippage is not a constant**, and a backtest that assumes it is will
# overstate the capacity of the strategy.

# %% [markdown]
# ## Exercise 4 — `size_slippage()` and `capacity_curve()`
#
# **Spec.**
#
# ```python
# size_slippage(lots, k=0.05, typical_lots=1.0) -> float     # in pips
# capacity_curve(bars, signal, lots_grid=(...), k=0.05) -> DataFrame
# ```
#
# * `size_slippage` is the square-root model above; it must be 0 at 0 lots and
#   return `k` at `lots == typical_lots`
# * `capacity_curve` scales the signal by each lot multiplier, applies
#   `size_slippage` as the `slippage_pips` argument of `CostModel`, and reports
#   `lots, slippage_pips, net_pnl, ret_pct, pnl_per_lot`
#
# **Graded:** zero lots → zero slippage; `lots == typical_lots` → exactly `k`;
# quadrupling size doubles slippage; PnL per lot **decreases** with size (that is
# the definition of capacity); the curve is monotone in the slippage column.

# %% [exercise] size_slippage
def size_slippage(lots: float, k: float = 0.05, typical_lots: float = 1.0) -> float:
    """Square-root market-impact model: slippage in pips for a given order size."""
    raise NotImplementedError("implement size_slippage")


def capacity_curve(bars: pd.DataFrame, signal: pd.Series,
                   lots_grid=(0.1, 0.5, 1.0, 2.0, 5.0), k: float = 0.05,
                   typical_lots: float = 1.0) -> pd.DataFrame:
    """Net PnL and PnL per lot as the traded size grows (capacity)."""
    raise NotImplementedError("implement capacity_curve")
# ---SOLUTION---
def size_slippage(lots: float, k: float = 0.05, typical_lots: float = 1.0) -> float:
    """Square-root market-impact model: slippage in pips for a given order size."""
    if lots <= 0:
        return 0.0
    return float(k * np.sqrt(lots / typical_lots))


def capacity_curve(bars: pd.DataFrame, signal: pd.Series,
                   lots_grid=(0.1, 0.5, 1.0, 2.0, 5.0), k: float = 0.05,
                   typical_lots: float = 1.0) -> pd.DataFrame:
    """Net PnL and PnL per lot as the traded size grows (capacity)."""
    unit = signal / max(float(np.abs(signal).max()), 1e-12)   # signal in [-1, 1]
    rows = []
    for m in lots_grid:
        slip = size_slippage(m, k=k, typical_lots=typical_lots)
        cost = fxc.CostModel(spread_pips=None, slippage_pips=slip,
                             commission_per_lot=3.5)
        r = fxe.backtest(bars, unit * m, "EURUSD", cost, initial=10_000)
        net = float(r.stats["net_profit"])
        rows.append({"lots": m, "slippage_pips": slip, "net_pnl": net,
                     "ret_pct": float(r.stats["return_pct"]),
                     "pnl_per_lot": net / m})
    return pd.DataFrame(rows)

# %%
with guard("Exercise 4"):
    check("ex4: zero lots slip nothing",
          lambda: size_slippage(0.0) == 0.0)
    check("ex4: at the typical size slippage is exactly k",
          lambda: np.isclose(size_slippage(1.0, k=0.05), 0.05))
    check("ex4: quadrupling size doubles slippage",
          lambda: np.isclose(size_slippage(4.0, k=0.05), 2 * size_slippage(1.0, k=0.05)))
    check("ex4: slippage is monotone in size",
          lambda: size_slippage(0.1) < size_slippage(1.0) < size_slippage(5.0))

    _cap = capacity_curve(bars, SIGNAL)
    cap = _cap if isinstance(_cap, pd.DataFrame) else pd.DataFrame(
        {"lots": [0.1, 1.0], "slippage_pips": [0.0, 0.0], "net_pnl": [0.0, 0.0],
         "ret_pct": [0.0, 0.0], "pnl_per_lot": [0.0, 0.0]})
    display(cap.round(2))
    check("ex4: capacity curve has the expected columns",
          lambda: {"lots", "slippage_pips", "net_pnl", "pnl_per_lot"} <= set(cap))
    check("ex4: PnL per lot falls as size grows (capacity is finite)",
          lambda: float(cap["pnl_per_lot"].iloc[-1]) < float(cap["pnl_per_lot"].iloc[0]),
          detail=f"{cap['pnl_per_lot'].iloc[0]:.2f} -> {cap['pnl_per_lot'].iloc[-1]:.2f}")

# %% [markdown]
# ---
# ## The experiment: market vs limit, honestly
#
# Now the comparison that matters. Same signal, two execution styles. The limit
# version will usually look **better per trade** and **worse in total** — because it
# skips the trades where the market ran away from it, and those are
# disproportionately the winners of a momentum signal. This is the practical form of
# "selection bias" and the reason a fill rate belongs next to every limit-order
# backtest.

# %%
with guard("Exercises 1-4"):
    mkt = fxe.backtest(bars, SIGNAL, "EURUSD", fxc.CostModel(), initial=10_000)

    rows = []
    for off in (0.0, 2.0, 5.0, 10.0):
        res = apply_limit_entries(bars, SIGNAL, offset_pips=off, tif_bars=3)
        tgt = res["target"] if isinstance(res, dict) else SIGNAL * 0.0
        r = fxe.backtest(bars, tgt, "EURUSD", fxc.CostModel(), initial=10_000)
        rows.append({
            "offset_pips": off,
            "fill_rate": round(res["fill_rate"], 2) if isinstance(res, dict) else 0.0,
            "avg_wait": round(res["avg_wait_bars"], 1) if isinstance(res, dict) else 0.0,
            "n_trades": int(len(r.trades)),
            "net_pnl": round(float(r.stats["net_profit"]), 1),
            "ret_pct": round(float(r.stats["return_pct"]), 1),
            "maxDD%": round(float(r.stats["max_dd_pct"]), 1),
        })
    exec_cmp = pd.DataFrame(rows)
    display(exec_cmp)
    print(f"\nmarket-order baseline: net ${mkt.stats['net_profit']:.1f}, "
          f"{len(mkt.trades)} trades")
    print("Read the fill_rate column first. A limit strategy that fills 40% of its")
    print("signals and beats the market baseline has probably selected the trades")
    print("where price came back to it — i.e. the ones that were about to reverse.")

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

with guard("Exercises 1-4"):
    r0 = apply_limit_entries(bars, SIGNAL, offset_pips=0.0, tif_bars=2)
    r5 = apply_limit_entries(bars, SIGNAL, offset_pips=5.0, tif_bars=2)
    r0 = r0 if isinstance(r0, dict) else {"fill_rate": 0.0, "avg_wait_bars": np.nan}
    r5 = r5 if isinstance(r5, dict) else {"fill_rate": 0.0, "avg_wait_bars": np.nan}

    check("gate: limit fills respect the level",
          lambda: limit_fill(pd.Series({"open": 1.0, "high": 1.1, "low": 0.95,
                                        "close": 1.0}), 0.97, "buy") == 0.97)
    check("gate: a gap-through fills at the open, not the level",
          lambda: limit_fill(pd.Series({"open": 0.94, "high": 0.99, "low": 0.93,
                                        "close": 0.98}), 0.97, "buy") == 0.94)
    check("gate: a zero offset fills the great majority of signals",
          lambda: r0["fill_rate"] > 0.5,
          detail=f"zero-offset fill rate {r0['fill_rate']:.2f}")
    check("gate: a wider offset fills no more often than a tight one",
          lambda: r0["fill_rate"] > 0.5 and r5["fill_rate"] <= r0["fill_rate"],
          detail=f"{r0['fill_rate']:.2f} -> {r5['fill_rate']:.2f}")
    _r5t = r5.get("target")
    check("gate: limit entries never increase the number of trades",
          lambda: isinstance(_r5t, pd.Series)
          and int((_r5t != 0).diff().abs().sum() // 2)
          <= int((SIGNAL != 0).diff().abs().sum() // 2) + 1)
    _plain0 = fxe.backtest(bars, SIGNAL, "EURUSD", fxc.CostModel(), initial=10_000)
    _lat2 = latency_cost(bars, SIGNAL, latencies=(0, 2))
    lat2 = _lat2 if isinstance(_lat2, pd.DataFrame) else pd.DataFrame(
        {"latency": [0, 2], "net_pnl": [np.nan, np.nan], "pnl_vs_zero": [np.nan, np.nan]})
    check("gate: latency 0 reproduces the plain backtest",
          lambda: np.isclose(float(lat2["net_pnl"].iloc[0]),
                             float(_plain0.stats["net_profit"])))
    check("gate: latency cost is signed correctly",
          lambda: np.isclose(float(lat2["pnl_vs_zero"].iloc[-1]),
                             float(lat2["net_pnl"].iloc[-1] - lat2["net_pnl"].iloc[0])))
    check("gate: square-root impact matches the identity at 4x",
          lambda: np.isclose(size_slippage(4.0, k=0.05), 0.10))
    _c = capacity_curve(bars, SIGNAL, lots_grid=(0.1, 5.0))
    cap2 = _c if isinstance(_c, pd.DataFrame) else pd.DataFrame(
        {"lots": [0.1, 5.0], "net_pnl": [0.0, 0.0], "pnl_per_lot": [0.0, 0.0]})
    check("gate: PnL per lot declines with size",
          lambda: float(cap2["pnl_per_lot"].iloc[-1])
          < float(cap2["pnl_per_lot"].iloc[0]))
    check("gate: execution cost is never negative",
          lambda: size_slippage(0.5) >= 0 and size_slippage(5.0) >= 0)

# %% [gate] W4D23

# %% [markdown]
# ---
# ## Stretch goal (~25 min)
#
# **Model the queue.** A limit order at a level where only 40 pips traded in the bar
# is much less likely to fill than one at a level where 400 pips traded. Improve
# `apply_limit_entries` with a **volume proxy**: fill with probability
# `min(1, bar_range_pips / (offset_pips * 10))`. Re-run the comparison and report
# how the optimal offset shifts once fills are probabilistic rather than guaranteed
# on any touch. (This is the honest version of the exercise; the deterministic
# version you built oversells limit orders.)
#
# ## Reflection
#
# 1. Your market-order baseline assumes a fill at the next bar's open. Name the
#    three real-world events between "signal" and "fill at open" that this ignores,
#    and say which direction each biases the backtest.
# 1. The capacity curve falls, but never to zero in this sample. What would you need
#    to add to the model for PnL per lot to go **negative** at some size, and why
#    does that matter for a fund?
#
# ## Tonight's gotcha
#
# **Fill rates are usually reported for the wrong denominator.** "87% fill rate"
# sounds excellent until you learn it means 87% of *touched* orders, not 87% of
# *signals* — and only 30% of signals ever got touched. Always report
# `filled / signals`, and always report the PnL of the *skipped* signals' hypothetical
# trades alongside the filled ones. If the skipped trades were the profitable ones,
# your limit overlay is a bias, not an improvement.
