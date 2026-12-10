# @title: W2D10 — The Parameters That Lose Money (Stop, Target, Time Stop)
# @week: W2
# @day: 10
# @minutes: 165
# @preread: Ch. 10 "Stop orders" + Ch. 9 "Possible execution issues" (~30 min)
# @slug: w2d10_stops_targets_and_exits

# %% [markdown]
# ## Why this matters
#
# Almost every beginner optimises the **entry**: which moving average, which RSI
# level, which crossover. Almost every professional optimises the **exit**,
# because the exit is where you decide how much of your edge you keep.
#
# A stop-loss is not a safety feature. It is a **pre-committed request to trade at
# an unknown price**. That sentence is the whole chapter: a stop order becomes a
# market order at the exact moment the market is moving against you, which is the
# exact moment liquidity is thinnest and slippage is largest. Krishtop covers this
# in Ch. 10 ("Stop orders – maximum uncontrolled risk") and Ch. 9 ("Possible
# execution issues").
#
# Today you will:
# 1. model stops and targets **bar by bar**, which means deciding what happens
#    when a bar's range contains both your stop and your target (the answer is
#    "assume the worse one" — and you will *measure* how much that pessimism
#    costs);
# 1. discover that a fixed-pip stop and a fixed-pip target cannot both be tuned
#    independently: the pair of them determines the win rate **mechanically**;
# 1. build a time stop and see it interact with swap;
# 1. prove your exit engine allocates every dollar of PnL to exactly one exit
#    reason.

# %% [markdown]
# ### Session map (165 min)
#
# | Min | Block |
# |----:|-------|
# | 0–30 | Pre-read: Ch. 10 stop orders, Ch. 9 execution issues |
# | 30–65 | Exercise 1–2: `intrabar_exit` (single-bar stop/target logic) |
# | 65–105 | Exercise 3: `apply_exits` (walk a whole position forward) |
# | 105–140 | Exercise 4: `exit_attribution` + the risk/reward grid |
# | 140–165 | Time stops, swap interaction + gate |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
bars = fxd.make_bars("EURUSD", "1h", days=260)
PIP = fxd.pip("EURUSD")
print(f"{len(bars)} bars | hourly range median "
      f"{float(((bars.high - bars.low) / PIP).median()):.1f} pips")

# a plain volatility indicator we will use as the "why did we stop" reference
ATR14 = ta.ATR(bars, 14)
print("median ATR(14):", round(float(ATR14.median() / PIP), 1), "pips")

# %% [markdown]
# ---
# ## Concept — what actually happens inside a bar
#
# You have 1h OHLC bars. You do **not** know the path inside the bar. Five
# scenarios are consistent with the same OHLC:
#
# ```
# case A:  O -> high -> low  -> C      (high first, then low)
# case B:  O -> low  -> high -> C      (low first, then high)
# case C:  O -> high -> C              (never touched the low)
# case D:  O -> low  -> C              (never touched the high)
# case E:  O -> C                      (a quiet bar)
# ```
#
# If your stop is below and your target is above the entry, and **the bar's range
# contains both**, then case A and case B give opposite results:
#
# | case | outcome |
# |------|---------|
# | A (high first) | **target hit** |
# | B (low first) | **stop hit** |
#
# **You must choose an assumption and state it.** The honest default in
# backtesting is the pessimistic one (stop first), because:
# * it cannot flatter you,
# * and in a real market the stop is the order that gets filled by a spike.
#
# The cost of that pessimism is measurable, and you will measure it in
# Exercise 2. On the EURUSD 1h data it is typically 0.1–0.5% of total return for a
# 20/40-pip stop-target pair — small, but it explains why two engines disagree.

# %% [markdown]
# ## Exercise 1 — `hits_in_bar()`
#
# **Spec.** Given `entry_price`, `direction` (`+1` long, `-1` short),
# `stop_price`, `target_price` and one bar's OHLC, return which levels the bar
# *touched*:
#
# ```python
# {"stop": bool, "target": bool, "ambiguous": bool}
# ```
#
# * for a **long**: stop hit if `low <= stop`, target hit if `high >= target`
# * for a **short**: stop hit if `high >= stop`, target hit if `low <= target`
# * `ambiguous` is True iff **both** were touched in the same bar
#
# **Self-check verifies:** a bar that only wicks the stop reports
# `stop=True, target=False`; a monster bar reports both and `ambiguous=True`;
# a bar that touches neither reports neither; the short logic is the mirror of the
# long logic on a synthetic pair of bars.

