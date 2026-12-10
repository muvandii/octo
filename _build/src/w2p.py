# @title: W2 PROJECT — Three Strategies, One Cost Model, One Verdict (graded)
# @week: W2
# @day: 11
# @minutes: 180
# @preread: Ch. 9 "Alpha classics – trend-following, mean reversion, breakout, and momentum" (~20 min)
# @slug: w2p_milestone_strategy_comparison

# %% [markdown]
# ## What this is
#
# A **graded** notebook. No walkthrough. You will build three strategies from the
# classic "alpha" families Krishtop describes in Ch. 9 — **trend-following,
# mean-reversion, breakout** — run all three through **one identical cost model**,
# and produce a **verdict** on which (if any) earns its keep.
#
# The intellectual trap this notebook is built to catch: it is easy to make any
# one of these look good by giving it a flattering cost assumption, a lucky
# parameter, or a different bar size from its rivals. The rubric forbids all
# three. **Every strategy gets the same data, the same costs, the same sizing, and
# the same evaluation window.**
#
# ### Deliverable
#
# A `compare_strategies(...)` function returning one DataFrame row per strategy
# with gross and net metrics, cost attribution, and a `verdict` column, plus a
# `rank_strategies()` that ranks on **net profit factor with a drawdown penalty**.
#
# ### Rubric — 22 criteria, 100 points
#
# | Band | Pts | Criteria | What it means |
# |------|----:|---------:|---------------|
# | **A. Strategy construction** | 25 | 5 | three signals, causal, correct direction, parameterised |
# | **B. Cost parity** | 25 | 6 | identical CostModel, identical sizing, identical window |
# | **C. Metrics & attribution** | 30 | 6 | net/gross, PF, DD, win rate, cost drag, per-strategy attribution |
# | **D. Verdict & rigour** | 20 | 5 | ranking is justified, no cherry-picking, robustness note |
#
# **65/100 passes. 85+ is strong.** Anything below 65 means your Week 2 engine is
# not yet trustworthy, and Week 3 (which builds alpha features) will be built on
# sand.

# %% [markdown]
# ### Setup

# %% [setup]

# %%
# ---- THE SHARED EXPERIMENT -------------------------------------------------
# One dataset, one cost model, one sizing rule, one window. Nothing below may be
# changed per-strategy: that is the entire point of the exercise.
DATA = fxd.make_bars("EURUSD", "1h", days=520)          # ~2 years
COST = fxc.CostModel(spread_pips=None,     # use the bar's own quoted spread
                     slippage_pips=0.15,
                     commission_per_lot=3.5,
                     swap_long=None, swap_short=None)
LOTS = 0.1
INITIAL = 10_000.0
PIP = fxd.pip("EURUSD")

print(f"{len(DATA)} bars  {DATA.index[0].date()} -> {DATA.index[-1].date()}")
print(COST.describe("EURUSD"))
print(f"fixed sizing: {LOTS} lots on ${INITIAL:,.0f}")

# %% [markdown]
# ---
# # BAND A — Strategy construction (25 pts)
#
# Build **three** target series, each returning **lots** (positive = long,
# negative = short, 0 = flat), on the shared `DATA`.
#
# | # | family | rule (use these exact rules) |
# |---|--------|------------------------------|
# | A1 | trend | long when `SMA(fast) > SMA(slow)`, short when below; `fast=20, slow=80` |
# | A2 | mean-reversion | long when close is **2σ below** its 100-bar mean, short when 2σ above; exit at the mean |
# | A3 | breakout | long when close > previous 55-bar high, short when close < previous 55-bar low; hold until the 20-bar opposite channel |
#
# Every signal must be **causal** (no `shift(-1)`, no full-sample statistics, no
# `center=True`) and every one must return NaN-free lots after warm-up.
#
# **A4** — `signal_trend`, **A5** — `signal_meanrev`, **A6** — `signal_breakout`.
# (Three signals, five criteria: the extra two grade causality and direction.)

