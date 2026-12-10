# @title: W4D22 — Risk Control: Sizing, Drawdown Brakes, and Ruin
# @week: W4
# @day: 22
# @minutes: 180
# @preread: Ch. 13 "Drawdown" + "The power of leverage", Ch. 14 "Money management and multiple entries" (~30 min)
# @slug: w4d22_risk_sizing_drawdown_brakes

# %% [markdown]
# ## Why this matters
#
# Week 3 asked "is there an edge?" This week assumes the answer was "maybe, a
# small one" — and asks the question that decides whether you survive long enough
# to collect it: **how much do you bet, and what makes you stop?**
#
# Three facts that are not intuitive:
#
# 1. **Fixed lot sizes are a leverage decision, not a neutral default.** A 0.1-lot
#    EURUSD position is ~$11 000 of notional, i.e. **1.1× your $10 000 account**.
#    Ten of them is 11× leverage, and the broker will let you.
# 1. **Drawdown is asymmetric.** Lose 50% and you need 100% to get back. This single
#    arithmetic fact is why professionals manage drawdown first and returns second.
# 1. **A drawdown brake looks free and is not.** Stopping trading after a losing
#    streak avoids the tail but also defers the recovery. You will measure both.
#
# Krishtop covers drawdown and leverage in Ch. 13 and money management in Ch. 14.
# This notebook turns both into functions with self-checks.

# %% [markdown]
# ### Session map (180 min)
#
# | Min | Block |
# |----:|-------|
# | 0–30 | Pre-read: Ch. 13 drawdown + leverage, Ch. 14 money management |
# | 30–75 | Ex 1–2: `risk_to_lots`, `notional_leverage` |
# | 75–125 | Ex 3–4: `drawdown_stats`, `recovery_factor` |
# | 125–160 | Ex 5–6: `drawdown_brake`, `ruin_probability` |
# | 160–180 | Sizing sweep + gate |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
bars = fxd.make_bars("EURUSD", "1h", days=520)
PIP = fxd.pip("EURUSD")
ATR14 = ta.ATR(bars, 14)

fast, slow = ta.SMA(bars["close"], 20), ta.SMA(bars["close"], 80)
SIGNAL = np.sign(fast - slow).fillna(0.0)

print(f"{len(bars)} bars | median ATR {float(ATR14.median() / PIP):.1f} pips")

# %% [markdown]
# ---
# ## Concept — the three sizing regimes
#
# | regime | lots | property | fails when |
# |--------|------|----------|-----------|
# | **fixed** | constant | simple, comparable across strategies | ignores volatility and equity |
# | **fixed-fractional** | risk `r%` of equity per stop | survives losing streaks, compounds | stop distance must be meaningful |
# | **volatility-targeted** | scale so `ATR × lots` is constant | constant risk *per bar* | ATR underestimates gap risk |
#
# The professional default is fixed-fractional (risk a fixed % per trade) with a
# **volatility-scaled stop**. The interesting question is not *which* but **how
# much the choice matters** — and it matters far more than any entry tweak.

# %% [markdown]
# ## Exercise 1 — `risk_to_lots()`
#
# **Spec.** Lots such that a stop at `stop_price` costs at most `risk_pct` of
# `equity`:
#
# ```python
# risk_to_lots(equity, risk_pct, entry, stop, pair="EURUSD", price=None) -> float
# ```
#
# * stop distance in **pips**, then in dollars per lot via the pip value
# * **floor** to 0.01 lots and **cap** at `max_lots` (default 50)
# * raise `ValueError` if the stop is on the wrong side of the entry
#
# **Graded:** 1% of $10 000 over 20 pips = 0.50 lots; doubling equity doubles lots;
# doubling the stop halves lots; a short has the stop **above** the entry and works
# the same way; a stop equal to the entry raises.

# %% [exercise] risk_to_lots
def risk_to_lots(equity: float, risk_pct: float, entry: float, stop: float,
                 pair: str = "EURUSD", price: float | None = None,
                 max_lots: float = 50.0) -> float:
    """Lots so that hitting `stop` loses at most `risk_pct`% of equity."""
    raise NotImplementedError("implement risk_to_lots")