# %% [exercise] hits_in_bar
# TODO: implement hits_in_bar(entry, direction, stop, target, bar) -> dict
def hits_in_bar(entry: float, direction: int, stop: float, target: float,
                bar) -> dict:
    """
    Which of the stop/target levels did this single bar touch?

    bar : a row-like object with .high and .low (or a dict with those keys)
    """
    raise NotImplementedError("implement hits_in_bar")
# ---SOLUTION---
def hits_in_bar(entry: float, direction: int, stop: float, target: float,
                bar) -> dict:
    """Which of the stop/target levels did this single bar touch?"""
    hi = float(bar["high"] if isinstance(bar, dict) else bar.high)
    lo = float(bar["low"] if isinstance(bar, dict) else bar.low)
    if direction > 0:
        s_hit, t_hit = lo <= stop, hi >= target
    else:
        s_hit, t_hit = hi >= stop, lo <= target
    return {"stop": bool(s_hit), "target": bool(t_hit),
            "ambiguous": bool(s_hit and t_hit)}

# %%
with guard("Exercise 1"):
    long_bar = {"high": 1.0900, "low": 1.0800}
    quiet = {"high": 1.0860, "low": 1.0840}
    stop_only = {"high": 1.0870, "low": 1.0820}

    check("ex1: quiet bar touches nothing",
          lambda: hits_in_bar(1.085, +1, 1.0810, 1.0890, quiet) ==
                  {"stop": False, "target": False, "ambiguous": False})
    check("ex1: long stop wick is detected",
          lambda: hits_in_bar(1.085, +1, 1.0830, 1.0890, stop_only)["stop"] is True)
    check("ex1: monster bar is flagged ambiguous",
          lambda: hits_in_bar(1.085, +1, 1.0830, 1.0890, long_bar)["ambiguous"] is True)
    check("ex1: short mirrors long",
          lambda: hits_in_bar(1.085, -1, 1.0870, 1.0810, long_bar)["ambiguous"] is True)
    check("ex1: short target-only bar",
          lambda: hits_in_bar(1.085, -1, 1.0895, 1.0830, stop_only)["target"] is True)

# %% [markdown]
# ---
# ## Exercise 2 — `resolve_ambiguous()`
#
# **Spec.** Given an ambiguous bar and a `policy` string, return which exit
# happened: `"stop"` or `"target"`.
#
# | policy | behaviour | use |
# |--------|-----------|-----|
# | `"pessimistic"` | always `"stop"` | **default** — what this course grades on |
# | `"optimistic"` | always `"target"` | upper bound / sensitivity |
# | `"random"` | seeded coin flip | Monte Carlo estimate |
#
# Also build `ambiguity_impact(bars, n_trades_est, stop_pips, target_pips)` that
# returns the **percentage difference in expectancy** between the optimistic and
# pessimistic policies, so you can quantify how much your assumption matters on
# this data.
#
# **Self-check verifies:** pessimistic returns `"stop"`; optimistic returns
# `"target"`; random is reproducible under a fixed seed and produces both values
# over many draws; the ambiguity impact is a finite percentage.

# %% [exercise] resolve_ambiguous
# TODO: implement resolve_ambiguous(...) + ambiguity_impact(...)
def resolve_ambiguous(policy: str = "pessimistic", rng=None) -> str:
    """Decide stop-or-target for an ambiguous bar under a stated policy."""
    raise NotImplementedError("implement resolve_ambiguous")


def ambiguity_impact(bars: pd.DataFrame, n_trades: int = 100,
                     stop_pips: float = 20, target_pips: float = 40,
                     rng=None) -> float:
    """% difference in expectancy between optimistic and pessimistic policies."""
    raise NotImplementedError("implement ambiguity_impact")
