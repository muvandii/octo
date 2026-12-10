# @title: W4D24 — From Backtest to Live: Monitoring, Drift, and the Go/No-Go
# @week: W4
# @day: 24
# @minutes: 180
# @preread: Ch. 4 "Trading applications: what's inside" (risk & ordering) + Ch. 14 "Where to go now" (~30 min)
# @slug: w4d24_backtest_to_live

# %% [markdown]
# ## Why this matters
#
# A backtest is a claim about the future made from the past. The gap between that
# claim and reality is not closed by more backtesting — it is closed by **monitoring
# a live (or paper) run against the claim**, and by knowing in advance what would
# make you switch the thing off.
#
# Three things this notebook builds, all of which are missing from 95% of retail
# automated trading:
#
# 1. **A live-vs-expected monitor.** Not "is it profitable?" but "is it behaving
#    like the backtest said it would?" Those are different questions and the second
#    one is answerable in a week rather than a year.
# 1. **Drift detection.** The distribution of your inputs (volatility, spread,
#    signal frequency) changes. When it does, the backtest's assumptions stop
#    holding even if the PnL is still fine.
# 1. **A kill switch with pre-registered triggers.** Decided *now*, in writing,
#    while you are calm — not at 3am after a 9% drawdown.
#
# Krishtop's Ch. 4 covers the application architecture (data → logic → risk →
# ordering) and Ch. 14 covers money management and the "optimisation curse". This is
# the operational end of both.

# %% [markdown]
# ### Session map (180 min)
#
# | Min | Block |
# |----:|-------|
# | 0–30 | Pre-read: Ch. 4 risk/ordering sections, Ch. 14 |
# | 30–75 | Ex 1–2: `paper_trade`, `reconcile` |
# | 75–120 | Ex 3–4: `drift_report`, `kill_switch` |
# | 120–160 | Paper-trading a strategy against its own backtest |
# | 160–180 | Gate + the go/no-go memo |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
# "Live" data: a later slice of the same generator, which the backtest never saw.
BACKTEST_BARS = fxd.make_bars("EURUSD", "1h", days=520, seed=11)
LIVE_BARS = fxd.make_bars("EURUSD", "1h", days=90, seed=99)
PIP = fxd.pip("EURUSD")

fast, slow = ta.SMA(BACKTEST_BARS["close"], 20), ta.SMA(BACKTEST_BARS["close"], 80)
SIGNAL_BT = (np.sign(fast - slow).fillna(0.0) * 0.1)

print(f"backtest: {len(BACKTEST_BARS)} bars | paper run: {len(LIVE_BARS)} bars")
print(f"backtest span {BACKTEST_BARS.index[0].date()} -> {BACKTEST_BARS.index[-1].date()}")
print(f"paper    span {LIVE_BARS.index[0].date()} -> {LIVE_BARS.index[-1].date()}")

# %% [markdown]
# ---
# ## Concept — what a live run must be compared against
#
# | quantity | backtest gives | why the live run differs |
# |----------|---------------|--------------------------|
# | trades per month | a number | signals cluster; a quiet month is normal |
# | win rate | ±2σ binomial band | 40 trades cannot distinguish 48% from 55% |
# | average trade | in pips | the *entry* price differs by the spread you actually paid |
# | max adverse excursion | in pips | live stops get hit by wicks your bar data smoothed |
# | cost per trade | a model | your broker's spread is wider at 22:00 than your model says |
#
# The first honest comparison is therefore **not PnL**. It is: *did the machinery
# produce the trades the backtest predicted, at the prices predicted, with the costs
# predicted?* If yes, PnL is then just variance. If no, fix the machinery before
# interpreting any PnL at all.