# ---SOLUTION---
def risk_to_lots(equity: float, risk_pct: float, entry: float, stop: float,
                 pair: str = "EURUSD", price: float | None = None,
                 max_lots: float = 50.0) -> float:
    """Lots so that hitting `stop` loses at most `risk_pct`% of equity."""
    p = fxd.pip(pair)
    stop_pips = abs(entry - stop) / p
    if stop_pips <= 0:
        raise ValueError("stop must differ from entry")
    per_lot = stop_pips * p * 100_000
    if price is not None:
        per_lot /= price
    lots = (equity * risk_pct / 100.0) / per_lot
    # +1e-9 guards against 0.02/0.0001-style float dust flooring 0.50 -> 0.49
    return float(min(np.floor(lots * 100.0 + 1e-9) / 100.0, max_lots))

# %%
with guard("Exercise 1"):
    check("ex1: 1% of 10k over 20 pips = 0.50 lots",
          lambda: risk_to_lots(10_000, 1.0, 1.0850, 1.0830) == 0.5)
    check("ex1: doubles with equity",
          lambda: risk_to_lots(20_000, 1.0, 1.0850, 1.0830) == 1.0)
    check("ex1: halves with the stop distance",
          lambda: risk_to_lots(10_000, 1.0, 1.0850, 1.0810) == 0.25)
    check("ex1: shorts work with the stop above",
          lambda: risk_to_lots(10_000, 1.0, 1.0850, 1.0870) == 0.5)
    check("ex1: zero distance raises",
          lambda: raises(ValueError, risk_to_lots, 10_000, 1.0, 1.0850, 1.0850))
    check("ex1: capped at max_lots",
          lambda: risk_to_lots(1e9, 1.0, 1.0850, 1.0830, max_lots=50) == 50.0)

# %% [markdown]
# ## Exercise 2 — `notional_leverage()`
#
# **Spec.** Return the notional exposure of a lot position divided by equity:
#
# ```python
# notional_leverage(lots, price, equity, pair="EURUSD") -> float
# ```
#
# For EURUSD, `lots × 100 000 × price` is the USD notional. For USDJPY the base is
# USD, so notional is `lots × 100 000` USD regardless of price.
#
# **Graded:** 1 lot EURUSD at 1.085 on $10 000 is ~10.85×; 0.1 lot is ~1.09×;
# USDJPY 1 lot is exactly 10× on $10 000; it scales linearly in lots.

# %% [exercise] notional_leverage
def notional_leverage(lots: float, price: float, equity: float,
                      pair: str = "EURUSD") -> float:
    """Notional exposure divided by account equity (leverage)."""
    raise NotImplementedError("implement notional_leverage")
# ---SOLUTION---
def notional_leverage(lots: float, price: float, equity: float,
                      pair: str = "EURUSD") -> float:
    """Notional exposure divided by account equity (leverage)."""
    base, quote = pair.upper()[:3], pair.upper()[3:]
    units = lots * 100_000
    if base == "USD":
        notional = units                   # the base IS the account currency
    else:
        notional = units * price           # convert the base into USD
    return float(notional / equity)

# %%
with guard("Exercise 2"):
    check("ex2: 1 lot EURUSD on 10k is ~10.85x",
          lambda: np.isclose(notional_leverage(1.0, 1.085, 10_000), 10.85))
    check("ex2: 0.1 lot is ~1.09x",
          lambda: np.isclose(notional_leverage(0.1, 1.085, 10_000), 1.085))
    check("ex2: 1 lot USDJPY on 10k is exactly 10x",
          lambda: np.isclose(notional_leverage(1.0, 145.2, 10_000), 10.0))
    check("ex2: linear in lots",
          lambda: np.isclose(notional_leverage(2.0, 1.085, 10_000),
                             2 * notional_leverage(1.0, 1.085, 10_000)))