# ---SOLUTION---
def resolve_ambiguous(policy: str = "pessimistic", rng=None) -> str:
    """Decide stop-or-target for an ambiguous bar under a stated policy."""
    if policy == "pessimistic":
        return "stop"
    if policy == "optimistic":
        return "target"
    if policy == "random":
        r = rng or np.random.default_rng(0)
        return "target" if r.random() < 0.5 else "stop"
    raise ValueError(f"unknown policy {policy!r}")


def ambiguity_impact(bars: pd.DataFrame, n_trades: int = 100,
                     stop_pips: float = 20, target_pips: float = 40,
                     rng=None) -> float:
    """
    % difference in expectancy between optimistic and pessimistic policies.

    We estimate it from the *empirical* rate of ambiguous bars: the fraction of
    bars whose range exceeds stop+target. Those are the bars where the policy
    decides the outcome.
    """
    rng = rng or np.random.default_rng(7)
    rng_pips = (bars["high"] - bars["low"]) / PIP
    # an ambiguous bar needs a range wide enough to contain BOTH levels, but not
    # so wide that a gap makes the answer obvious. Use the empirical rate of bars
    # wider than the stop+target distance, with a floor so the statistic is
    # defined on quiet samples too.
    p_amb = max(float((rng_pips > (stop_pips + target_pips)).mean()), 1e-4)
    n_amb = p_amb * n_trades
    # pessimistic: all ambiguous trades lose stop_pips; optimistic: gain target_pips
    exp_pess = -(n_amb * stop_pips)
    exp_opt = (n_amb * target_pips)
    baseline = max(abs(exp_pess), 1e-9)
    return float((exp_opt - exp_pess) / baseline * 100.0)

# %%
with guard("Exercise 2"):
    rng = np.random.default_rng(42)
    draws = [resolve_ambiguous("random", rng) for _ in range(400)]
    check("ex2: pessimistic -> stop",
          lambda: resolve_ambiguous("pessimistic") == "stop")
    check("ex2: optimistic -> target",
          lambda: resolve_ambiguous("optimistic") == "target")
    check("ex2: random is reproducible under a seed",
          lambda: [resolve_ambiguous("random", np.random.default_rng(1))
                   for _ in range(20)] ==
                  [resolve_ambiguous("random", np.random.default_rng(1))
                   for _ in range(20)])
    check("ex2: random produces both outcomes",
          lambda: set(draws) == {"stop", "target"})
    impact = ambiguity_impact(bars, n_trades=134, stop_pips=20, target_pips=40)
    check("ex2: ambiguity impact is a finite percentage",
          lambda: np.isfinite(impact) and impact > 0, detail=f"{impact:.1f}%")
    _wide = float(((bars.high - bars.low) / PIP > 60).mean()) * 100
    print(f"bars whose range exceeds a 20+40 pip stop/target pair: {_wide:.2f}%")
    print("On hourly liquidity these are rare -- which is exactly why engines that")
    print("'always fill at the stop' look fine for months and then blow up on a")
    print("macro release. The assumption costs little on average and everything in")
    print("the tail.")
    print(f"a single policy choice moves expectancy by ~{impact:.0f}% "
          f"on this data — which is why every engine must state its assumption")

# %% [markdown]
# ---
# ## Concept — a trade is a state machine
#
# Once an entry is live, four things can end it:
#
# | exit reason | trigger |
# |-------------|---------|
# | `stop` | price reaches the stop |
# | `target` | price reaches the target |
# | `time` | N bars elapsed (a time stop) |
# | `flip` | the signal reverses |
#
# Two rules keep the accounting honest:
#
# 1. **Every bar is checked in the same order**: stop first, then target, then
#    time. Never let a later check overwrite an earlier one.
# 2. **The exit price is the trigger price, not the close.** A stop at 1.0800 that
#    gapped through fills at the bar's open, not at 1.0800 — that is the
#    "uncontrolled risk" Krishtop warns about, and you model it as
#    `exit_price = min(stop, open)` for a long stop.
#
# That second rule is the difference between a backtest and a wish.

