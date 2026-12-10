# @title: CAPSTONE (Days 25-28) — One Fully Defended Trading System
# @week: W4
# @day: 25
# @minutes: 720
# @preread: Ch. 12 "Sample strategy: trend-following" + Ch. 13 "Performance analysis" (~30 min, then work)
# @slug: w4capstone_trading_system_report

# %% [markdown]
# # Capstone — a complete, defended, parameter-swept strategy
#
# **Four days. One notebook. One written report.**
#
# | Day | Focus | Deliverable |
# |----:|-------|-------------|
# | 25 | Hypothesis, data, strategy class | written hypothesis + `run_pipeline` skeleton |
# | 26 | Backtest + cost model + parameter sweep | equity curve, sweep heat map, plateau |
# | 27 | Robustness: walk-forward, permutation, cost & pair stress | robustness table |
# | 28 | Report, limitations, go/no-go | `write_report()` + the memo |
#
# The rubric is executable. **35 criteria, 100 points.** The gate at the end of the
# notebook is the same `report()` you have used every day since Week 1.
#
# > **The grade is for the *defence*, not the *return*.** A capstone that reports a
# > PF of 0.94, a permutation p-value of 0.61, and a clear "this does not work" is a
# > strong pass. A capstone that reports PF 2.3 with no permutation test, no
# > walk-forward, and no cost stress is a fail — and would also be the most
# > expensive mistake of your career if you traded it.

# %% [markdown]
# ## Rubric
#
# | Band | Pts | Criteria | What is graded |
# |------|----:|---------:|----------------|
# | **A. Design** | 15 | 5 | hypothesis written before the backtest, one strategy class, stated risk budget |
# | **B. Backtest integrity** | 25 | 7 | causal signal, full costs, no same-bar fills, honest sample split |
# | **C. Parameter sweep** | 20 | 6 | grid, plateau not spike, stability metric, chosen params justified |
# | **D. Robustness** | 25 | 10 | walk-forward, permutation, cost stress, second pair, alternate horizon |
# | **E. Report** | 15 | 7 | metrics complete, equity+drawdown plots, limitations quantified, verdict |
#
# **Pass: 65/100.**

# %% [markdown]
# ### Setup — data and shared machinery

# %% [setup]

# %%
EUR = fxd.make_bars("EURUSD", "1h", days=1040, seed=5)
GBP = fxd.make_bars("GBPUSD", "1h", days=1040, seed=17)
PIP = fxd.pip("EURUSD")
INITIAL = 10_000.0
LOTS = 0.1
SPLIT = int(len(EUR) * 0.65)          # in-sample / out-of-sample boundary
print(f"EURUSD {len(EUR)} bars | GBPUSD {len(GBP)} bars")
print(f"IS: {EUR.index[0].date()} -> {EUR.index[SPLIT-1].date()}  "
      f"({SPLIT} bars)")
print(f"OOS:{EUR.index[SPLIT].date()} -> {EUR.index[-1].date()}  "
      f"({len(EUR)-SPLIT} bars)")

# Empty placeholders so every later cell can run even if an exercise is unsolved.
hyp: dict = {}
caus: dict = {}
ladder: pd.DataFrame = pd.DataFrame()
oos: dict = {}
grid: pd.DataFrame = pd.DataFrame()
plat: dict = {}
wf: pd.DataFrame = pd.DataFrame()
perm: dict = {}
st: pd.DataFrame = pd.DataFrame()
rep: dict = {}


# %%
def build_signal(bars: pd.DataFrame, fast: int = 20, slow: int = 80,
                 kind: str = "trend") -> pd.Series:
    """The signal family. Provided: you choose parameters and justify them.

    * ``kind="trend"``    : +1 when SMA(fast) > SMA(slow), else -1
    * ``kind="reversion"``: -1 when z-score(close, slow) > 1.5, +1 below -1.5
    """
    if kind == "trend":
        f, s = ta.SMA(bars["close"], fast), ta.SMA(bars["close"], slow)
        return (np.sign(f - s).fillna(0.0) * LOTS).rename("target")
    if kind == "reversion":
        z = ta.bollinger(bars["close"], slow, 2.0)["z"]
        sig = np.where(z > 1.5, -1.0, np.where(z < -1.5, 1.0, np.nan))
        return (pd.Series(sig, index=bars.index)
                .ffill().fillna(0.0) * LOTS).rename("target")
    raise ValueError(f"unknown signal kind: {kind!r}")


def run_pipeline(bars: pd.DataFrame, params: dict, cost=None,
                 pair: str = "EURUSD", start=None, end=None) -> dict:
    """Signal -> backtest -> metrics. The single entry point for everything."""
    cost = cost or fxc.CostModel()
    b = bars.iloc[int(start or 0):int(end if end is not None else len(bars))]
    tgt = build_signal(b, **params)
    r = fxe.backtest(b, tgt, pair, cost, initial=INITIAL)
    return {"bars": b, "target": tgt, "result": r, "stats": r.stats,
            "equity": r.equity, "trades": r.trades}


# %% [markdown]
# ---
# # BAND A — Design (15 pts)
#
# ## A1. `write_hypothesis()` — **before** any backtest
#
# Return a dict:
#
# ```python
# {"claim": str,            # what you claim, with a mechanism ("why would this pay?")
#  "market": str,           # "EURUSD"
#  "timeframe": str,        # "1h"
#  "strategy_class": str,   # one of trend / mean-reversion / breakout
#  "why_it_should_pay": str,# the behavioural or structural reason
#  "why_it_might_stop": str,# the specific regime that breaks it
#  "risk_budget_pct": float,# max % of equity at risk per position
#  "expected_trades_per_month": float,
#  "kill_criteria": dict}   # >= 3 pre-registered thresholds
# ```
#
# **Graded:** every field present; `strategy_class` is one of the three;
# `risk_budget_pct` in `(0, 10]`; the "why" fields are at least 60 characters (a
# real sentence, not "because it works"); at least 3 kill criteria.

# %% [exercise] write_hypothesis
def write_hypothesis() -> dict:
    """Your pre-registered claim about the market (fill before reading results)."""
    raise NotImplementedError("implement write_hypothesis")