# %% [markdown]
# ---
# ## Exercise 3 — `drawdown_stats()`
#
# **Spec.** Return a dict describing the **worst** drawdown in detail:
#
# ```python
# {"max_dd_pct", "peak_date", "trough_date", "recovery_date",
#  "duration_days", "recovery_days", "underwater_pct"}
# ```
#
# * `recovery_date` is the first bar after the trough that regains the peak, or
#   `None` if it never recovers
# * `duration_days` = trough − peak; `recovery_days` = recovery − trough
# * `underwater_pct` = % of the sample spent below the prior peak
#
# **Graded:** a hand-built equity with a known 25% drawdown reports −25; the peak
# and trough dates are exactly right; an unrecovered drawdown has
# `recovery_date is None`; `underwater_pct` is in `[0, 100]`.

# %% [exercise] drawdown_stats
def drawdown_stats(equity: pd.Series) -> dict:
    """Details of the worst drawdown: depth, dates, durations, time underwater."""
    raise NotImplementedError("implement drawdown_stats")
# ---SOLUTION---
def drawdown_stats(equity: pd.Series) -> dict:
    """Details of the worst drawdown: depth, dates, durations, time underwater."""
    peak = equity.cummax()
    dd = equity / peak - 1.0
    trough_t = dd.idxmin()
    # the peak that started this drawdown: last max at or before the trough
    peak_t = equity.loc[:trough_t].idxmax()

    after = equity.loc[trough_t:]
    recov = after[after >= float(equity.loc[peak_t])]
    rec_t = recov.index[0] if len(recov) else None

    peak_d = pd.Timestamp(peak_t)
    trough_d = pd.Timestamp(trough_t)
    dur = (trough_d - peak_d).total_seconds() / 86400.0
    rec_d = ((pd.Timestamp(rec_t) - trough_d).total_seconds() / 86400.0
             if rec_t is not None else float("nan"))
    return {
        "max_dd_pct": float(dd.min() * 100.0),
        "peak_date": peak_t, "trough_date": trough_t, "recovery_date": rec_t,
        "duration_days": float(dur), "recovery_days": float(rec_d),
        "underwater_pct": float((dd < 0).mean() * 100.0),
    }

# %%
with guard("Exercise 3"):
    idx = pd.date_range("2023-01-01", periods=6, freq="D", tz="UTC")
    hand = pd.Series([100.0, 120.0, 90.0, 100.0, 125.0, 130.0], index=idx)
    _hd = drawdown_stats(hand)
    hd = _hd if isinstance(_hd, dict) else {
        "max_dd_pct": float("nan"), "peak_date": None, "trough_date": None,
        "recovery_date": None, "duration_days": float("nan"),
        "recovery_days": float("nan"), "underwater_pct": float("nan")}
    check("ex3: hand drawdown is -25%", lambda: np.isclose(hd["max_dd_pct"], -25.0))
    check("ex3: peak date is the 120 bar",
          lambda: hd["peak_date"] == idx[1])
    check("ex3: trough date is the 90 bar",
          lambda: hd["trough_date"] == idx[2])
    check("ex3: recovery date is the 125 bar",
          lambda: hd["recovery_date"] == idx[4])
    check("ex3: duration is 1 day", lambda: np.isclose(hd["duration_days"], 1.0))
    _un = drawdown_stats(pd.Series([100.0, 80.0, 90.0], index=idx[:3]))
    check("ex3: unrecovered drawdown reports None",
          lambda: isinstance(_un, dict) and _un["recovery_date"] is None)
    check("ex3: underwater % in range",
          lambda: 0 <= hd["underwater_pct"] <= 100)

# %% [markdown]
# ## Concept — the arithmetic of recovery
#
# | drawdown | gain required to recover |
# |---------:|-------------------------:|
# | −10% | +11.1% |
# | −20% | +25.0% |
# | −30% | +42.9% |
# | −50% | +100.0% |
# | −70% | +233.3% |
#
# `required = dd / (1 + dd)`. This is why a 30% drawdown is the practical ceiling
# for most retail risk budgets: beyond it, the strategy has to perform *better* than
# its own backtest just to break even. That is not a probability you can trade.