# %% [exercise] signals
# TODO: implement the three signal functions. Each returns lots (float Series).
def signal_trend(bars: pd.DataFrame, fast: int = 20, slow: int = 80,
                 lots: float = LOTS) -> pd.Series:
    """Long above the slow MA, short below. Causal, NaN-free."""
    raise NotImplementedError("implement signal_trend")


def signal_meanrev(bars: pd.DataFrame, n: int = 100, k: float = 2.0,
                   lots: float = LOTS) -> pd.Series:
    """Long at k sigma below the n-bar mean, short at k sigma above; exit at mean."""
    raise NotImplementedError("implement signal_meanrev")


def signal_breakout(bars: pd.DataFrame, entry_n: int = 55, exit_n: int = 20,
                    lots: float = LOTS) -> pd.Series:
    """Donchian breakout: enter on a new 55-bar extreme, exit on the 20-bar opposite."""
    raise NotImplementedError("implement signal_breakout")
# ---SOLUTION---
def signal_trend(bars: pd.DataFrame, fast: int = 20, slow: int = 80,
                 lots: float = LOTS) -> pd.Series:
    """Long above the slow MA, short below. Causal, NaN-free."""
    f, s = ta.SMA(bars["close"], fast), ta.SMA(bars["close"], slow)
    sig = (f > s).astype(float) - (f < s).astype(float)
    sig = sig.where(f.notna() & s.notna(), 0.0)
    return (sig * lots).rename("trend")


def signal_meanrev(bars: pd.DataFrame, n: int = 100, k: float = 2.0,
                   lots: float = LOTS) -> pd.Series:
    """Long at k sigma below the n-bar mean, short at k sigma above; exit at mean."""
    bb = ta.bollinger(bars["close"], n, k)
    pos = pd.Series(0.0, index=bars.index)
    state = 0.0
    z = bb["z"].to_numpy()
    for i in range(len(z)):
        if np.isnan(z[i]):
            state = 0.0
        elif state == 0.0:
            if z[i] <= -k:
                state = 1.0
            elif z[i] >= k:
                state = -1.0
        elif state > 0 and z[i] >= 0.0:      # long exits at the mean
            state = 0.0
        elif state < 0 and z[i] <= 0.0:      # short exits at the mean
            state = 0.0
        pos.iloc[i] = state
    return (pos * lots).rename("meanrev")


def signal_breakout(bars: pd.DataFrame, entry_n: int = 55, exit_n: int = 20,
                    lots: float = LOTS) -> pd.Series:
    """Donchian breakout: enter on a new 55-bar extreme, exit on the 20-bar opposite."""
    hi_e = bars["high"].rolling(entry_n, min_periods=entry_n).max().shift(1)
    lo_e = bars["low"].rolling(entry_n, min_periods=entry_n).min().shift(1)
    hi_x = bars["high"].rolling(exit_n, min_periods=exit_n).max().shift(1)
    lo_x = bars["low"].rolling(exit_n, min_periods=exit_n).min().shift(1)
    c = bars["close"]
    pos = pd.Series(0.0, index=bars.index)
    state = 0.0
    for i in range(len(c)):
        if np.isnan(hi_e.iloc[i]):
            state = 0.0
        elif state == 0.0:
            if c.iloc[i] > hi_e.iloc[i]:
                state = 1.0
            elif c.iloc[i] < lo_e.iloc[i]:
                state = -1.0
        elif state > 0 and c.iloc[i] < lo_x.iloc[i]:
            state = 0.0
        elif state < 0 and c.iloc[i] > hi_x.iloc[i]:
            state = 0.0
        pos.iloc[i] = state
    return (pos * lots).rename("breakout")