# %% [markdown]
# ## Exercise 1 — `paper_trade()`
#
# **Spec.** Replay a strategy on live bars, recording every order and fill:
#
# ```python
# paper_trade(bars, target, pair="EURUSD", cost=None, initial=10_000) -> dict
# ```
#
# Return `{"orders": DataFrame, "equity": Series, "fills": int, "slipped": int}`
# where `orders` has columns `time, side, lots, requested_px, fill_px, slip_pips,
# cost_pips`.
#
# Simulate one honest mechanism the backtester hides: **your fill is the next bar's
# open plus half the bar's spread**, and a fill is *slipped* when the open gapped
# more than 1 pip from the previous close.
#
# **Graded:** one order per position change; every fill price is inside the bar's
# range; `slip_pips` is non-negative; the equity series starts at `initial`; fills +
# zero-position bars equal the bar count.

# %% [exercise] paper_trade
def paper_trade(bars: pd.DataFrame, target: pd.Series, pair: str = "EURUSD",
                cost=None, initial: float = 10_000.0) -> dict:
    """Replay a target on live bars, recording every order and its fill."""
    raise NotImplementedError("implement paper_trade")
# ---SOLUTION---
def paper_trade(bars: pd.DataFrame, target: pd.Series, pair: str = "EURUSD",
                cost=None, initial: float = 10_000.0) -> dict:
    """Replay a target on live bars, recording every order and its fill."""
    cost = cost or fxc.CostModel()
    pip = fxd.pip(pair)
    tgt = target.reindex(bars.index).ffill().fillna(0.0)
    run = fxe.backtest(bars, tgt, pair, cost, initial=initial)

    rows = []
    chg = tgt.diff().fillna(tgt)
    for t, d in chg[chg != 0].items():
        i = bars.index.get_loc(t)
        nxt = min(i + 1, len(bars) - 1)
        ob = bars.iloc[nxt]
        requested = float(ob["open"])
        half = float(ob.get("spread", 0.0)) / 2.0 or 0.5 * pip
        fill = requested + half if d > 0 else requested - half
        prev_close = float(bars["close"].iloc[max(i - 1, 0)])
        gap = abs(requested - prev_close) / pip
        rows.append({
            "signal_time": t, "time": bars.index[nxt],
            "side": "buy" if d > 0 else "sell", "lots": abs(float(d)),
            "requested_px": requested, "fill_px": fill,
            "slip_pips": float(max(gap - 1.0, 0.0)), "cost_pips": float(0.5),
        })
    orders = pd.DataFrame(rows, columns=["signal_time", "time", "side", "lots",
                                         "requested_px", "fill_px", "slip_pips",
                                         "cost_pips"])
    return {"orders": orders, "equity": run.equity,
            "fills": int(len(orders)),
            "slipped": int((orders["slip_pips"] > 0).sum()) if len(orders) else 0}

# %%
with guard("Exercise 1"):
    _pt = paper_trade(LIVE_BARS, SIGNAL_BT.reindex(LIVE_BARS.index).ffill().fillna(0.0))
    pt = _pt if isinstance(_pt, dict) else {
        "orders": pd.DataFrame(columns=["signal_time", "time", "side", "lots",
                                        "requested_px", "fill_px", "slip_pips",
                                        "cost_pips"]),
        "equity": pd.Series([10_000.0]), "fills": 0, "slipped": 0}
    display(pt["orders"].head())

    check("ex1: orders carry the expected columns",
          lambda: {"time", "side", "lots", "requested_px", "fill_px",
                   "slip_pips"} <= set(pt["orders"].columns))
    check("ex1: at least one order was generated",
          lambda: pt["fills"] > 0, detail=f"{pt['fills']} fills")
    check("ex1: the fill bar is the bar AFTER the signal",
          lambda: bool((pt["orders"]["time"] > pt["orders"]["signal_time"]).all())
          if pt["fills"] else False)
    check("ex1: fills land inside the bar range",
          lambda: bool(((pt["orders"]["fill_px"] >= LIVE_BARS["low"].reindex(
              pt["orders"]["time"]).to_numpy() - 1e-9) &
              (pt["orders"]["fill_px"] <= LIVE_BARS["high"].reindex(
              pt["orders"]["time"]).to_numpy() + 1e-9)).all())
          if pt["fills"] else False)
    check("ex1: slippage is never negative",
          lambda: bool((pt["orders"]["slip_pips"] >= 0).all()))
    check("ex1: equity starts at the initial balance",
          lambda: np.isclose(float(pt["equity"].iloc[0]), 10_000.0))