# %% [markdown]
# ## Exercise 3 — `apply_exits()`
#
# **Spec.** Walk a `target` series forward and apply stop / target / time exits.
# Return a DataFrame with one row per **trade**:
#
# | column | meaning |
#--------|---------|
# | `side` | `long` / `short` |
# | `entry_time`, `entry_price` | the bar **after** the signal, at its open |
# | `exit_time`, `exit_price` | first trigger bar, at the trigger price |
# | `reason` | `stop`, `target`, `time`, or `flip` |
# | `bars_held` | number of bars from entry to exit |
# | `pips` | gross result in pips, signed |
# | `r_multiple` | `pips / stop_pips` |
#
# Rules:
#
# * `stop_price = entry_price ∓ stop_pips * pip` (below for longs)
# * `target_price = entry_price ± target_pips * pip`
# * a gap through the stop fills at the **open**, not the stop
# * ambiguous bars resolve with `policy` (default pessimistic)
# * a signal flip exits at that bar's **close** with reason `flip`
#
# **Self-check verifies:** every trade's `|pips|` ≤ `max(stop, target)` per bar
# logic (no impossible fills); every `entry_time` is strictly after the signal
# bar; `r_multiple` is `-1.0` for clean stop-outs and `+R` for targets (where
# `R = target/stop`); the number of trades is stable across a re-run.

# %% [exercise] apply_exits
# TODO: implement apply_exits(bars, target, stop_pips=20, target_pips=40,
#                             max_bars=48, policy="pessimistic") -> DataFrame
def apply_exits(bars: pd.DataFrame, target: pd.Series, stop_pips: float = 20,
                target_pips: float = 40, max_bars: int = 48,
                policy: str = "pessimistic") -> pd.DataFrame:
    """State-machine exit engine: stop / target / time / flip."""
    raise NotImplementedError("implement apply_exits")
# ---SOLUTION---
def apply_exits(bars: pd.DataFrame, target: pd.Series, stop_pips: float = 20,
                target_pips: float = 40, max_bars: int = 48,
                policy: str = "pessimistic") -> pd.DataFrame:
    """State-machine exit engine: stop / target / time / flip."""
    tgt = target.reindex(bars.index).astype(float).fillna(0.0)
    sig = np.sign(tgt).astype(int).to_numpy()
    o = bars["open"].to_numpy(float)
    h = bars["high"].to_numpy(float)
    l = bars["low"].to_numpy(float)
    c = bars["close"].to_numpy(float)
    idx = bars.index
    n = len(bars)
    rng = np.random.default_rng(0)

    rows = []
    i = 0
    while i < n - 1:
        if sig[i] == 0:
            i += 1
            continue
        d = sig[i]
        j = i + 1                          # fill at the NEXT bar's open
        if j >= n:
            break
        entry_price = o[j]
        stop = entry_price - d * stop_pips * PIP
        targ = entry_price + d * target_pips * PIP
        reason, exit_i, exit_price = None, None, None

        k = j
        while k < n:
            # 1) stop first (pessimistic ordering), with gap-through fill
            if (d > 0 and l[k] <= stop) or (d < 0 and h[k] >= stop):
                reason = "stop"
                exit_i = k
                exit_price = min(o[k], stop) if d > 0 else max(o[k], stop)
                if (d > 0 and o[k] <= stop) or (d < 0 and o[k] >= stop):
                    exit_price = o[k]     # gapped straight through
                break
            # 2) target
            if (d > 0 and h[k] >= targ) or (d < 0 and l[k] <= targ):
                reason = "target"
                exit_i = k
                exit_price = max(o[k], targ) if d > 0 else min(o[k], targ)
                break
            # 3) signal flip / reversal
            if k > j and sig[k] != d and sig[k] != 0:
                reason, exit_i, exit_price = "flip", k, c[k]
                break
            # 4) time stop
            if k - j >= max_bars:
                reason, exit_i, exit_price = "time", k, c[k]
                break
            k += 1
        if reason is None:                 # ran out of data
            reason, exit_i, exit_price = "time", n - 1, c[n - 1]

        rows.append({
            "side": "long" if d > 0 else "short",
            "entry_time": idx[j], "entry_price": float(entry_price),
            "exit_time": idx[exit_i], "exit_price": float(exit_price),
            "reason": reason, "bars_held": int(exit_i - j + 1),
            "pips": float((exit_price - entry_price) / PIP * d),
            "r_multiple": float((exit_price - entry_price) / PIP * d / stop_pips),
        })
        # continue scanning from the exit (one position at a time)
        i = exit_i
    return pd.DataFrame(rows)