# %%
with guard("A4-A6"):
    s_tr = signal_trend(DATA)
    s_mr = signal_meanrev(DATA)
    s_bo = signal_breakout(DATA)

    check("A4 trend: returns lots, NaN-free after warm-up",
          lambda: isinstance(s_tr, pd.Series) and not s_tr.isna().any()
          and set(np.unique(s_tr)) <= {-LOTS, 0.0, LOTS})
    check("A5 meanrev: returns lots, NaN-free",
          lambda: isinstance(s_mr, pd.Series) and not s_mr.isna().any()
          and set(np.unique(s_mr)) <= {-LOTS, 0.0, LOTS})
    check("A6 breakout: returns lots, NaN-free",
          lambda: isinstance(s_bo, pd.Series) and not s_bo.isna().any()
          and set(np.unique(s_bo)) <= {-LOTS, 0.0, LOTS})

    check("A: all three are causal (harness on a truncated re-derivation)",
          lambda: all(no_lookahead(fn, DATA) is not False
                      for fn in (lambda d: signal_trend(d),
                                 lambda d: signal_meanrev(d),
                                 lambda d: signal_breakout(d))),
          detail="no look-ahead detected")
    check("A: each signal trades in both directions",
          lambda: all((s > 0).any() and (s < 0).any() for s in (s_tr, s_mr, s_bo)))

# %% [markdown]
# ---
# # BAND B — Cost parity (25 pts)
#
# The whole comparison is worthless if the strategies do not pay the same costs.
# Build **one** function that applies the shared `COST`, `LOTS`, `INITIAL` and the
# shared execution lag to *any* target:
#
# ```python
# run_strategy(bars, target) -> BacktestResult
# ```
#
# **Rules, all graded:**
#
# * B1: uses the module-level `COST` — never constructs its own `CostModel`
# * B2: uses `shift=1` execution (decision at close, fill at next open)
# * B3: the same `INITIAL` for every strategy
# * B4: the same date window — no trimming the warm-up differently per strategy
# * B5: costs are reported separately per component
# * B6: a **cost-free** twin run for every strategy, so gross vs net is available
#
# `run_strategy` should return the result object; `gross_twin` returns the
# zero-cost backtest of the same target.

# %% [exercise] run_strategy
# TODO: implement run_strategy(bars, target) and gross_twin(bars, target)
def run_strategy(bars: pd.DataFrame, target: pd.Series):
    """Run `target` through the shared cost model. Never override COST."""
    raise NotImplementedError("implement run_strategy")


def gross_twin(bars: pd.DataFrame, target: pd.Series):
    """The same target with every cost switched off (for gross-vs-net attribution)."""
    raise NotImplementedError("implement gross_twin")
# ---SOLUTION---
FREE = fxc.CostModel(spread_pips=0, slippage_pips=0, commission_per_lot=0,
                     swap_long=0, swap_short=0)


def run_strategy(bars: pd.DataFrame, target: pd.Series):
    """Run `target` through the shared cost model. Never override COST."""
    return fxe.backtest(bars, target, "EURUSD", COST, initial=INITIAL, shift=1)


def gross_twin(bars: pd.DataFrame, target: pd.Series):
    """The same target with every cost switched off (for gross-vs-net attribution)."""
    return fxe.backtest(bars, target, "EURUSD", FREE, initial=INITIAL, shift=1)

# %%
with guard("B1-B6"):
    r_tr = run_strategy(DATA, s_tr)
    r_mr = run_strategy(DATA, s_mr)
    r_bo = run_strategy(DATA, s_bo)
    g_tr = gross_twin(DATA, s_tr)

    check("B1: net runs charge real costs",
          lambda: all(r.stats["cost_total"] != 0 for r in (r_tr, r_mr, r_bo)))
    check("B2: execution is lagged by one bar (position != target same bar)",
          lambda: not np.allclose(r_tr.position, s_tr))
    check("B3: identical starting equity",
          lambda: all(np.isclose(r.equity.iloc[0] - r.pnl.iloc[0], INITIAL)
                      for r in (r_tr, r_mr, r_bo)))
    check("B4: identical evaluation window",
          lambda: r_tr.equity.index.equals(r_mr.equity.index)
          and r_mr.equity.index.equals(r_bo.equity.index))
    check("B5: costs reported per component",
          lambda: {"cost_spread", "cost_slippage", "cost_commission", "cost_swap"}
          <= set(r_tr.stats))
    check("B6: gross twin has zero costs and beats net",
          lambda: g_tr.stats["cost_total"] == 0.0
          and g_tr.stats["net_profit"] > r_tr.stats["net_profit"])