# %% [markdown]
# ## Exercise 4 — `recovery_required()` and `risk_of_ruin()`
#
# **Spec.**
#
# ```python
# recovery_required(dd_pct) -> float      # % gain needed to get back to the peak
# risk_of_ruin(win_rate, rr, risk_pct, n_trades, n_sims=2000, seed=0) -> dict
# ```
#
# * `recovery_required(-30)` → `42.857...`
# * `risk_of_ruin` Monte-Carlos a sequence of fixed-risk trades:
#   each trade risks `risk_pct` of **current** equity, wins with probability
#   `win_rate` gaining `rr × risk_pct`, loses otherwise. Return
#   `{"p_ruin": float, "p_ruin_threshold_pct", "median_final_equity",
#   "p05_final_equity", "p95_final_equity", "n_sims"}` where ruin means losing
#   `threshold_pct` (default 50%) of starting equity, starting at 1.0.
#
# **Graded:** `recovery_required` matches the table; a negative
# `recovery_required` input raises; ruin probability is in `[0, 1]` and monotone in
# `risk_pct`; a 100%-win-rate sequence has zero ruin; results are reproducible
# under a fixed seed.

# %% [exercise] recovery_required
def recovery_required(dd_pct: float) -> float:
    """% gain needed to recover from a drawdown of `dd_pct` (negative)."""
    raise NotImplementedError("implement recovery_required")


def risk_of_ruin(win_rate: float, rr: float, risk_pct: float, n_trades: int,
                 n_sims: int = 2000, seed: int = 0,
                 threshold_pct: float = 50.0) -> dict:
    """Monte-Carlo ruin risk for fixed-fractional sizing."""
    raise NotImplementedError("implement risk_of_ruin")
# ---SOLUTION---
def recovery_required(dd_pct: float) -> float:
    """% gain needed to recover from a drawdown of `dd_pct` (negative)."""
    if dd_pct > 0:
        raise ValueError("dd_pct must be negative (a drawdown)")
    if dd_pct <= -100:
        return float("inf")
    d = dd_pct / 100.0                     # negative
    return float(-d / (1.0 + d) * 100.0)   # the gain needed, quoted positive


def risk_of_ruin(win_rate: float, rr: float, risk_pct: float, n_trades: int,
                 n_sims: int = 2000, seed: int = 0,
                 threshold_pct: float = 50.0) -> dict:
    """Monte-Carlo ruin risk for fixed-fractional sizing."""
    rng = np.random.default_rng(seed)
    r = risk_pct / 100.0
    floor = 1.0 - threshold_pct / 100.0

    wins = rng.random((n_sims, n_trades)) < win_rate
    step = np.where(wins, 1.0 + rr * r, 1.0 - r)
    paths = np.cumprod(step, axis=1)
    eq_full = np.concatenate([np.ones((n_sims, 1)), paths], axis=1)
    ruined = (eq_full.min(axis=1) <= floor)
    final = eq_full[:, -1]
    return {
        "p_ruin": float(ruined.mean()),
        "p_ruin_threshold_pct": float(threshold_pct),
        "median_final_equity": float(np.median(final)),
        "p05_final_equity": float(np.quantile(final, 0.05)),
        "p95_final_equity": float(np.quantile(final, 0.95)),
        "n_sims": int(n_sims),
    }