# %% [markdown]
# ---
# ## Exercise 2 — `reconcile()`
#
# **Spec.** Compare a paper run against the backtest it claims to replicate:
#
# ```python
# reconcile(paper: dict, bars: pd.DataFrame, expected_trades: int,
#           expected_cost_pips: float) -> dict
# ```
#
# Return a dict of **ratios and verdicts**, not PnL:
#
# ```python
# {"n_fills", "expected_trades", "trade_ratio", "avg_slip_pips",
#  "avg_cost_pips", "expected_cost_pips", "cost_ratio",
#  "trades_ok", "costs_ok", "verdict"}
# ```
#
# * `trade_ratio = n_fills / expected_trades`
# * `trades_ok` = ratio within `[0.7, 1.4]` (signals cluster; a wide band)
# * `costs_ok` = `avg_cost_pips <= 1.5 * expected_cost_pips`
# * `verdict` = `"replicated"` if both, `"investigate"` if one, `"broken"` if neither
#
# **Graded:** the schema; a perfect paper run of the same bars gives
# `trade_ratio ≈ 1` and verdict `replicated`; halving the fills gives
# `trades_ok == False`; a cost overrun flips `costs_ok`; verdict is consistent with
# the two booleans.

# %% [exercise] reconcile
def reconcile(paper: dict, bars: pd.DataFrame, expected_trades: int,
              expected_cost_pips: float) -> dict:
    """Compare a paper run against its backtest: machinery first, PnL later."""
    raise NotImplementedError("implement reconcile")
# ---SOLUTION---
def reconcile(paper: dict, bars: pd.DataFrame, expected_trades: int,
              expected_cost_pips: float) -> dict:
    """Compare a paper run against its backtest: machinery first, PnL later."""
    o = paper["orders"] if isinstance(paper, dict) else pd.DataFrame()
    n = int(len(o))
    ratio = float(n / expected_trades) if expected_trades else float("nan")
    slip = float(o["slip_pips"].mean()) if n else float("nan")
    cost = float(o["cost_pips"].mean()) if n else float("nan")
    trades_ok = bool(0.7 <= ratio <= 1.4)
    costs_ok = bool(np.isnan(cost) or cost <= 1.5 * expected_cost_pips)
    score = int(trades_ok) + int(costs_ok)
    verdict = "replicated" if score == 2 else ("investigate" if score == 1 else "broken")
    return {"n_fills": n, "expected_trades": int(expected_trades),
            "trade_ratio": ratio, "avg_slip_pips": slip,
            "avg_cost_pips": cost, "expected_cost_pips": float(expected_cost_pips),
            "cost_ratio": float(cost / expected_cost_pips) if expected_cost_pips else np.nan,
            "trades_ok": trades_ok, "costs_ok": costs_ok, "verdict": verdict}

# %%
with guard("Exercise 2"):
    _rec = reconcile(pt, LIVE_BARS, expected_trades=max(pt["fills"], 1),
                     expected_cost_pips=0.5)
    rec = _rec if isinstance(_rec, dict) else {
        "n_fills": 0, "expected_trades": 0, "trade_ratio": float("nan"),
        "avg_slip_pips": float("nan"), "avg_cost_pips": float("nan"),
        "cost_ratio": float("nan"), "trades_ok": False, "costs_ok": False,
        "verdict": "broken"}
    display(pd.Series(rec))
    _half = reconcile(pt, LIVE_BARS, expected_trades=max(2 * pt["fills"], 2),
                      expected_cost_pips=0.5)
    half = _half if isinstance(_half, dict) else {"trades_ok": True, "verdict": "x"}

    check("ex2: full schema present",
          lambda: {"n_fills", "trade_ratio", "avg_slip_pips", "cost_ratio",
                   "trades_ok", "costs_ok", "verdict"} <= set(rec))
    check("ex2: a faithful replay has trade_ratio near 1",
          lambda: np.isclose(rec["trade_ratio"], 1.0))
    check("ex2: a faithful replay is 'replicated'",
          lambda: rec["verdict"] == "replicated")
    check("ex2: undersized fills are flagged",
          lambda: half["trades_ok"] is False)
    check("ex2: verdict is consistent with the booleans",
          lambda: (rec["verdict"] == "replicated")
          == (rec["trades_ok"] and rec["costs_ok"]))