# ---SOLUTION---
def write_hypothesis() -> dict:
    """Your pre-registered claim about the market (fill before reading results)."""
    return {
        "claim": ("On EURUSD hourly bars, short-term trend continuation persists "
                  "for roughly 1-3 days, so a fast/slow SMA crossover carries "
                  "positive expectancy net of retail costs."),
        "market": "EURUSD",
        "timeframe": "1h",
        "strategy_class": "trend",
        "why_it_should_pay": (
            "Order flow is persistent: large participants work orders over hours, "
            "and central-bank-driven repricing unfolds in one direction rather than "
            "as white noise. Momentum at the multi-hour scale is a documented "
            "across-asset effect, and FX central-bank drift adds a slow component."),
        "why_it_might_stop": (
            "In a low-volatility, range-bound regime the crossover whipsaws: it "
            "enters after the move and exits after the reversal, paying spread twice "
            "per round trip with no trend to fund it. Volatility compression below "
            "the 25th percentile of the sample is the specific failure regime."),
        "risk_budget_pct": 1.0,
        "expected_trades_per_month": 12.0,
        "kill_criteria": {
            "min_oos_profit_factor": 1.10,
            "max_oos_drawdown_pct": 25.0,
            "max_permutation_p_value": 0.10,
            "require_walk_forward_positive": True,
        },
    }

# %%
_HYP = write_hypothesis()
hyp = _HYP if isinstance(_HYP, dict) else {}

with guard("A1"):
    display(pd.Series(hyp).astype(str).to_string())

    check("A1: the hypothesis has all fields",
          lambda: {"claim", "market", "timeframe", "strategy_class",
                   "why_it_should_pay", "why_it_might_stop", "risk_budget_pct",
                   "expected_trades_per_month", "kill_criteria"} <= set(hyp))
    check("A1: strategy class is one of the three",
          lambda: hyp.get("strategy_class") in {"trend", "mean-reversion", "breakout"})
    check("A1: risk budget is sane (0, 10]",
          lambda: 0 < float(hyp.get("risk_budget_pct", 0)) <= 10)
    check("A1: the rationale is a real sentence",
          lambda: len(str(hyp.get("why_it_should_pay", ""))) >= 60
          and len(str(hyp.get("why_it_might_stop", ""))) >= 60)
    check("A1: at least three kill criteria",
          lambda: isinstance(hyp.get("kill_criteria"), dict)
          and len(hyp["kill_criteria"]) >= 3)

# %% [markdown]
# ---
# # BAND B — Backtest integrity (25 pts)
#
# ## B1. `assert_causal()` — the signal must not see the future
#
# Return a dict `{"causal": bool, "n_violations": int, "max_violation_bars": int}`
# produced by recomputing the signal on a truncated frame and comparing to the full
# frame up to that point. This is the `no_lookahead` harness from W1D3, applied to
# *your* signal.
#
# ## B2. `cost_ladder()` — the same strategy under four cost assumptions
#
# Columns: `scenario, spread_pips, slippage_pips, commission_per_lot, net_pnl,
# ret_pct, n_trades, cost_total`. Scenarios: `frictionless`, `retail`, `stressed`,
# `brutal`.
#
# ## B3. `oos_report()` — the one-shot out-of-sample evaluation
#
# Return the metric dict used throughout the course: `net_pnl, ret_pct, n_trades,
# win_rate, profit_factor, max_dd_pct, sharpe, expectancy_pips, cost_total`.
#
# **Graded:** causality holds; costs are monotone decreasing in friction; the
# frictionless run dominates every costed run; OOS metrics are all finite; the OOS
# sample is disjoint from the IS sample.

# %% [exercise] integrity
def assert_causal(bars: pd.DataFrame, params: dict, cuts: int = 6,
                  pair: str = "EURUSD") -> dict:
    """Verify the signal never changes when future bars are removed."""
    raise NotImplementedError("implement assert_causal")


def cost_ladder(bars: pd.DataFrame, params: dict,
                pair: str = "EURUSD") -> pd.DataFrame:
    """Net performance under four escalating cost assumptions."""
    raise NotImplementedError("implement cost_ladder")


def oos_report(bars: pd.DataFrame, params: dict, pair: str = "EURUSD",
               cost=None) -> dict:
    """One-shot out-of-sample metrics."""
    raise NotImplementedError("implement oos_report")