# %% [markdown]
# ---
# # BAND C — Metrics & attribution (30 pts)
#
# ## C1. `strategy_metrics(bars, target)` — one row per strategy
#
# Required columns (exact names):
#
# ```python
# ["strategy", "n_trades", "gross_pnl", "net_pnl", "cost_total", "cost_drag_pct",
#  "win_rate", "profit_factor", "max_dd_pct", "sharpe", "expectancy_pips",
#  "trades_per_month", "biggest_cost"]
# ```
#
# * `cost_drag_pct` = costs as a **% of gross PnL** (if gross ≤ 0, use
#   `cost / |gross|` and note it)
# * `expectancy_pips` = mean net pips per trade
# * `trades_per_month` = trades ÷ months in the window
#
# ## C2. `compare_strategies(bars, signals: dict)` — stack the rows, one strategy
# per key, sorted by `net_pnl`.
#
# ## C3. `rank_strategies(table)` — rank by a **drawdown-penalised profit factor**:
# `score = profit_factor / (1 + |max_dd_pct| / 20)`. Return the table with a
# `rank` column (1 = best) and a `score` column.
#
# The drawdown penalty matters: a strategy with PF 1.3 and a 40% drawdown is not
# obviously better than one with PF 1.15 and an 8% drawdown, and a report that
# ranks on PF alone will recommend something the reader cannot survive.

# %% [exercise] metrics
# TODO: implement strategy_metrics, compare_strategies, rank_strategies
def strategy_metrics(bars: pd.DataFrame, target: pd.Series,
                     name: str = "strategy") -> pd.Series:
    """One row of the comparison table (exact column names in the brief)."""
    raise NotImplementedError("implement strategy_metrics")


def compare_strategies(bars: pd.DataFrame, signals: dict) -> pd.DataFrame:
    """Run every signal through the shared harness; one row each, sorted by net."""
    raise NotImplementedError("implement compare_strategies")


def rank_strategies(table: pd.DataFrame) -> pd.DataFrame:
    """Add `score` and `rank` using a drawdown-penalised profit factor."""
    raise NotImplementedError("implement rank_strategies")
# ---SOLUTION---
def strategy_metrics(bars: pd.DataFrame, target: pd.Series,
                     name: str = "strategy") -> pd.Series:
    """One row of the comparison table (exact column names in the brief)."""
    net = run_strategy(bars, target)
    gross = gross_twin(bars, target)
    s = net.stats
    months = max(len(bars) / (24 * 21), 1e-9)
    trades = net.trades
    exp_pips = (float(trades["pnl"].mean()) / (LOTS * PIP * 100_000)
                if len(trades) else 0.0)
    costs = net.costs.sum()
    drag = (costs.sum() / abs(gross.stats["net_profit"]) * 100
            if gross.stats["net_profit"] else np.nan)
    return pd.Series({
        "strategy": name,
        "n_trades": int(s["n_trades"]),
        "gross_pnl": gross.stats["net_profit"],
        "net_pnl": s["net_profit"],
        "cost_total": s["cost_total"],
        "cost_drag_pct": drag,
        "win_rate": s["win_rate"],
        "profit_factor": s["profit_factor"],
        "max_dd_pct": s["max_dd_pct"],
        "sharpe": s["sharpe"],
        "expectancy_pips": exp_pips,
        "trades_per_month": len(trades) / months,
        "biggest_cost": str(costs.idxmax()),
    })


def compare_strategies(bars: pd.DataFrame, signals: dict) -> pd.DataFrame:
    """Run every signal through the shared harness; one row each, sorted by net."""
    rows = [strategy_metrics(bars, tgt, name) for name, tgt in signals.items()]
    return pd.DataFrame(rows).sort_values("net_pnl", ascending=False).reset_index(drop=True)