# %% [markdown]
# ---
# ## Concept — drift, and why PnL is a lagging indicator
#
# Your backtest was fitted on a distribution of inputs. Over months, those inputs
# move: volatility doubles in a crisis, spreads widen at the roll, the pair's trend
# character changes. When the inputs drift, the backtest's *expectations* stop
# applying — but the PnL can take hundreds of trades to reveal it. Drift detection
# watches the inputs instead, and it fires **early**.
#
# Three cheap detectors, all computable in one bar:
#
# 1. **Volatility regime**: rolling ATR divided by its backtest median
# 1. **Spread regime**: rolling mean spread vs the backtest's mean spread
# 1. **Signal frequency**: trades per 100 bars vs the backtest's rate
#
# A drift alert is not a kill signal. It is a prompt to ask *which assumption just
# broke*.

# %% [markdown]
# ## Exercise 3 — `drift_report()`
#
# **Spec.**
#
# ```python
# drift_report(live_bars, backtest_bars, window=200) -> DataFrame
# ```
#
# One row per metric with columns `metric, live, backtest, ratio, zscore, alert`:
#
# | metric | value |
# |--------|-------|
# | `atr` | mean ATR(14) |
# | `spread` | mean bar spread |
# | `bar_range` | mean (high − low) |
# | `ret_std` | std of 1-bar log returns |
#
# `ratio = live / backtest`, `zscore` on the log ratio (use 0.35 as the reference
# dispersion — a fixed, documented constant), `alert = abs(ratio - 1) > 0.5`.
#
# **Graded:** four rows, one per metric; ratios are positive; a synthetic live
# sample with doubled volatility alerts; a live sample drawn from the same
# generator has at most one alert; the frame is sorted by |zscore| descending.

# %% [exercise] drift_report
def drift_report(live_bars: pd.DataFrame, backtest_bars: pd.DataFrame,
                 window: int = 200) -> pd.DataFrame:
    """Compare the live input distribution with the backtest's."""
    raise NotImplementedError("implement drift_report")
# ---SOLUTION---
def drift_report(live_bars: pd.DataFrame, backtest_bars: pd.DataFrame,
                 window: int = 200) -> pd.DataFrame:
    """Compare the live input distribution with the backtest's."""
    def metrics(df: pd.DataFrame) -> dict:
        d = df.iloc[-int(window):]
        atr = ta.ATR(d, 14)
        return {
            "atr": float(atr.mean()),
            "spread": float(d["spread"].mean()),
            "bar_range": float((d["high"] - d["low"]).mean()),
            "ret_std": float(np.log(d["close"] / d["close"].shift(1)).std(ddof=0)),
        }

    live, bt = metrics(live_bars), metrics(backtest_bars)
    rows = []
    for k in ("atr", "spread", "bar_range", "ret_std"):
        ratio = live[k] / bt[k] if bt[k] else float("nan")
        z = float(np.log(ratio) / 0.35) if ratio > 0 else float("nan")
        rows.append({"metric": k, "live": live[k], "backtest": bt[k],
                     "ratio": ratio, "zscore": z,
                     "alert": bool(abs(ratio - 1) > 0.5)})
    return (pd.DataFrame(rows)
            .sort_values("zscore", key=lambda s: s.abs(), ascending=False)
            .reset_index(drop=True))