# %%
with guard("Exercise 4"):
    check("ex4: -10% needs +11.11%",
          lambda: np.isclose(recovery_required(-10), 11.1111, atol=1e-3))
    check("ex4: -50% needs +100%", lambda: np.isclose(recovery_required(-50), 100.0))
    check("ex4: -30% needs +42.86%",
          lambda: np.isclose(recovery_required(-30), 42.857, atol=1e-2))
    check("ex4: a positive input raises",
          lambda: raises(ValueError, recovery_required, 10.0))

    r_low = risk_of_ruin(0.5, 1.0, 1.0, 200, seed=1)
    r_high = risk_of_ruin(0.5, 1.0, 10.0, 200, seed=1)
    check("ex4: ruin probability is a probability",
          lambda: 0 <= r_low["p_ruin"] <= 1)
    check("ex4: bigger risk -> more ruin",
          lambda: r_high["p_ruin"] > r_low["p_ruin"],
          detail=f"{r_low['p_ruin']:.3f} -> {r_high['p_ruin']:.3f}")
    check("ex4: 100% win rate never ruins",
          lambda: risk_of_ruin(1.0, 1.0, 5.0, 100)["p_ruin"] == 0.0)
    check("ex4: reproducible under a seed",
          lambda: risk_of_ruin(0.5, 1.0, 5.0, 100, seed=7)
          == risk_of_ruin(0.5, 1.0, 5.0, 100, seed=7))
    _demo = risk_of_ruin(0.4, 2.0, 2.0, 250, seed=3)
    display(pd.Series(_demo if isinstance(_demo, dict) else
                      {"p_ruin": float("nan")}, dtype=float))

# %% [markdown]
# ---
# ## Exercise 5 — `drawdown_brake()`
#
# **Spec.** A brake that pauses trading after a drawdown threshold and resumes
# after a cooldown:
#
# ```python
# drawdown_brake(equity, threshold_pct=10.0, cooldown_bars=120) -> Series[bool]
# ```
#
# Return a boolean Series `allowed`: False while in a brake period, True otherwise.
# Rule: when drawdown from the running peak exceeds `threshold_pct`, disallow the
# next `cooldown_bars` bars; the peak is **not** reset (the brake is anchored to the
# real high-water mark).
#
# **Graded:** on a gently rising equity, everything is allowed; on a monotone fall,
# trading stops after the threshold; the number of blocked bars is at least
# `cooldown_bars`; a full recovery unblocks trading.

# %% [exercise] drawdown_brake
def drawdown_brake(equity: pd.Series, threshold_pct: float = 10.0,
                   cooldown_bars: int = 120) -> pd.Series:
    """False while a drawdown brake is active, True when trading is allowed."""
    raise NotImplementedError("implement drawdown_brake")
# ---SOLUTION---
def drawdown_brake(equity: pd.Series, threshold_pct: float = 10.0,
                   cooldown_bars: int = 120) -> pd.Series:
    """False while a drawdown brake is active, True when trading is allowed."""
    dd = (equity / equity.cummax() - 1.0) * 100.0
    allowed = np.ones(len(equity), dtype=bool)
    until = -1
    ddv = dd.to_numpy()
    for i in range(len(equity)):
        if i <= until:
            allowed[i] = False
            continue
        if ddv[i] <= -abs(threshold_pct):
            until = min(i + cooldown_bars, len(equity) - 1)
            allowed[i] = False
    return pd.Series(allowed, index=equity.index, name="allowed")

# %%
with guard("Exercise 5"):
    rising = pd.Series(np.linspace(10_000, 12_000, 200),
                       index=pd.date_range("2023-01-01", periods=200, freq="h", tz="UTC"))
    falling = pd.Series(np.linspace(10_000, 6_000, 200),
                        index=rising.index)
    check("ex5: rising equity never brakes",
          lambda: bool(drawdown_brake(rising).all()))
    check("ex5: a monotone fall triggers the brake",
          lambda: int((~drawdown_brake(falling)).sum()) > 0)
    check("ex5: the brake lasts at least the cooldown",
          lambda: int((~drawdown_brake(falling, cooldown_bars=50)).sum()) >= 50)
    recovered = pd.concat([falling, pd.Series(
        np.linspace(6_000, 12_000, 300), index=pd.date_range(
            rising.index[-1] + pd.Timedelta("1h"), periods=300, freq="h", tz="UTC"))])
    check("ex5: recovery unblocks trading",
          lambda: bool(drawdown_brake(recovered, cooldown_bars=20).iloc[-1]))