def rank_strategies(table: pd.DataFrame) -> pd.DataFrame:
    """Add `score` and `rank` using a drawdown-penalised profit factor."""
    out = table.copy()
    out["score"] = out["profit_factor"] / (1 + out["max_dd_pct"].abs() / 20.0)
    out["rank"] = out["score"].rank(ascending=False, method="min").astype(int)
    return out.sort_values("rank").reset_index(drop=True)

# %%
with guard("C1-C3"):
    table = compare_strategies(DATA, {"trend": s_tr, "meanrev": s_mr,
                                      "breakout": s_bo})
    ranked = rank_strategies(table)
    display(ranked.round(2))

    REQUIRED = {"strategy", "n_trades", "gross_pnl", "net_pnl", "cost_total",
                "cost_drag_pct", "win_rate", "profit_factor", "max_dd_pct",
                "sharpe", "expectancy_pips", "trades_per_month", "biggest_cost"}
    check("C1: table has exactly the required columns",
          lambda: REQUIRED <= set(table.columns), detail=str(REQUIRED - set(table.columns)))
    check("C1: one row per strategy", lambda: len(table) == 3)
    check("C1: net <= gross for every strategy",
          lambda: bool((table["net_pnl"] <= table["gross_pnl"] + 1e-9).all()))
    check("C1: cost_total equals gross - net",
          lambda: bool(np.allclose(table["cost_total"],
                                   table["gross_pnl"] - table["net_pnl"], atol=1.0)))
    check("C2: sorted by net_pnl descending",
          lambda: bool(table["net_pnl"].is_monotonic_decreasing))
    check("C3: ranks are 1..3 and scores descend",
          lambda: set(ranked["rank"]) == {1, 2, 3}
          and bool(ranked["score"].is_monotonic_decreasing))

# %% [markdown]
# ---
# # BAND D — Verdict & rigour (20 pts)
#
# ## D1. `verdict(table)` — a dict, not a sentence
#
# ```python
# {
#   "winner": str,            # strategy name, or "none"
#   "winner_pf": float,
#   "runner_up": str,
#   "all_lose": bool,         # True if every net_pnl <= 0
#   "cost_is_the_killer": bool,   # True if any strategy flips sign gross->net
#   "recommendation": str,    # one of "trade", "paper_trade", "reject"
#   "reasons": list[str],     # <= 4 strings, each citing a number
# }
# ```
#
# Rules:
# * `winner` is the top-ranked strategy **only if** its net PF > 1.0; else `"none"`
# * `recommendation`: `"trade"` if net PF ≥ 1.25 **and** |maxDD| ≤ 20;
#   `"paper_trade"` if net PF > 1.0; else `"reject"`
# * `cost_is_the_killer` is True if any strategy had `gross_pnl > 0` but
#   `net_pnl <= 0`
#
# ## D2. `robustness_check(bars, signals)` — the anti-cherry-picking test
#
# Split the data in half. Re-run the comparison on each half **separately** using
# the same parameters. Return a dict with, per strategy, whether its net PF stayed
# on the same side of 1.0 in both halves. A strategy that works in only one half
# is a coincidence, and D2 must say so.
#
# ## D3. Reproducibility — `compare_strategies` called twice must give identical
# numbers (no randomness, no time-dependence).

# %% [exercise] verdict
# TODO: implement verdict(table) and robustness_check(bars, signals)
def verdict(table: pd.DataFrame) -> dict:
    """The graded verdict dict (schema in the brief)."""
    raise NotImplementedError("implement verdict")


def robustness_check(bars: pd.DataFrame, signals: dict) -> dict:
    """Re-run on each half; report whether net PF stayed >1 in BOTH halves."""
    raise NotImplementedError("implement robustness_check")