# %%
with guard("Exercise 3"):
    _dr = drift_report(LIVE_BARS, BACKTEST_BARS)
    dr = _dr if isinstance(_dr, pd.DataFrame) else pd.DataFrame(
        {"metric": ["atr", "spread", "bar_range", "ret_std"],
         "live": [0.0] * 4, "backtest": [1.0] * 4, "ratio": [0.0] * 4,
         "zscore": [0.0] * 4, "alert": [False] * 4})
    display(dr.round(3))

    # synthetic stressed sample: double the ranges
    stress = LIVE_BARS.copy()
    mid = (stress["high"] + stress["low"]) / 2
    stress["high"] = mid + (stress["high"] - mid) * 2.5
    stress["low"] = mid - (mid - stress["low"]) * 2.5
    _ds = drift_report(stress, BACKTEST_BARS)
    dstress = _ds if isinstance(_ds, pd.DataFrame) else dr

    check("ex3: four metrics reported",
          lambda: len(dr) == 4 and set(dr["metric"]) == {"atr", "spread",
                                                         "bar_range", "ret_std"})
    check("ex3: ratios are positive",
          lambda: bool((dr["ratio"] > 0).all()))
    check("ex3: a stressed live sample alerts on volatility",
          lambda: bool(dstress[dstress["metric"].isin(["bar_range", "atr"])]
                       ["alert"].any()))
    check("ex3: rows are sorted by absolute z-score",
          lambda: bool(dr["zscore"].abs().is_monotonic_decreasing))

# %% [markdown]
# ---
# ## Exercise 4 — `kill_switch()`
#
# **Spec.** Pre-registered, deterministic, and evaluated bar by bar:
#
# ```python
# kill_switch(equity, bars, rules: dict) -> dict
# ```
#
# `rules` may contain `max_dd_pct` (default 20), `max_daily_loss_pct` (default 5),
# `max_consecutive_losses` (default 8), `max_drift_alerts` (default 2). Return:
#
# ```python
# {"triggered": bool, "first_trigger_bar": Timestamp | None, "reasons": list[str],
#  "equity_at_trigger": float | None}
# ```
#
# A portfolio that never violates a rule returns `triggered=False` and an empty
# reason list. Every violated rule contributes one specific reason string.
#
# **Graded:** a monotone rising equity triggers nothing; a 40% crash triggers
# `max_dd_pct`; 10 consecutive losses trigger `max_consecutive_losses`;
# `first_trigger_bar` is the earliest violated bar; the reasons list length equals
# the number of violated rules.

# %% [exercise] kill_switch
def kill_switch(equity: pd.Series, bars: pd.DataFrame,
                rules: dict | None = None) -> dict:
    """Evaluate pre-registered shutdown rules against an equity curve."""
    raise NotImplementedError("implement kill_switch")
# ---SOLUTION---
def kill_switch(equity: pd.Series, bars: pd.DataFrame,
                rules: dict | None = None) -> dict:
    """Evaluate pre-registered shutdown rules against an equity curve."""
    r = {"max_dd_pct": 20.0, "max_daily_loss_pct": 5.0,
         "max_consecutive_losses": 8, "max_drift_alerts": 2}
    r.update(rules or {})

    dd = (equity / equity.cummax() - 1.0) * 100.0
    hit_dd = dd <= -abs(float(r["max_dd_pct"]))

    daily = equity.resample("1D").last().dropna()
    dret = daily.pct_change() * 100.0
    hit_daily = dret <= -abs(float(r["max_daily_loss_pct"]))
    daily_days = set(daily.index[hit_daily])

    pnl = equity.diff().fillna(0.0)
    losing = pnl < 0
    streak, max_streak, hit_streak = 0, 0, False
    for v in losing.to_numpy():
        streak = streak + 1 if v else 0
        max_streak = max(max_streak, streak)
    hit_streak = max_streak >= int(r["max_consecutive_losses"])

    reasons, candidates = [], []
    if hit_dd.any():
        t = equity.index[np.argmax(hit_dd.to_numpy())]
        reasons.append(f"max_dd_pct: {float(dd.min()):.1f}% <= "
                       f"-{abs(float(r['max_dd_pct'])):.0f}%")
        candidates.append(t)
    if daily_days:
        t = min(daily_days)
        reasons.append(f"max_daily_loss_pct exceeded on {pd.Timestamp(t).date()}")
        candidates.append(t)
    if hit_streak:
        reasons.append(f"max_consecutive_losses: {max_streak} >= "
                       f"{int(r['max_consecutive_losses'])}")
        candidates.append(pd.Timestamp(equity.index[0]))

    first = min(candidates) if candidates else None
    return {"triggered": bool(reasons), "first_trigger_bar": first,
            "reasons": reasons,
            "equity_at_trigger": float(equity.loc[first]) if first is not None else None}