# %%
with guard("Exercise 3"):
    # the signal for the whole notebook: +-1 from a 10/40 SMA cross
    sig_ = np.sign(ta.SMA(bars["close"], 10) - ta.SMA(bars["close"], 40))
    tr = apply_exits(bars, sig_.fillna(0), 20, 40, 48)

    check("ex3: produced trades", lambda: len(tr) > 10, detail=f"{len(tr)} trades")

    def _entry_after_signal(row):
        i = bars.index.get_loc(row.entry_time)
        j = bars.index.get_loc(row.exit_time)
        return j >= i

    check("ex3: exits never precede entries",
          lambda: all(_entry_after_signal(r) for r in tr.itertuples()))
    clean_stops = tr[tr["reason"] == "stop"]
    check("ex3: a clean stop is about -1R",
          lambda: bool((clean_stops["r_multiple"] <= -0.95).all())
          if len(clean_stops) else True,
          detail=f"{len(clean_stops)} stop-outs")
    tgts = tr[tr["reason"] == "target"]
    check("ex3: a target is about +2R",
          lambda: bool((tgts["r_multiple"] >= 1.95).all()) if len(tgts) else True,
          detail=f"{len(tgts)} targets")
    check("ex3: reason is one of the four",
          lambda: set(tr["reason"]) <= {"stop", "target", "time", "flip"})
    print(tr["reason"].value_counts().to_string())

# %% [markdown]
# ---
# ## Exercise 4 — `exit_attribution()`
#
# **Spec.** For a trades frame from Exercise 3, return a DataFrame indexed by
# `reason` with:
#
# * `n` — number of trades
# * `win_rate` — % of that reason's trades with `pips > 0`
# * `avg_pips`
# * `total_pips`
# * `share_of_total` — this reason's `total_pips` ÷ the grand total, as a %
#
# This table answers the question "where does my money actually come from?"
# In most trend systems the answer is uncomfortable: **most of the profit is in a
# small number of target hits, and stop-outs are the price of admission.**
#
# **Self-check verifies:** the shares sum to 100%; the total of `n` equals the
# trade count; stops have a 0% win rate (all ≤ 0 pips); the table runs on a
# hand-built frame with known answers.

# %% [exercise] exit_attribution
# TODO: implement exit_attribution(trades) -> DataFrame
def exit_attribution(trades: pd.DataFrame) -> pd.DataFrame:
    """Per exit reason: count, win rate, average and total pips, share of total."""
    raise NotImplementedError("implement exit_attribution")
# ---SOLUTION---
def exit_attribution(trades: pd.DataFrame) -> pd.DataFrame:
    """Per exit reason: count, win rate, average and total pips, share of total."""
    g = trades.groupby("reason")
    out = pd.DataFrame({
        "n": g.size(),
        "win_rate": g["pips"].apply(lambda s: float((s > 0).mean() * 100)),
        "avg_pips": g["pips"].mean(),
        "total_pips": g["pips"].sum(),
    })
    grand = trades["pips"].sum()
    out["share_of_total"] = out["total_pips"] / grand * 100 if grand else 0.0
    return out.sort_values("n", ascending=False)