# %% [markdown]
# ---
# ## The experiment: does the brake pay for itself?
#
# A brake is a **path-dependent overlay**: it changes which trades you take based
# on your own equity. Run the same signal with and without it — identical costs,
# identical sizing — and compare. Two possible outcomes:
#
# * lower max drawdown **and** lower return (the brake costs you upside) — the
#   usual result, and a *risk preference* decision, not an optimisation
# * lower max drawdown with **similar** return — a rare genuine free lunch, usually
#   because the strategy is trend-following and the drawdowns cluster

# %%
with guard("Exercises 1-5"):
    rows = []
    for risk_p in (0.5, 1.0, 2.0, 5.0):
        # size each signal bar by risk_to_lots on a 2-ATR stop
        lots_series = pd.Series(0.0, index=bars.index)
        for i in range(100, len(bars), 24):        # re-size every 24 bars
            a = float(ATR14.iloc[i])
            if np.isnan(a) or a <= 0:
                continue
            entry = float(bars["close"].iloc[i])
            stop = entry - 2 * a
            lots_series.iloc[i] = risk_to_lots(10_000, risk_p, entry, stop)
        lots_series = lots_series.replace(0.0, np.nan).ffill().fillna(0.0)
        tgt = SIGNAL.reindex(bars.index) * lots_series

        base = fxe.backtest(bars, tgt, "EURUSD", fxc.CostModel(), initial=10_000)
        _br = drawdown_brake(base.equity, 10.0, 120)
        tgt_b = tgt.where(_br.astype(bool), 0.0) if isinstance(_br, pd.Series) else tgt * 0.0
        braked = fxe.backtest(bars, tgt_b, "EURUSD", fxc.CostModel(), initial=10_000)

        rows.append({
            "risk%": risk_p,
            "avg_lots": round(float(tgt.abs().mean()), 2),
            "leverage": round(notional_leverage(float(tgt.abs().mean()),
                                                float(bars["close"].mean()), 10_000), 2),
            "ret%": round(float(base.stats["return_pct"]), 1),
            "maxDD%": round(float(base.stats["max_dd_pct"]), 1),
            "brake_ret%": round(float(braked.stats["return_pct"]), 1),
            "brake_DD%": round(float(braked.stats["max_dd_pct"]), 1),
        })
    sweep = pd.DataFrame(rows)
    display(sweep)
    print("Note the leverage column: a 2% risk budget on a 2-ATR stop is already")
    print("several times account equity in notional. That is normal, and it is")
    print("the number your broker's margin call is computed from.")

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