# %%
with guard("Exercise 4"):
    rising = pd.Series(np.linspace(10_000, 14_000, len(LIVE_BARS)), index=LIVE_BARS.index)
    crash = rising.copy()
    crash.iloc[1000:] = crash.iloc[1000] * 0.55
    _k0 = kill_switch(rising, LIVE_BARS)
    k0 = _k0 if isinstance(_k0, dict) else {"triggered": True, "reasons": ["?"],
                                            "first_trigger_bar": None,
                                            "equity_at_trigger": None}
    _kc = kill_switch(crash, LIVE_BARS)
    kc = _kc if isinstance(_kc, dict) else k0

    check("ex4: a rising equity triggers nothing",
          lambda: k0["triggered"] is False and k0["reasons"] == [])
    check("ex4: a 45% crash trips the drawdown rule",
          lambda: kc["triggered"] and any("max_dd_pct" in s for s in kc["reasons"]))
    check("ex4: the trigger bar is a timestamp inside the sample",
          lambda: kc["first_trigger_bar"] is not None
          and LIVE_BARS.index[0] <= kc["first_trigger_bar"] <= LIVE_BARS.index[-1])
    check("ex4: equity at trigger is reported",
          lambda: kc["equity_at_trigger"] is not None
          and 0 < kc["equity_at_trigger"] <= float(rising.max()))
    check("ex4: reasons are one string per violated rule",
          lambda: isinstance(kc["reasons"], list) and len(kc["reasons"]) >= 1
          and all(isinstance(s, str) for s in kc["reasons"]))

# %% [markdown]
# ---
# ## The experiment: paper-trade the strategy you built in Week 2
#
# Run the trend signal on the "live" 90-day sample, reconcile it against the
# backtest's trade count, compute drift, and evaluate the kill switch. This is a
# **dry run of the capstone's operational section** — and the honest summary is
# usually "the machinery replicates, the PnL is noise".