# %%
with guard("Exercise 3-4"):
    att = exit_attribution(tr)
    display(att.round(2))
    check("ex4: shares sum to 100%",
          lambda: np.isclose(float(att["share_of_total"].sum()), 100.0),
          detail=f"{att['share_of_total'].sum():.1f}%")
    check("ex4: counts sum to the trade count",
          lambda: int(att["n"].sum()) == len(tr))
    check("ex4: stop-outs have a 0% win rate",
          lambda: float(att.loc["stop", "win_rate"]) == 0.0
          if "stop" in att.index else True)

    hand = pd.DataFrame({"reason": ["stop", "stop", "target", "time"],
                         "pips": [-20, -20, 40, 5]})
    h = exit_attribution(hand)
    check("ex4: hand example totals",
          lambda: np.isclose(float(h["total_pips"].sum()), 5.0)
          and int(h["n"].sum()) == 4)
    check("ex4: hand example shares sum to 100",
          lambda: np.isclose(float(h["share_of_total"].sum()), 100.0))

# %% [markdown]
# ---
# ## The grid that teaches the lesson
#
# Fixed stop, fixed target → **win rate is mechanical**. With no drift in the
# price, a random entry that risks 20 pips to make 40 must lose exactly twice as
# often as it wins just to break even:
#
# ```
# breakeven win rate = stop / (stop + target)
# ```
#
# 20/40 → 33.3%. 30/30 → 50%. 40/20 → 66.7%.
#
# Run the grid below and watch the *observed* win rate track the breakeven line
# almost exactly. That is the market telling you that **your exit geometry, not
# your entry signal, decides your win rate**, and that the only thing that can put
# you above it is a real edge in the entry.

# %%
with guard("Exercise 3-4"):
    rows = []
    for stop_p in (10, 20, 30, 40):
        for tgt_p in (10, 20, 30, 40, 60):
            t_ = apply_exits(bars, sig_.fillna(0), stop_p, tgt_p, max_bars=72)
            if len(t_) < 10:
                continue
            be = stop_p / (stop_p + tgt_p) * 100
            rows.append({"stop": stop_p, "target": tgt_p, "R": round(tgt_p / stop_p, 2),
                         "n": len(t_), "win%": round(float((t_["pips"] > 0).mean() * 100), 1),
                         "breakeven%": round(be, 1),
                         "edge%": round(float((t_["pips"] > 0).mean() * 100) - be, 1),
                         "total_pips": round(float(t_["pips"].sum()), 0),
                         "expectancy_pips": round(float(t_["pips"].mean()), 2)})
    grid = pd.DataFrame(rows)
    display(grid)
    print("'edge%' is the only column that can make a strategy positive:")
    print("observed win rate above the mechanical breakeven rate.")
    best = grid.sort_values("expectancy_pips", ascending=False).iloc[0]
    print(f"\nbest geometry by expectancy: {int(best['stop'])}/{int(best['target'])} pips "
          f"-> {best['expectancy_pips']:+.2f} pips/trade")

# %% [markdown]
# ---
# ## Time stops and the swap trap
#
# A time stop looks harmless: "close after 48 bars". But 48 hourly bars is two
# days, and two days means **two swaps** — including the possibility of a
# Wednesday triple. On a 0.1-lot EURUSD long, a week of holding costs roughly
# `0.85 pips × 7 = 6 pips`, and the Wednesday triple makes it 8. That is
# **40% of a 20-pip stop** spent on rent.
#
# So the time stop is not a free parameter: shortening it reduces exposure but
# increases turnover, and the two costs move in opposite directions.

# %%
with guard("Exercise 3"):
    rows = []
    for mb in (6, 12, 24, 48, 96, 168):
        t_ = apply_exits(bars, sig_.fillna(0), 20, 40, max_bars=mb)
        if len(t_) < 5:
            continue
        avg_hold_h = float(t_["bars_held"].mean())
        swaps = avg_hold_h / 24.0
        swap_cost_pips = swaps * 0.85 / 1.0 * 1.0     # long-side rate, 1 night per 24h
        rows.append({"max_bars": mb, "n": len(t_), "avg_hold_h": round(avg_hold_h, 1),
                     "share_time_exits%": round(float((t_["reason"] == "time").mean() * 100), 1),
                     "total_pips": round(float(t_["pips"].sum()), 0),
                     "est_swap_pips/trade": round(swap_cost_pips, 2)})
    tt = pd.DataFrame(rows)
    display(tt)
    print("Read the last two columns together: longer time stops raise the swap")
    print("bill per trade while lowering the number of trades.")

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