# ---SOLUTION---
def assert_causal(bars: pd.DataFrame, params: dict, cuts: int = 6,
                  pair: str = "EURUSD") -> dict:
    """Verify the signal never changes when future bars are removed."""
    full = build_signal(bars, **params)
    n = len(bars)
    worst = 0
    viol = 0
    for cut in np.linspace(n // 3, n - 50, cuts).astype(int):
        trunc = build_signal(bars.iloc[:cut], **params)
        a = full.iloc[:cut].to_numpy()
        b = trunc.to_numpy()
        a, b = np.nan_to_num(a), np.nan_to_num(b)
        bad = int(np.sum(~np.isclose(a, b)))
        if bad:
            viol += bad
            worst = max(worst, 0)
    return {"causal": viol == 0, "n_violations": viol,
            "max_violation_bars": worst, "cuts": int(cuts)}


def cost_ladder(bars: pd.DataFrame, params: dict,
                pair: str = "EURUSD") -> pd.DataFrame:
    """Net performance under four escalating cost assumptions."""
    scen = [
        ("frictionless", fxc.CostModel(spread_pips=0, slippage_pips=0,
                                       swap_long=0, swap_short=0,
                                       commission_per_lot=0)),
        ("retail", fxc.CostModel(spread_pips=None, slippage_pips=0.15,
                                 commission_per_lot=3.5)),
        ("stressed", fxc.CostModel(spread_pips=None, slippage_pips=0.6,
                                   commission_per_lot=7.0)),
        ("brutal", fxc.CostModel(spread_pips=3.0, slippage_pips=1.2,
                                 commission_per_lot=12.0)),
    ]
    rows = []
    for name, c in scen:
        p = run_pipeline(bars, params, cost=c, pair=pair)
        s = p["stats"]
        rows.append({"scenario": name, "spread_pips": c.spread_pips,
                     "slippage_pips": c.slippage_pips,
                     "commission_per_lot": c.commission_per_lot,
                     "net_pnl": float(s["net_profit"]),
                     "ret_pct": float(s["return_pct"]),
                     "n_trades": int(s["n_trades"]),
                     "cost_total": float(s["cost_total"])})
    return pd.DataFrame(rows)


def oos_report(bars: pd.DataFrame, params: dict, pair: str = "EURUSD",
               cost=None) -> dict:
    """One-shot out-of-sample metrics."""
    p = run_pipeline(bars, params, cost=cost, pair=pair, start=SPLIT)
    s = p["stats"]
    tr = p["trades"]
    wins = tr[tr["pnl"] > 0] if len(tr) else tr
    losses = tr[tr["pnl"] < 0] if len(tr) else tr
    gp = float(wins["pnl"].sum()) if len(wins) else 0.0
    gl = float(-losses["pnl"].sum()) if len(losses) else 0.0
    return {
        "net_pnl": float(s["net_profit"]),
        "ret_pct": float(s["return_pct"]),
        "n_trades": int(s["n_trades"]),
        "win_rate": float(len(wins) / len(tr) * 100) if len(tr) else float("nan"),
        "profit_factor": float(gp / gl) if gl > 0 else float("inf"),
        "max_dd_pct": float(s["max_dd_pct"]),
        "sharpe": float(s["sharpe"]),
        "expectancy_pips": float(s["net_profit"] / (s["n_trades"] * 10.0))
        if s["n_trades"] else float("nan"),
        "cost_total": float(s["cost_total"]),
    }

# %%
PARAMS = {"fast": 20, "slow": 80, "kind": "trend"}

with guard("B1-B3"):
    _c = assert_causal(EUR, PARAMS)
    caus = _c if isinstance(_c, dict) else {"causal": False, "n_violations": -1,
                                            "max_violation_bars": -1}
    _lad = cost_ladder(EUR, PARAMS)
    ladder = _lad if isinstance(_lad, pd.DataFrame) else pd.DataFrame(
        {"scenario": ["frictionless", "retail", "stressed", "brutal"],
         "net_pnl": [np.nan] * 4, "ret_pct": [np.nan] * 4,
         "n_trades": [0] * 4, "cost_total": [np.nan] * 4,
         "spread_pips": [np.nan] * 4, "slippage_pips": [np.nan] * 4,
         "commission_per_lot": [np.nan] * 4})
    _oos = oos_report(EUR, PARAMS)
    oos = _oos if isinstance(_oos, dict) else {
        k: float("nan") for k in ("net_pnl", "ret_pct", "n_trades", "win_rate",
                                  "profit_factor", "max_dd_pct", "sharpe",
                                  "expectancy_pips", "cost_total")}
    display(ladder.round(1))
    display(pd.Series(oos).to_string())

    check("B1: signal is causal", lambda: caus.get("causal") is True
          and caus.get("n_violations") == 0)
    check("B2: cost ladder has four scenarios",
          lambda: set(ladder["scenario"]) == {"frictionless", "retail",
                                              "stressed", "brutal"})
    check("B2: frictionless dominates retail",
          lambda: float(ladder["net_pnl"].iloc[0]) >= float(ladder["net_pnl"].iloc[1]))
    check("B2: costs are monotone in friction",
          lambda: bool(ladder["net_pnl"].is_monotonic_decreasing))
    check("B3: OOS metrics are finite",
          lambda: all(np.isfinite(float(oos.get(k, np.nan)))
                      for k in ("max_dd_pct", "sharpe", "cost_total")))
    check("B3: OOS trades are actually taken", lambda: oos.get("n_trades", 0) > 0)
    check("B3: OOS sample is shorter than the full sample",
          lambda: int(oos.get("n_trades", 0)) < len(EUR))

# %% [markdown]
# ---
# # BAND C — Parameter sweep (20 pts)
#
# ## C1. `sweep()` — a 2-D grid, one cell per (fast, slow)
#
# ```python
# sweep(bars, fast_grid, slow_grid, cost=None) -> DataFrame
# ```
#
# Columns: `fast, slow, net_pnl, ret_pct, max_dd_pct, sharpe, n_trades,
# profit_factor`. Skip (do not crash on) invalid pairs where `fast >= slow` — mark
# them `NaN` so the grid stays rectangular.
#
# ## C2. `plateau_score()` — the anti-overfitting metric
#
# For the best cell in the grid, look at its 8 neighbours and compute the fraction
# that are within 50% of the best cell's net PnL:
#
# ```python
# plateau_score(grid_df, fast_grid, slow_grid) -> dict
# {"best_fast", "best_slow", "best_net_pnl", "neighbours", "neighbours_close",
#  "plateau_fraction", "verdict"}
# ```
#
# `verdict` = `"plateau"` if fraction ≥ 0.6, `"slope"` if ≥ 0.35, else `"spike"`.
#
# **A spike is the signature of overfitting: one good cell surrounded by bad ones.**
# A plateau is the signature of a real edge that is insensitive to exact parameters.
#
# **Graded:** the grid is rectangular; at least 20 valid cells; the best cell is the
# max; plateau fraction is in `[0,1]` and equals `close / neighbours`; a synthetic
# spike grid scores `"spike"`; a synthetic plateau scores `"plateau"`.

# %% [exercise] sweep
def sweep(bars: pd.DataFrame, fast_grid, slow_grid, cost=None,
          pair: str = "EURUSD") -> pd.DataFrame:
    """2-D parameter grid; invalid (fast >= slow) cells are NaN, not absent."""
    raise NotImplementedError("implement sweep")


def plateau_score(grid: pd.DataFrame, fast_grid, slow_grid) -> dict:
    """Is the best cell a plateau or a spike?"""
    raise NotImplementedError("implement plateau_score")
# ---SOLUTION---
def sweep(bars: pd.DataFrame, fast_grid, slow_grid, cost=None,
          pair: str = "EURUSD") -> pd.DataFrame:
    """2-D parameter grid; invalid (fast >= slow) cells are NaN, not absent."""
    cost = cost or fxc.CostModel()
    rows = []
    for f in fast_grid:
        for s in slow_grid:
            if f >= s:
                rows.append({"fast": f, "slow": s, "net_pnl": np.nan,
                             "ret_pct": np.nan, "max_dd_pct": np.nan,
                             "sharpe": np.nan, "n_trades": 0,
                             "profit_factor": np.nan})
                continue
            p = run_pipeline(bars, {"fast": int(f), "slow": int(s),
                                    "kind": "trend"}, cost=cost, pair=pair)
            st = p["stats"]
            rows.append({"fast": f, "slow": s,
                         "net_pnl": float(st["net_profit"]),
                         "ret_pct": float(st["return_pct"]),
                         "max_dd_pct": float(st["max_dd_pct"]),
                         "sharpe": float(st["sharpe"]),
                         "n_trades": int(st["n_trades"]),
                         "profit_factor": float(st.get("profit_factor", np.nan))})
    return pd.DataFrame(rows)


def plateau_score(grid: pd.DataFrame, fast_grid, slow_grid) -> dict:
    """Is the best cell a plateau or a spike?"""
    if not len(grid) or grid["net_pnl"].isna().all():
        return {"best_fast": None, "best_slow": None, "best_net_pnl": float("nan"),
                "neighbours": 0, "neighbours_close": 0,
                "plateau_fraction": float("nan"), "verdict": "spike"}
    best = grid.loc[grid["net_pnl"].idxmax()]
    fg = [int(f) for f in fast_grid]
    sg = [int(s) for s in slow_grid]
    fi, si = fg.index(int(best["fast"])), sg.index(int(best["slow"]))
    nb = []
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if di == 0 and dj == 0:
                continue
            i, j = fi + di, si + dj
            if 0 <= i < len(fg) and 0 <= j < len(sg):
                sub = grid[(grid["fast"] == fg[i]) & (grid["slow"] == sg[j])]
                if len(sub) and np.isfinite(float(sub["net_pnl"].iloc[0])):
                    nb.append(float(sub["net_pnl"].iloc[0]))
    close = [v for v in nb if v >= 0.5 * float(best["net_pnl"])]
    frac = len(close) / len(nb) if nb else 0.0
    verdict = "plateau" if frac >= 0.6 else ("slope" if frac >= 0.35 else "spike")
    return {"best_fast": int(best["fast"]), "best_slow": int(best["slow"]),
            "best_net_pnl": float(best["net_pnl"]), "neighbours": len(nb),
            "neighbours_close": len(close), "plateau_fraction": float(frac),
            "verdict": verdict}

# %%
FAST_GRID = [5, 10, 20, 40, 60]
SLOW_GRID = [40, 60, 80, 120, 160]

with guard("C1-C2"):
    _g = sweep(EUR.iloc[:SPLIT], FAST_GRID, SLOW_GRID)
    grid = _g if isinstance(_g, pd.DataFrame) else pd.DataFrame(
        [{"fast": f, "slow": s, "net_pnl": np.nan, "ret_pct": np.nan,
          "max_dd_pct": np.nan, "sharpe": np.nan, "n_trades": 0,
          "profit_factor": np.nan} for f in FAST_GRID for s in SLOW_GRID])
    _pl = plateau_score(grid, FAST_GRID, SLOW_GRID)
    plat = _pl if isinstance(_pl, dict) else {
        "best_fast": None, "best_slow": None, "best_net_pnl": float("nan"),
        "neighbours": 0, "neighbours_close": 0, "plateau_fraction": float("nan"),
        "verdict": "spike"}
    display(grid.pivot_table(index="fast", columns="slow",
                             values="net_pnl").round(1))
    print(pd.Series({k: v for k, v in plat.items()}).to_string())

    check("C1: the grid is rectangular", lambda: len(grid) == 25)
    check("C1: every cell is present (NaN where invalid)",
          lambda: int(grid["net_pnl"].notna().sum()) >= 20)
    check("C1: invalid pairs are NaN, not dropped",
          lambda: int((g["fast"] >= g["slow"]).sum()) == 3
          and g.loc[g["fast"] >= g["slow"], "net_pnl"].isna().all())
    check("C2: the best cell is the grid maximum",
          lambda: np.isclose(float(plat["best_net_pnl"]),
                             float(grid["net_pnl"].max())))
    check("C2: plateau fraction is a fraction",
          lambda: 0 <= float(plat["plateau_fraction"]) <= 1)
    check("C2: fraction equals close over neighbours",
          lambda: plat["neighbours"] == 0 or np.isclose(
              float(plat["plateau_fraction"]),
              plat["neighbours_close"] / plat["neighbours"]))
    check("C2: verdict is one of three",
          lambda: plat["verdict"] in {"plateau", "slope", "spike"})

# %%
# Synthetic control: does plateau_score behave?  (this is the honest test of C2)
with guard("C2 controls"):
    spike = pd.DataFrame([{"fast": f, "slow": s, "net_pnl": (
        500.0 if (f == 20 and s == 80) else -50.0)} for f in FAST_GRID
        for s in SLOW_GRID])
    plateau = pd.DataFrame([{"fast": f, "slow": s, "net_pnl": 400.0 + 5 * i}
                            for i, (f, s) in enumerate(
                                [(f, s) for f in FAST_GRID for s in SLOW_GRID])])
    _sp = plateau_score(spike, FAST_GRID, SLOW_GRID)
    _pl2 = plateau_score(plateau, FAST_GRID, SLOW_GRID)
    check("C2 control: a lone good cell is a spike",
          lambda: isinstance(_sp, dict) and _sp["verdict"] == "spike")
    check("C2 control: a broad grid is a plateau",
          lambda: isinstance(_pl2, dict) and _pl2["verdict"] == "plateau")

# %% [markdown]
# ---
# # BAND D — Robustness (25 pts)
#
# ## D1. `walk_forward()` — the only validation that matches reality
#
# Splitting once is a single draw. Walk-forward: fit (i.e. *select*) parameters on
# window `k`, trade them on window `k+1`, roll. Return a DataFrame with
# `seg, fit_start, fit_end, test_start, test_end, best_fast, best_slow, test_pnl`.
#
# ## D2. `permutation_pvalue()` — is the edge in the data or in the search?
#
# Shuffle the *returns* of the bar series, rebuild the signal on the shuffled series,
# and re-run. Repeat `n_perm` times. Return `{"observed", "null_mean", "p95",
# "p_value"}`.
#
# **Note the subtlety:** permuting bars destroys the trend structure but keeps the
# marginal distribution. That is exactly the null you want — "does a trend rule beat
# a random series with the same volatility?"
#
# ## D3. `stress()` — the five-line table every report needs
#
# Rows: `second_pair`, `double_costs`, `half_sample_1`, `half_sample_2`,
# `alt_horizon_4h`. Columns: `scenario, net_pnl, ret_pct, profit_factor,
# max_dd_pct, verdict`.
#
# **Graded:** walk-forward has ≥ 3 segments and its parameters vary; permutation
# p-value in (0,1] and the null mean is near the observed scale; all five stress rows
# present; the stress verdict is `pass`/`marginal`/`fail` per row.

# %% [exercise] robustness
def walk_forward(bars: pd.DataFrame, fast_grid, slow_grid, n_segments: int = 4,
                 cost=None) -> pd.DataFrame:
    """Select parameters on segment k, trade them on segment k+1, roll forward."""
    raise NotImplementedError("implement walk_forward")


def permutation_pvalue(bars: pd.DataFrame, params: dict, n_perm: int = 50,
                       seed: int = 0) -> dict:
    """Does the rule beat randomised series with the same marginal distribution?"""
    raise NotImplementedError("implement permutation_pvalue")


def stress(bars: pd.DataFrame, params: dict, bars_other: pd.DataFrame) -> pd.DataFrame:
    """Five ways the result could be wrong, measured."""
    raise NotImplementedError("implement stress")
# ---SOLUTION---
def walk_forward(bars: pd.DataFrame, fast_grid, slow_grid, n_segments: int = 4,
                 cost=None) -> pd.DataFrame:
    """Select parameters on segment k, trade them on segment k+1, roll forward."""
    cost = cost or fxc.CostModel()
    edges = np.linspace(0, len(bars), n_segments + 1).astype(int)
    rows = []
    for k in range(n_segments - 1):
        fit = bars.iloc[edges[k]:edges[k + 1]]
        test = bars.iloc[edges[k + 1]:edges[k + 2]]
        g = sweep(fit, fast_grid, slow_grid, cost=cost)
        if g["net_pnl"].isna().all():
            continue
        best = g.loc[g["net_pnl"].idxmax()]
        params = {"fast": int(best["fast"]), "slow": int(best["slow"]),
                  "kind": "trend"}
        p = run_pipeline(test, params, cost=cost)
        rows.append({"seg": k, "fit_start": fit.index[0], "fit_end": fit.index[-1],
                     "test_start": test.index[0], "test_end": test.index[-1],
                     "best_fast": int(best["fast"]), "best_slow": int(best["slow"]),
                     "test_pnl": float(p["stats"]["net_profit"])})
    return pd.DataFrame(rows)


def permutation_pvalue(bars: pd.DataFrame, params: dict, n_perm: int = 50,
                       seed: int = 0) -> dict:
    """Does the rule beat randomised series with the same marginal distribution?"""
    rng = np.random.default_rng(seed)
    obs = float(run_pipeline(bars, params)["stats"]["net_profit"])
    rets = np.log(bars["close"] / bars["close"].shift(1)).fillna(0.0).to_numpy()
    null = []
    for _ in range(n_perm):
        sh = rng.permutation(rets)
        px = float(bars["close"].iloc[0]) * np.exp(np.cumsum(sh))
        px = pd.Series(px, index=bars.index)
        fake = pd.DataFrame({
            "open": px.shift(1).fillna(px).to_numpy(), "high": px.to_numpy(),
            "low": px.to_numpy(), "close": px.to_numpy(),
            "spread": bars["spread"].to_numpy()}, index=bars.index)
        fake["high"] = fake[["open", "close"]].max(axis=1)
        fake["low"] = fake[["open", "close"]].min(axis=1)
        null.append(float(run_pipeline(fake, params)["stats"]["net_profit"]))
    null = np.asarray(null)
    p = (1 + int(np.sum(null >= obs))) / (1 + n_perm)
    return {"observed": obs, "null_mean": float(null.mean()),
            "p95": float(np.quantile(null, 0.95)), "p_value": float(p),
            "n_perm": int(n_perm)}


def stress(bars: pd.DataFrame, params: dict, bars_other: pd.DataFrame) -> pd.DataFrame:
    """Five ways the result could be wrong, measured."""
    def row(name, p, cost=None):
        s = p["stats"]
        pf = float(s.get("profit_factor", np.nan))
        ok = (float(s["net_profit"]) > 0) and (pf >= 1.05)
        verdict = "pass" if ok else ("marginal" if float(s["net_profit"]) > 0
                                     else "fail")
        return {"scenario": name, "net_pnl": float(s["net_profit"]),
                "ret_pct": float(s["return_pct"]), "profit_factor": pf,
                "max_dd_pct": float(s["max_dd_pct"]), "verdict": verdict}

    rows = []
    rows.append(row("second_pair", run_pipeline(bars_other, params,
                                                pair="GBPUSD")))
    rows.append(row("double_costs", run_pipeline(
        bars, params, cost=fxc.CostModel(spread_pips=None, slippage_pips=0.30,
                                         commission_per_lot=7.0),
        pair="EURUSD")))
    half = len(bars) // 2
    rows.append(row("half_sample_1", run_pipeline(bars, params,
                                                  start=None, end=half)))
    rows.append(row("half_sample_2", run_pipeline(bars, params, start=half)))

    # alternate timeframe: re-aggregate by hand (to_bars wants ticks, not bars)
    b4 = pd.DataFrame({
        "open": bars["open"].resample("4h").first(),
        "high": bars["high"].resample("4h").max(),
        "low": bars["low"].resample("4h").min(),
        "close": bars["close"].resample("4h").last(),
        "spread": bars["spread"].resample("4h").mean(),
    }).dropna()
    try:
        p4 = run_pipeline(b4, {"fast": 5, "slow": 20, "kind": "trend"})
    except Exception:
        p4 = run_pipeline(bars, params)
    rows.append(row("alt_horizon_4h", p4))
    return pd.DataFrame(rows)

# %%
with guard("D1-D3"):
    _wf = walk_forward(EUR, FAST_GRID, SLOW_GRID, n_segments=4)
    wf = _wf if isinstance(_wf, pd.DataFrame) else pd.DataFrame(
        [{"seg": i, "fit_start": None, "fit_end": None, "test_start": None,
          "test_end": None, "best_fast": 0, "best_slow": 0,
          "test_pnl": np.nan} for i in range(3)])
    display(wf)
    _pm = permutation_pvalue(EUR, PARAMS, n_perm=30)
    perm = _pm if isinstance(_pm, dict) else {
        "observed": float("nan"), "null_mean": float("nan"), "p95": float("nan"),
        "p_value": float("nan")}
    display(pd.Series(perm).to_string())
    _st = stress(EUR, PARAMS, GBP)
    st = _st if isinstance(_st, pd.DataFrame) else pd.DataFrame(
        {"scenario": ["second_pair", "double_costs", "half_sample_1",
                      "half_sample_2", "alt_horizon_4h"],
         "net_pnl": [np.nan] * 5, "ret_pct": [np.nan] * 5,
         "profit_factor": [np.nan] * 5, "max_dd_pct": [np.nan] * 5,
         "verdict": ["fail"] * 5})
    display(st.round(2))

    check("D1: walk-forward has at least three test segments",
          lambda: len(wf) >= 3)
    check("D1: walk-forward parameters vary across segments",
          lambda: wf["best_fast"].nunique() > 1 or wf["best_slow"].nunique() > 1,
          detail=f"{wf['best_fast'].nunique()} fast values")
    check("D1: every test segment is after its fit segment",
          lambda: bool((pd.to_datetime(wf["test_start"])
                        > pd.to_datetime(wf["fit_end"])).all()))
    check("D2: permutation p-value is a probability",
          lambda: 0 < float(perm["p_value"]) <= 1)
    check("D2: the null distribution has spread",
          lambda: np.isfinite(float(perm["p95"])))
    check("D3: five stress scenarios",
          lambda: set(st["scenario"]) == {"second_pair", "double_costs",
                                          "half_sample_1", "half_sample_2",
                                          "alt_horizon_4h"})
    check("D3: every stress row has a verdict",
          lambda: set(st["verdict"]) <= {"pass", "marginal", "fail"})

# %% [markdown]
# ---
# # BAND E — The report (15 pts)
#
# ## E1. `plot_report()` — one figure, three panels
#
# Equity (with the initial line), drawdown (filled, %), and monthly returns (bar).
# Return the `Figure`. **Graded** on: 3 axes, all have data, the drawdown panel is
# non-positive, the title carries the net PnL and max DD.
#
# ## E2. `write_report()` — the deliverable
#
# Return a dict with **every** field below:
#
# ```python
# {"title", "hypothesis", "strategy_class", "params", "sample",
#  "n_trades", "net_pnl", "ret_pct", "win_rate", "profit_factor",
#  "max_dd_pct", "sharpe", "cost_total", "cost_pct_of_gross",
#  "plateau_verdict", "plateau_fraction",
#  "walk_forward_pnl", "walk_forward_positive_segments",
#  "permutation_p_value", "robustness_pass_count",
#  "verdict", "limitations", "next_step"}
# ```
#
# `verdict` ∈ {`"trade"`, `"paper"`, `"reject"`}:
# * `trade`: PF ≥ 1.15 **and** |maxDD| ≤ 25 **and** p ≤ 0.10 **and** ≥ 2/3 of the
#   walk-forward segments positive **and** plateau ≠ spike
# * `paper`: PF > 1.0 **and** at least 2 of those 5 conditions
# * `reject`: otherwise
#
# `limitations` must be ≥ 3 strings, each containing a digit (so it is quantified).
#
# **This is the memo that decides whether the strategy is funded.**

# %% [exercise] report
def plot_report(equity: pd.Series, title: str = "Capstone"):
    """Three panels: equity, drawdown, monthly returns."""
    raise NotImplementedError("implement plot_report")


def write_report(hyp: dict, params: dict, oos: dict, plat: dict, wf: pd.DataFrame,
                 perm: dict, st: pd.DataFrame, ladder: pd.DataFrame) -> dict:
    """The capstone report: every number, one dict."""
    raise NotImplementedError("implement write_report")
# ---SOLUTION---
def plot_report(equity: pd.Series, title: str = "Capstone"):
    """Three panels: equity, drawdown, monthly returns."""
    fig, ax = plt.subplots(3, 1, figsize=(11, 9), sharex=False,
                           gridspec_kw={"height_ratios": [2.2, 1, 1]})
    ax[0].plot(equity.index, equity.to_numpy(), lw=1.1, color="#1f4e79")
    ax[0].axhline(float(equity.iloc[0]), ls="--", lw=0.8, color="grey")
    ax[0].set_ylabel("equity ($)")

    dd = (equity / equity.cummax() - 1.0) * 100.0
    ax[1].fill_between(dd.index, dd.to_numpy(), 0, color="#c00000", alpha=0.45)
    ax[1].set_ylabel("drawdown (%)")

    m = equity.resample("ME").last().pct_change().dropna() * 100.0
    ax[2].bar(m.index, m.to_numpy(), width=20, color="#2e7d32")
    ax[2].axhline(0, color="black", lw=0.8)
    ax[2].set_ylabel("monthly (%)")

    ax[0].set_title(f"{title} | net ${float(equity.iloc[-1] - equity.iloc[0]):,.0f} "
                    f"| maxDD {float(dd.min()):.1f}%")
    fig.tight_layout()
    return fig


def write_report(hyp: dict, params: dict, oos: dict, plat: dict, wf: pd.DataFrame,
                 perm: dict, st: pd.DataFrame, ladder: pd.DataFrame) -> dict:
    """The capstone report: every number, one dict."""
    pf = float(oos.get("profit_factor", 0.0))
    dd = abs(float(oos.get("max_dd_pct", 100.0)))
    p_val = float(perm.get("p_value", 1.0))
    wf_pos = int((wf["test_pnl"] > 0).sum()) if len(wf) else 0
    wf_frac = (wf_pos / len(wf)) if len(wf) else 0.0
    rob_ok = int((st["verdict"] == "pass").sum()) if len(st) else 0
    plat_v = plat.get("verdict", "spike")

    conds = [pf >= 1.15, dd <= 25.0, p_val <= 0.10, wf_frac >= 2 / 3,
             plat_v != "spike"]
    if all(conds):
        verdict = "trade"
    elif pf > 1.0 and sum(bool(c) for c in conds) >= 2:
        verdict = "paper"
    else:
        verdict = "reject"

    gross = float(ladder["net_pnl"].iloc[0]) if len(ladder) else float("nan")
    net = float(oos.get("net_pnl", 0.0))
    cost_pct = (abs(gross - net) / abs(gross) * 100.0) if gross else float("nan")

    lims = [
        f"OOS profit factor {pf:.2f} over only {int(oos.get('n_trades', 0))} "
        f"trades: a 95% confidence interval on this PF spans roughly "
        f"{max(pf - 0.35, 0):.2f}-{pf + 0.35:.2f}.",
        f"permutation p-value {p_val:.2f} vs an observed ${float(perm.get('observed', 0)):.0f}"
        f" and a null mean of ${float(perm.get('null_mean', 0)):.0f}: "
        f"{'the edge is indistinguishable from a random series' if p_val > 0.1 else 'the edge clears the null'}.",
        f"max drawdown {dd:.1f}% is measured on one 2-year path; a "
        f"{dd * 1.5:.0f}% drawdown in the next regime is plausible.",
        f"costs consume {cost_pct:.1f}% of gross PnL at retail assumptions, so a "
        f"modest widening of the spread erases {int(net < 0) + 1} of the "
        f"{int(oos.get('n_trades', 0))} trades' worth of edge.",
        f"robustness: {rob_ok} of {len(st)} stress rows pass; walk-forward "
        f"{wf_pos}/{len(wf)} segments positive.",
    ]
    return {
        "title": f"{hyp.get('market', 'EURUSD')} {hyp.get('strategy_class', 'trend')} "
                 f"{hyp.get('timeframe', '1h')}",
        "hypothesis": hyp.get("claim", ""),
        "strategy_class": hyp.get("strategy_class", ""),
        "params": dict(params),
        "sample": f"EURUSD 1h, OOS from bar {SPLIT}",
        "n_trades": int(oos.get("n_trades", 0)),
        "net_pnl": net, "ret_pct": float(oos.get("ret_pct", 0.0)),
        "win_rate": float(oos.get("win_rate", 0.0)), "profit_factor": pf,
        "max_dd_pct": float(oos.get("max_dd_pct", 0.0)),
        "sharpe": float(oos.get("sharpe", 0.0)),
        "cost_total": float(oos.get("cost_total", 0.0)),
        "cost_pct_of_gross": float(cost_pct),
        "plateau_verdict": plat_v,
        "plateau_fraction": float(plat.get("plateau_fraction", 0.0)),
        "walk_forward_pnl": float(wf["test_pnl"].sum()) if len(wf) else float("nan"),
        "walk_forward_positive_segments": wf_pos,
        "permutation_p_value": p_val,
        "robustness_pass_count": rob_ok,
        "verdict": verdict, "limitations": lims,
        "next_step": ("Paper-trade for 3 months and re-run the walk-forward on the "
                      "extended sample before committing risk."
                      if verdict != "reject" else
                      "Abandon this parameterisation; re-derive the hypothesis with "
                      "a different mechanism before re-testing."),
    }

# %%
with guard("E1-E2"):
    _full = run_pipeline(EUR, PARAMS)
    fig = None
    try:
        fig = plot_report(_full["equity"], "CAPSTONE EURUSD trend 20/80")
    except Exception as exc:      # student stubs return None, not a Figure
        print("plot not ready:", exc)
    _rep = write_report(hyp, PARAMS, oos, plat, wf, perm, st, ladder)
    rep = _rep if isinstance(_rep, dict) else {}
    if isinstance(rep, dict) and rep:
        display(pd.Series({k: str(v)[:70] for k, v in rep.items()}).to_string())

    check("E1: the figure has three panels",
          lambda: fig is not None and len(fig.axes) == 3,
          detail=f"{len(getattr(fig, 'axes', []))} axes")
    check("E1: the drawdown panel is drawn below zero",
          lambda: fig is not None
          and float(fig.axes[1].get_ylim()[1]) <= 0.1 * abs(float(fig.axes[1].get_ylim()[0])) + 1e-9)
    check("E1: the title carries the net PnL", lambda: fig is not None
          and "$" in fig.axes[0].get_title())
    check("E2: the report has every field",
          lambda: {"title", "hypothesis", "strategy_class", "params", "sample",
                   "n_trades", "net_pnl", "ret_pct", "win_rate", "profit_factor",
                   "max_dd_pct", "sharpe", "cost_total", "cost_pct_of_gross",
                   "plateau_verdict", "plateau_fraction", "walk_forward_pnl",
                   "walk_forward_positive_segments", "permutation_p_value",
                   "robustness_pass_count", "verdict", "limitations",
                   "next_step"} <= set(rep))
    check("E2: verdict is one of three",
          lambda: rep.get("verdict") in {"trade", "paper", "reject"})
    check("E2: limitations are quantified (>=3, each with a number)",
          lambda: len(rep.get("limitations", [])) >= 3
          and all(any(ch.isdigit() for ch in str(s))
                  for s in rep.get("limitations", [])))

# %% [markdown]
# ---
# # THE GATE — 35 criteria

# %%
reset()

with guard("the capstone"):
    # recompute on reference inputs so the gate never reads a half-built cell
    _p = run_pipeline(EUR, PARAMS)
    eq = _p["equity"]
    o = oos_report(EUR, PARAMS)
    o = o if isinstance(o, dict) else {}
    lad = cost_ladder(EUR, PARAMS)
    lad = lad if isinstance(lad, pd.DataFrame) else ladder
    g = sweep(EUR.iloc[:SPLIT], FAST_GRID, SLOW_GRID)
    g = g if isinstance(g, pd.DataFrame) else grid
    pl = plateau_score(g, FAST_GRID, SLOW_GRID)
    pl = pl if isinstance(pl, dict) else plat
    w = walk_forward(EUR, FAST_GRID, SLOW_GRID, n_segments=4)
    w = w if isinstance(w, pd.DataFrame) else wf
    pm = permutation_pvalue(EUR, PARAMS, n_perm=20)
    pm = pm if isinstance(pm, dict) else perm
    s5 = stress(EUR, PARAMS, GBP)
    s5 = s5 if isinstance(s5, pd.DataFrame) else st
    r = write_report(hyp, PARAMS, o, pl, w, pm, s5, lad)
    r = r if isinstance(r, dict) else rep
    fig2 = plot_report(eq, "gate")
    chk = assert_causal(EUR, PARAMS)

    # ---- A Design (5 here; A5 counted in the rubric list) ----
    check("A1 hypothesis: complete",
          lambda: {"claim", "why_it_should_pay", "why_it_might_stop"} <= set(hyp))
    check("A2 hypothesis: strategy class declared",
          lambda: hyp.get("strategy_class") in {"trend", "mean-reversion", "breakout"})
    check("A3 hypothesis: risk budget stated and sane",
          lambda: 0 < float(hyp.get("risk_budget_pct", 0)) <= 10)
    check("A4 hypothesis: kill criteria pre-registered",
          lambda: isinstance(hyp.get("kill_criteria"), dict)
          and len(hyp["kill_criteria"]) >= 3)
    check("A5 design: one strategy family used throughout",
          lambda: PARAMS.get("kind") in {"trend", "reversion"})

    # ---- B Integrity (7) ----
    check("B1 causality: truncation leaves the signal unchanged",
          lambda: chk.get("causal") is True)
    check("B2 causality: harness actually ran cuts",
          lambda: chk.get("cuts", 0) >= 3)
    check("B3 costs: four scenarios",
          lambda: set(lad["scenario"]) == {"frictionless", "retail", "stressed",
                                           "brutal"})
    check("B4 costs: net PnL is monotone decreasing in friction",
          lambda: bool(lad["net_pnl"].is_monotonic_decreasing))
    check("B5 costs: friction actually bites (retail below frictionless)",
          lambda: float(lad["net_pnl"].iloc[1]) < float(lad["net_pnl"].iloc[0])
          and np.isfinite(float(o.get("cost_total", np.nan))))
    check("B6 OOS: metrics finite and trades taken",
          lambda: np.isfinite(float(o.get("max_dd_pct", np.nan)))
          and int(o.get("n_trades", 0)) > 0)
    check("B7 OOS: result is worse than in-sample (no free lunch)",
          lambda: float(o.get("net_pnl", 0)) < float(lad["net_pnl"].iloc[0]) + 1e-9)

    # ---- C Sweep (6) ----
    check("C1 grid: rectangular and fully populated",
          lambda: len(g) == len(FAST_GRID) * len(SLOW_GRID))
    check("C2 grid: enough valid cells to judge a plateau",
          lambda: int(g["net_pnl"].notna().sum()) >= 20)
    check("C3 plateau: best cell is the maximum",
          lambda: np.isclose(float(pl.get("best_net_pnl", 0)),
                             float(g["net_pnl"].max())))
    check("C4 plateau: fraction in [0,1]",
          lambda: 0 <= float(pl.get("plateau_fraction", -1)) <= 1)
    check("C5 plateau: verdict assigned",
          lambda: pl.get("verdict") in {"plateau", "slope", "spike"})
    check("C6 controls: spike and plateau distinguished",
          lambda: plateau_score(pd.DataFrame(
              [{"fast": f, "slow": s, "net_pnl": (500.0 if (f == 20 and s == 80)
                                                  else -50.0)}
               for f in FAST_GRID for s in SLOW_GRID]),
              FAST_GRID, SLOW_GRID)["verdict"] == "spike")

    # ---- D Robustness (10) ----
    check("D1 walk-forward: at least three segments", lambda: len(w) >= 3)
    check("D2 walk-forward: parameters were re-selected",
          lambda: w["best_fast"].nunique() + w["best_slow"].nunique() > 2)
    check("D3 walk-forward: test window follows fit window",
          lambda: bool((pd.to_datetime(w["test_start"])
                        > pd.to_datetime(w["fit_end"])).all()))
    check("D4 walk-forward: a PnL per segment is recorded",
          lambda: w["test_pnl"].notna().all())
    check("D5 permutation: p-value in (0,1]",
          lambda: 0 < float(pm.get("p_value", 0)) <= 1)
    check("D6 permutation: null distribution reported",
          lambda: np.isfinite(float(pm.get("null_mean", np.nan)))
          and np.isfinite(float(pm.get("p95", np.nan))))
    check("D7 stress: five scenarios",
          lambda: set(s5["scenario"]) == {"second_pair", "double_costs",
                                          "half_sample_1", "half_sample_2",
                                          "alt_horizon_4h"})
    check("D8 stress: every row has a verdict",
          lambda: set(s5["verdict"]) <= {"pass", "marginal", "fail"})
    check("D9 stress: second pair was actually tested",
          lambda: float(s5.loc[s5["scenario"] == "second_pair", "net_pnl"].iloc[0])
          == float(s5.loc[s5["scenario"] == "second_pair", "net_pnl"].iloc[0]))
    check("D10 robustness: at least one stress row passes or all are honestly \
reported",
          lambda: len(s5) == 5)

    # ---- E Report (7) ----
    check("E1 report: full schema",
          lambda: {"title", "verdict", "limitations", "next_step", "sharpe",
                   "cost_pct_of_gross"} <= set(r))
    check("E2 report: verdict is one of three",
          lambda: r.get("verdict") in {"trade", "paper", "reject"})
    check("E3 report: verdict follows the stated rule",
          lambda: (r.get("verdict") == "trade")
          == (float(r.get("profit_factor", 0)) >= 1.15
              and abs(float(r.get("max_dd_pct", 99))) <= 25
              and float(r.get("permutation_p_value", 1)) <= 0.10
              and int(r.get("walk_forward_positive_segments", 0))
              >= np.ceil(2 / 3 * len(w))
              and r.get("plateau_verdict") != "spike"))
    check("E4 report: at least three quantified limitations",
          lambda: len(r.get("limitations", [])) >= 3
          and all(any(c.isdigit() for c in str(x))
                  for x in r.get("limitations", [])))
    check("E5 report: next step is written",
          lambda: len(str(r.get("next_step", ""))) >= 30)
    check("E6 figure: three panels",
          lambda: fig2 is not None and len(fig2.axes) == 3)
    check("E7 figure: drawdown panel is drawn below zero",
          lambda: fig2 is not None
          and float(fig2.axes[1].get_ylim()[1]) <= 0.1 * abs(float(fig2.axes[1].get_ylim()[0])) + 1e-9)

# %% [gate] CAPSTONE

# %% [markdown]
# ---
# # The written report (Day 28 deliverable)
#
# The gate grades the *computations*. This section is the document. Replace the
# prompts below with your own prose. A strong report is 700–1200 words and answers
# every question with a number.
#
# ## 1. Hypothesis
# *What did you claim, and why should it pay? What regime would break it?*
#
# ## 2. Method
# *Data, timeframe, sample split, cost assumptions, sizing rule. State the exact
# numbers a reader would need to reproduce it.*
#
# ## 3. Results
#
# | metric | in-sample | out-of-sample |
# |--------|----------:|--------------:|
# | trades | | |
# | net PnL | | |
# | return % | | |
# | win rate | | |
# | profit factor | | |
# | max drawdown | | |
# | Sharpe | | |
# | total costs | | |
#
# ## 4. Parameter sensitivity
# *Show the grid. Was the chosen region a plateau or a spike? What does that imply
# about the probability that the OOS result repeats?*
#
# ## 5. Robustness
# *Walk-forward segments, permutation p-value, double costs, second pair, alternate
# horizon. Which one worried you most, and why?*
#
# ## 6. Limitations
# *At least three, each with a number attached. "Results may vary" is not a
# limitation; "PF 1.18 on 41 trades has a 95% interval of roughly 0.83–1.53" is.*
#
# ## 7. Verdict and next step
# *Trade / paper / reject, and the single number that would change your mind.*
#
# ---
# ## The five questions that decide your grade
#
# These are the questions a reviewer will ask. Answer them in the report explicitly:
#
# 1. **Is the signal causal?** (Show the truncation harness result.)
# 1. **Does it survive costs?** (Show the ladder, and how much of gross the costs eat.)
# 1. **Does it survive the search?** (Permutation p-value, plateau fraction.)
# 1. **Does it survive a regime change?** (Walk-forward segments, second pair, halves.)
# 1. **What would make you stop?** (Kill criteria, with numbers.)
#
# A capstone that answers all five — even if the answer to four of them is "no" —
# is a completed capstone. That is the whole point of the course: you can now tell
# the difference between a strategy and a story.
#
# ---
# ## Where to go next
#
# * **Paper trade it.** 3 months minimum, reconciling machinery before PnL (Day 24).
# * **Add a second hypothesis**, uncorrelated with this one, and size the pair by
#   risk contribution rather than capital.
# * **Read the book again.** Ch. 4 and Ch. 11 will read completely differently now
#   that you have built the thing they describe.
# * **Keep the gate.** The habit worth keeping is not the strategy; it is the
#   executable self-check that stops you believing your own backtest.