with guard("Exercises 1-5"):
    base = fxe.backtest(bars, SIGNAL * 0.1, "EURUSD", fxc.CostModel(), initial=10_000)
    _ds = drawdown_stats(base.equity)
    ds = _ds if isinstance(_ds, dict) else {
        "max_dd_pct": float(base.stats["max_dd_pct"]), "peak_date": None,
        "trough_date": None, "recovery_date": None,
        "duration_days": float("nan"), "recovery_days": float("nan"),
        "underwater_pct": 0.0}

    check("gate: risk sizing matches the 1%/20pip identity",
          lambda: risk_to_lots(10_000, 1.0, 1.0850, 1.0830) == 0.5)
    check("gate: leverage is computed in notional terms",
          lambda: np.isclose(notional_leverage(1.0, 1.085, 10_000), 10.85))
    check("gate: drawdown stats are internally consistent",
          lambda: ds["max_dd_pct"] <= 0 and 0 <= ds["underwater_pct"] <= 100)
    check("gate: drawdown dates are ordered peak -> trough -> recovery",
          lambda: ds["peak_date"] is not None and ds["trough_date"] is not None
          and ds["peak_date"] <= ds["trough_date"])
    check("gate: risk is sized down when the stop is wider",
          lambda: risk_to_lots(10_000, 1.0, 1.0850, 1.0790)
          < risk_to_lots(10_000, 1.0, 1.0850, 1.0830))
    check("gate: drawdown depth matches the equity engine",
          lambda: np.isclose(ds["max_dd_pct"], base.stats["max_dd_pct"], atol=1e-6))
    check("gate: recovery arithmetic is right",
          lambda: np.isclose(recovery_required(ds["max_dd_pct"]),
                             -ds["max_dd_pct"] / (100 + ds["max_dd_pct"]) * 100))
    RL = risk_of_ruin(0.45, 1.5, 1.0, 200)
    RH = risk_of_ruin(0.45, 1.5, 5.0, 200)
    check("gate: ruin probability is monotone in risk",
          lambda: isinstance(RH, dict) and isinstance(RL, dict)
          and RH["p_ruin"] >= RL["p_ruin"])
    check("gate: risk sizing scales linearly in equity",
          lambda: np.isclose(risk_to_lots(20_000, 1.0, 1.0850, 1.0830),
                             2 * risk_to_lots(10_000, 1.0, 1.0850, 1.0830),
                             atol=0.011))
    check("gate: ruin result carries the expected fields",
          lambda: isinstance(RH, dict)
          and {"p_ruin", "median_final_equity", "p05_final_equity"} <= set(RH))

    _b = drawdown_brake(base.equity, 2.0, 120)
    braked = base
    if isinstance(_b, pd.Series):
        braked = fxe.backtest(bars, (SIGNAL * 0.1).where(_b.astype(bool), 0.0),
                              "EURUSD", fxc.CostModel(), initial=10_000)
    check("gate: the brake series is boolean and indexed like the equity",
          lambda: isinstance(_b, pd.Series) and _b.dtype == bool
          and _b.index.equals(base.equity.index))
    delta_dd = braked.stats["max_dd_pct"] - base.stats["max_dd_pct"]
    delta_ret = braked.stats["return_pct"] - base.stats["return_pct"]
    print(f"\n--- brake blocked {int((~_b.astype(bool)).sum()) if isinstance(_b, pd.Series) else 0}"
          f" of {len(bars)} bars ---")
    print("--- brake impact (2% threshold, 120-bar cooldown) ---")
    print(f"maxDD : {base.stats['max_dd_pct']:6.1f}% -> {braked.stats['max_dd_pct']:6.1f}%"
          f"  ({delta_dd:+.1f} pts)")
    print(f"return: {base.stats['return_pct']:6.1f}% -> {braked.stats['return_pct']:6.1f}%"
          f"  ({delta_ret:+.1f} pts)")
    print("A brake that cuts drawdown AND return is a preference, not an edge.")
    print("A brake that cuts drawdown and KEEPS return is worth having.")

# %% [gate] W4D22

# %% [markdown]
# ---
# ## Stretch goal (~25 min)
#
# **Find the risk budget that maximises growth without breaching a ruin
# constraint.** Using `risk_of_ruin` with your strategy's actual win rate and
# reward ratio from Week 2, sweep `risk_pct` from 0.25% to 10% and plot:
#
# * median final equity (the growth you want)
# * `p_ruin` (the risk you cannot take)
#
# Then answer: at what risk % does `p_ruin` exceed 5%, and how does that compare to
# the risk % that maximises median growth? (They will differ, and the gap is the
# cost of prudence — the "Kelly fraction" trade-off.)
#
# ## Reflection
#
# 1. Your strategy's max drawdown was computed on a 2-year sample. Give two reasons
#    the *next* drawdown is likely to be larger, and one design change that
#    addresses each.
# 1. A drawdown brake is path-dependent, which makes it hard to backtest honestly.
#    Name the specific way a naive brake implementation could look better than it
#    is.
#
# ## Tonight's gotcha
#
# **A drawdown brake re-enters at the worst possible moment.** After a cooldown you
# re-enter whatever the signal says *now* — which, after a big loss, is often a
# position the market has already moved against. Measure the brake's effect on
# *both* drawdown and return; a brake that halves your return to halve your
# drawdown is a preference, not an improvement.