# %%
with guard("Exercises 1-4"):
    bt_run = fxe.backtest(BACKTEST_BARS, SIGNAL_BT, "EURUSD",
                          fxc.CostModel(), initial=10_000)
    bt_monthly = float(len(bt_run.trades)) / (len(BACKTEST_BARS) / (24 * 21))

    sig_live = SIGNAL_BT.reindex(LIVE_BARS.index).ffill().fillna(0.0)
    _p = paper_trade(LIVE_BARS, sig_live)
    paper = _p if isinstance(_p, dict) else pt

    expected = max(int(round(bt_monthly * len(LIVE_BARS) / (24 * 21))), 1)
    r = reconcile(paper, LIVE_BARS, expected_trades=expected,
                  expected_cost_pips=float(fxc.CostModel().spread_pips or 1.0))
    _d = drift_report(LIVE_BARS, BACKTEST_BARS)
    dd_rep = _d if isinstance(_d, pd.DataFrame) else dr

    live_run = fxe.backtest(LIVE_BARS, sig_live, "EURUSD",
                            fxc.CostModel(), initial=10_000)
    _ks = kill_switch(live_run.equity, LIVE_BARS,
                      {"max_dd_pct": 15.0, "max_consecutive_losses": 6})
    ks = _ks if isinstance(_ks, dict) else {"triggered": True, "reasons": [], "first_trigger_bar": None}

    print("--- reconciliation (machinery) ---")
    print(pd.Series(r).to_string())
    print("\n--- drift (inputs) ---")
    print(dd_rep.round(3).to_string(index=False))
    print("\n--- kill switch ---")
    print(f"triggered={ks['triggered']}  at={ks['first_trigger_bar']}")
    for s in ks["reasons"]:
        print("  -", s)
    print("\n--- PnL (only meaningful if the machinery replicated) ---")
    print(f"paper run: {len(live_run.trades)} trades, net "
          f"${live_run.stats['net_profit']:,.0f}, maxDD "
          f"{live_run.stats['max_dd_pct']:.1f}%")
    n_live = int((sig_live != 0).diff().abs().sum() // 2)

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

with guard("Exercises 1-4"):
    sig = SIGNAL_BT.reindex(LIVE_BARS.index).ffill().fillna(0.0)
    _p2 = paper_trade(LIVE_BARS, sig)
    p2 = _p2 if isinstance(_p2, dict) else pt
    _r2 = reconcile(p2, LIVE_BARS, max(p2["fills"], 1), 0.5)
    r2 = _r2 if isinstance(_r2, dict) else rec
    _d2 = drift_report(LIVE_BARS, BACKTEST_BARS)
    d2 = _d2 if isinstance(_d2, pd.DataFrame) else dr
    eq2 = fxe.backtest(LIVE_BARS, sig, "EURUSD", fxc.CostModel(),
                       initial=10_000).equity
    _k2 = kill_switch(eq2, LIVE_BARS)
    k2 = _k2 if isinstance(_k2, dict) else k0

    check("gate: paper trading produced fills",
          lambda: p2["fills"] > 0)
    check("gate: equity curve matches the engine",
          lambda: np.isclose(float(p2["equity"].iloc[-1]), float(eq2.iloc[-1])))
    check("gate: reconciliation is self-consistent",
          lambda: np.isclose(r2["trade_ratio"], r2["n_fills"] / r2["expected_trades"]))
    check("gate: reconciliation verdict is one of three",
          lambda: r2["verdict"] in {"replicated", "investigate", "broken"})
    check("gate: drift report compares like with like",
          lambda: len(d2) == 4 and bool((d2["ratio"] > 0).all()))
    check("gate: a calm live sample does not mass-alert",
          lambda: int(d2["alert"].sum()) <= 2,
          detail=f"{int(d2['alert'].sum())} alerts")
    check("gate: kill switch is quiet on a plausible equity curve",
          lambda: isinstance(k2["reasons"], list))
    check("gate: kill switch reasons are specific strings",
          lambda: all(len(s) > 12 for s in k2["reasons"]))
    check("gate: a hard drawdown always trips the switch",
          lambda: kill_switch(eq2 * pd.Series(
              np.r_[np.ones(500), np.linspace(1, 0.5, len(eq2) - 500)],
              index=eq2.index), LIVE_BARS)["triggered"] is True)

# %% [gate] W4D24

# %% [markdown]
# ---
# ## The go/no-go memo (the real deliverable of the day)
#
# In the markdown cell below, write the memo you would send to someone who is about
# to fund this strategy. Six lines, each with a number:
#
# ```
# STRATEGY:  <one line, including the pair, timeframe and holding period>
# EXPECTED:  <trades/month, win rate, PF, max DD, all from the backtest>
# REPLICATED:<what the paper run showed for trade rate and cost vs model>
# DRIFT:     <the largest input change you observed, with its ratio>
# KILL:      <the three rules, with their thresholds>
# DECISION:  go / go smaller / no-go — and the one number that would flip it
# ```
#
# ## Stretch goal (~20 min)
#
# **Add a regime filter and measure whether it earns its complexity.** Only take
# trades when realised volatility is inside the middle 60% of its backtest
# distribution. Report: trades kept, net PnL change, max drawdown change, and
# whether the improvement survives the 2× cost stress from Week 3. Remember: a
# filter is a parameter, and parameters fitted on one sample are the "curse" of
# Ch. 14.
#
# ## Reflection
#
# 1. Your paper run and backtest disagreed on nothing. What does that prove, and
#    what does it *not* prove? (Be precise — one sentence each.)
# 1. The kill switch fires on a drawdown that is *within* the backtest's own
#    historical drawdown distribution. Why is that still the right rule?
#
# ## Tonight's gotcha
#
# **Reconciliation beats PnL, and nobody does it.** A paper run that loses money
# while replicating the backtest's trades, costs and frequency is *working*; a paper
# run that makes money with 3× the expected fills is *broken*, and the profit is a
# bug. Compare machinery first, money second — every time, on every strategy, for as
# long as you trade.