# ---SOLUTION---
def verdict(table: pd.DataFrame) -> dict:
    """The graded verdict dict (schema in the brief)."""
    ranked = rank_strategies(table)
    top = ranked.iloc[0]
    winner = str(top["strategy"]) if top["profit_factor"] > 1.0 else "none"
    runner = str(ranked.iloc[1]["strategy"]) if len(ranked) > 1 else ""

    pf = float(top["profit_factor"])
    dd = abs(float(top["max_dd_pct"]))
    if pf >= 1.25 and dd <= 20:
        rec = "trade"
    elif pf > 1.0:
        rec = "paper_trade"
    else:
        rec = "reject"

    flipped = table[(table["gross_pnl"] > 0) & (table["net_pnl"] <= 0)]
    reasons = [
        f"best net PF {pf:.2f} with maxDD {top['max_dd_pct']:.1f}%",
        f"costs consumed {float(table['cost_total'].sum()):,.0f} USD across "
        f"three strategies",
        f"{len(flipped)} strategy(ies) flipped from gross profit to net loss "
        f"after costs",
        f"turnover ranges {float(table['trades_per_month'].min()):.1f}-"
        f"{float(table['trades_per_month'].max()):.1f} trades/month",
    ]
    return {
        "winner": winner,
        "winner_pf": pf,
        "runner_up": runner,
        "all_lose": bool((table["net_pnl"] <= 0).all()),
        "cost_is_the_killer": bool(len(flipped) > 0),
        "recommendation": rec,
        "reasons": reasons,
    }


def robustness_check(bars: pd.DataFrame, signals: dict) -> dict:
    """Re-run on each half; report whether net PF stayed >1 in BOTH halves."""
    mid = len(bars) // 2
    halves = (bars.iloc[:mid], bars.iloc[mid:])
    out = {}
    for name, tgt_fn in signals.items():
        pfs = []
        for h in halves:
            tgt = tgt_fn(h) if callable(tgt_fn) else tgt_fn.reindex(h.index).fillna(0.0)
            res = run_strategy(h, tgt)
            pfs.append(float(res.stats["profit_factor"]))
        out[name] = {
            "pf_h1": pfs[0], "pf_h2": pfs[1],
            "stable": bool((pfs[0] > 1.0) == (pfs[1] > 1.0)),
            "both_profitable": bool(pfs[0] > 1.0 and pfs[1] > 1.0),
        }
    return out

# %% [markdown]
# ---
# # THE GATE — 22 criteria

# %%
reset()