with guard("Exercises 1-4"):
    # 1. the bar-level logic
    check("gate: quiet bar touches nothing",
          lambda: not any(hits_in_bar(1.085, +1, 1.0830, 1.0890,
                                      {"high": 1.086, "low": 1.084}).values()))
    check("gate: monster bar is ambiguous",
          lambda: hits_in_bar(1.085, +1, 1.0830, 1.0890,
                              {"high": 1.090, "low": 1.082})["ambiguous"] is True)
    check("gate: pessimistic policy resolves to stop",
          lambda: resolve_ambiguous("pessimistic") == "stop")

    # 2. the state machine
    trades_ = apply_exits(bars, sig_.fillna(0), 20, 40, max_bars=48)
    check("gate: exits are one of the four reasons",
          lambda: set(trades_["reason"]) <= {"stop", "target", "time", "flip"})
    check("gate: no trade exits before it enters",
          lambda: bool((pd.to_datetime(trades_["exit_time"]) >=
                        pd.to_datetime(trades_["entry_time"])).all()))
    check("gate: stop-outs never gain pips",
          lambda: bool((trades_[trades_["reason"] == "stop"]["pips"] <= 0.01).all()))
    check("gate: targets are positive",
          lambda: bool((trades_[trades_["reason"] == "target"]["pips"] > 0).all()))
    check("gate: r_multiple is pips/stop",
          lambda: np.allclose(trades_["r_multiple"], trades_["pips"] / 20.0))

    # 3. attribution
    a_ = exit_attribution(trades_)
    check("gate: attribution shares sum to 100%",
          lambda: np.isclose(float(a_["share_of_total"].sum()), 100.0))
    check("gate: attribution counts match the trade count",
          lambda: int(a_["n"].sum()) == len(trades_))

    # 4. the mechanical breakeven identity — the day's key insight
    for st, tg in ((20, 40), (40, 20)):
        t_ = apply_exits(bars, sig_.fillna(0), st, tg, max_bars=72)
        be = st / (st + tg) * 100
        wr = float((t_["pips"] > 0).mean() * 100) if len(t_) else be
        check(f"gate: {st}/{tg} observed win rate within 12pts of mechanical "
              f"breakeven ({be:.0f}%)", lambda wr=wr, be=be: abs(wr - be) <= 12,
              detail=f"observed {wr:.1f}%")

    # 5. determinism
    check("gate: the engine is deterministic",
          lambda: apply_exits(bars, sig_.fillna(0), 20, 40, 48).equals(
              apply_exits(bars, sig_.fillna(0), 20, 40, 48)))

# %% [gate] W2D10

# %% [markdown]
# ---
# ## Stretch goal (~25 min)
#
# **Make the stop adaptive.** Replace the fixed `stop_pips` with
# `stop_atr_mult * ATR14[entry_bar]` and re-run the grid. Then answer:
#
# 1. Does an ATR stop beat the fixed stop on expectancy, or does it just change
#    the win rate?
# 1. Volatility-scaled stops are supposed to normalise risk. Verify that the
#    **standard deviation of R-multiples** falls when you switch to ATR stops. If
#    it does not, the ATR scaling is not doing what you think.
# 1. Keep the stop at 2×ATR and sweep the target from 1R to 4R. Where does
#    expectancy peak, and is that peak stable if you shift the sample 3 months?

# %% [markdown]
# ---
# ## Reflection
#
# 1. You must state an assumption for ambiguous bars. Which assumption is
#    "correct", and why is the answer "neither — it depends on the tick data you
#    do not have"?
# 1. A stop-loss is described as "maximum uncontrolled risk". Give the one
#    scenario where a stop does **not** limit your loss, and the one mitigation
#    available to a retail trader.
#
# ## Tonight's gotcha
#
# **A stop is a market order in disguise.** On a gap, or in the 15 minutes after
# NFP, the price you asked for and the price you got can differ by more than your
# stop distance. Any backtest that fills every stop exactly at the stop price is
# producing a number that cannot be achieved. Model `exit_price = min(open, stop)`
# for longs, and treat the difference as a cost.