with guard("the whole notebook"):
    # ---------------- BAND A : construction (5) ----------------
    check("A4 signal_trend: lots, NaN-free, both directions",
          lambda: set(np.unique(s_tr)) <= {-LOTS, 0.0, LOTS}
          and (s_tr > 0).any() and (s_tr < 0).any())
    check("A5 signal_meanrev: lots, NaN-free, both directions",
          lambda: set(np.unique(s_mr)) <= {-LOTS, 0.0, LOTS}
          and (s_mr > 0).any() and (s_mr < 0).any())
    check("A6 signal_breakout: lots, NaN-free, both directions",
          lambda: set(np.unique(s_bo)) <= {-LOTS, 0.0, LOTS}
          and (s_bo > 0).any() and (s_bo < 0).any())
    check("A7 direction: trend signal agrees with the MA order on average",
          lambda: float((np.sign(s_tr) == np.sign(
              ta.SMA(DATA["close"], 20) - ta.SMA(DATA["close"], 80))
          ).mean()) > 0.9)
    check("A8 turnover: all three strategies actually trade",
          lambda: all(len(run_strategy(DATA, s).trades) >= 10
                      for s in (s_tr, s_mr, s_bo)))

    # ---------------- BAND B : parity (6) ----------------
    _nets = {n: run_strategy(DATA, s) for n, s in
             (("trend", s_tr), ("meanrev", s_mr), ("breakout", s_bo))}
    check("B1 shared cost model: every run charges the same components",
          lambda: all({"cost_spread", "cost_slippage", "cost_commission",
                       "cost_swap"} <= set(r.stats) for r in _nets.values()))
    check("B2 one-bar execution lag honoured",
          lambda: not np.allclose(_nets["trend"].position, s_tr))
    check("B3 identical initial equity",
          lambda: all(np.isclose(r.equity.iloc[0] - r.pnl.iloc[0], INITIAL)
                      for r in _nets.values()))
    check("B4 identical window",
          lambda: len({len(r.equity) for r in _nets.values()}) == 1)
    check("B5 commission is actually charged (ECN account)",
          lambda: all(r.stats["cost_commission"] > 0 for r in _nets.values()))
    check("B6 gross twins exist and are cost-free",
          lambda: all(gross_twin(DATA, s).stats["cost_total"] == 0.0
                      for s in (s_tr, s_mr, s_bo)))

    # ---------------- BAND C : metrics (6) ----------------
    _table = compare_strategies(DATA, {"trend": s_tr, "meanrev": s_mr,
                                       "breakout": s_bo})
    _ranked = rank_strategies(_table)
    check("C1 required columns present",
          lambda: REQUIRED <= set(_table.columns))
    check("C2 three rows, sorted by net",
          lambda: len(_table) == 3 and bool(_table["net_pnl"].is_monotonic_decreasing))
    check("C3 net = gross - costs (within rounding)",
          lambda: bool(np.allclose(_table["cost_total"],
                                   _table["gross_pnl"] - _table["net_pnl"], atol=1.0)))
    check("C4 profit factors are finite and positive",
          lambda: bool(((_table["profit_factor"] > 0)
                        & np.isfinite(_table["profit_factor"])).all()))
    check("C5 biggest_cost names a real component",
          lambda: set(_table["biggest_cost"]) <=
          {"spread", "slippage", "commission", "swap"})
    check("C6 ranking adds score and rank 1..3",
          lambda: {"score", "rank"} <= set(_ranked.columns)
          and set(_ranked["rank"]) == {1, 2, 3})

    # ---------------- BAND D : verdict (5) ----------------
    _v = verdict(_table)
    check("D1 verdict schema",
          lambda: set(_v) == {"winner", "winner_pf", "runner_up", "all_lose",
                              "cost_is_the_killer", "recommendation", "reasons"})
    check("D2 recommendation is one of three values",
          lambda: _v["recommendation"] in {"trade", "paper_trade", "reject"})
    check("D3 winner is 'none' unless net PF > 1",
          lambda: (_v["winner"] != "none") == (_v["winner_pf"] > 1.0))
    check("D4 reasons cite numbers",
          lambda: len(_v["reasons"]) >= 3
          and all(any(ch.isdigit() for ch in r) for r in _v["reasons"]))
    check("D5 reproducibility: two comparisons agree",
          lambda: compare_strategies(DATA, {"trend": s_tr, "meanrev": s_mr,
                                            "breakout": s_bo})
          .round(9).equals(_table.round(9)))

# %% [gate] W2P

# %% [markdown]
# ---
# ## Your verdict, in prose
#
# Write four sentences in the cell below:
#
# 1. **Which family won, and by how much?** (cite net PF and net PnL)
# 1. **What killed the others?** Costs, drawdown, or no edge at all — be specific
#    with the attribution table.
# 1. **Would you trade it with real money?** Your `recommendation` and why.
# 1. **What is the single experiment you'd run next** to decide whether the winner
#    is real? (Hint: it involves a half-sample and a different currency pair.)

# %% [markdown]
# ### Verdict
#
# *(your four sentences here)*

# %% [markdown]
# ---
# ## Band-by-band remediation
#
# | If you failed… | Re-read | Then |
# |----------------|---------|------|
# | **A** | W1D3 Ex 1–3 (causal indicators) | redo W1D3, then re-derive `signal_breakout` with `shift(1)` channels |
# | **B** | W2D9 Ex 1–4 (costs) | redo W2D9 Ex 4, then re-check that `run_strategy` never builds a `CostModel` |
# | **C** | W2D8 Ex 4–6 (trades, DD, Sharpe) | redo W2D8, then re-check `strategy_metrics` against a hand-built frame |
# | **D** | this notebook's D1/D2 spec | write the verdict by hand on paper first, then code it |
#
# ## What "passing" means
#
# You can take three textbook strategies, subject them to **identical** costs and
# sizing, and report honestly that — most likely — **none of them earns its keep
# after friction**. That is the correct answer for most retail FX strategies, and
# being able to demonstrate it with numbers is the skill. Week 3 is about trying
# to find something that does survive, using features rather than folklore.
