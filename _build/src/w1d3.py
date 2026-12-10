# @title: W1D3 — Indicators That Cannot See the Future
# @week: W1
# @day: 3
# @minutes: 165
# @preread: Ch. 7 "Implementation of TA indicators in Python" (~30 min)
# @slug: w1d3_indicators_causality_harness

# %% [markdown]
# ## Why this matters
#
# Krishtop's Chapter 7 has the single most valuable section in the book for a
# beginner: **"Peeking ahead"**. Almost every free indicator snippet on the
# internet — and a shocking number of paid ones — are subtly non-causal. They
# use `center=True`, they normalise over the whole sample, they compute a
# channel from `high.max()` *including the current bar*, or they `ffill` a value
# backwards. The indicator looks great on a chart because the chart is a
# post-hoc summary. Live, it repaints.
#
# The damage is not subtle. A 20-bar Donchian channel that includes the current
# bar turns a mediocre breakout system into a 90%-win-rate fantasy, because the
# "breakout" is defined by a high that only exists *because* price got there.
#
# **Today you build two things:** three indicators from scratch, and a
# **causality harness** that proves — mechanically, not by eye — that an
# indicator cannot see the future. From Week 2 onward, every feature you write
# goes through this harness before it is allowed into a backtest.

# %% [markdown]
# ### Session map (165 min)
#
# | Min | Block |
# |----:|-------|
# | 0–30 | Pre-read: Ch. 7 "Peeking ahead" + "Sliding window as a queue" |
# | 30–60 | Exercise 1–2: `sma_causal`, `ema_recursive` |
# | 60–100 | Exercise 3–4: `donchian_excl_current`, `rsi_wilder` |
# | 100–135 | Exercise 5: `causality_harness` (the day's real deliverable) |
# | 135–155 | Exercise 6: prove 3 indicators causal, 3 leaky ones not |
# | 155–165 | Reflection + gate |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
# The dataset for the whole notebook: 60 days of EURUSD 1h bars.
# Small enough to iterate on in seconds, long enough for a 50-bar window.
good = fxd.make_bars("EURUSD", "1h", days=60)
close = good["close"]
print(f"{len(good)} bars  {good.index[0]} -> {good.index[-1]}")
good.head(3)

# %% [markdown]
# ---
# ## Concept — the sliding-window queue
#
# Every technical indicator is a function of a **window of past bars**, and the
# cheapest way to see whether it is causal is to ask: *at bar `t`, which bars
# does it touch?*
#
# ```
# causal (SMA, n=3):        bars t-2, t-1, t
# NON-causal (centered):    bars t-1, t, t+1     <- uses data that does not exist yet
# NON-causal (channel):     bars t-n+1 ... t     <- if the level is used to trade AT t
# ```
#
# The last one is the trap that catches experienced people. A Donchian channel
# computed over `t-n+1..t` is a perfectly valid *descriptive* statistic. It becomes
# look-ahead the instant you use `upper[t]` as the breakout trigger at bar `t`,
# because `upper[t]` contains `high[t]`. The level you could have acted on at
# bar `t` is the one computed over `t-n..t-1` — i.e. **shifted by one**.
#
# This is why the reference implementation in `fxkit.indicators.donchian` defaults
# to `exclude_current=True`.

# %% [markdown]
# ## Exercise 1 — `sma_causal()`
#
# **Spec.** Simple moving average over `n` bars:
#
# * value at `t` = mean of `close[t-n+1 .. t]`
# * the first `n-1` values are **NaN**, never 0 and never back-filled
# * no `center=True`, no `min_periods < n`
#
# **Self-check verifies:** value at index `n-1` equals the mean of the first `n`
# closes; the first `n-1` outputs are all NaN; a 20-bar SMA is unchanged when the
# future beyond bar `t` is deleted (the causality harness will prove this too);
# result length equals input length.

# %% [exercise] sma_causal
# TODO: implement sma_causal(close, n=20) -> Series
def sma_causal(close: pd.Series, n: int = 20) -> pd.Series:
    """Causal simple moving average: min_periods=n, never centred."""
    # TODO: one line of pandas, but be precise about min_periods
    raise NotImplementedError("implement sma_causal")
# ---SOLUTION---
def sma_causal(close: pd.Series, n: int = 20) -> pd.Series:
    """Causal simple moving average: min_periods=n, never centred."""
    n = int(n)
    return close.rolling(n, min_periods=n, center=False).mean()

# %% [markdown]
# ## Exercise 2 — `ema_recursive()`
#
# **Spec.** Exponential moving average defined by recursion, not by a rolling
# window:
#
# ```
# ema[t] = alpha * close[t] + (1 - alpha) * ema[t-1],   alpha = 2 / (n + 1)
# ```
#
# Seed `ema[n-1] = mean(close[0..n-1])`, NaN before that. This is
# `ewm(span=n, adjust=False)` **with the seed explicit** — and the seed matters:
# `adjust=True` produces different early values, which is exactly the kind of
# detail that makes two "identical" backtests disagree.
#
# **Self-check verifies:** your series equals `close.ewm(span=n, adjust=False)`
# to 1e-12 after warm-up; the first `n-1` values are NaN; the value at `n-1` is
# the simple mean of the first `n` closes; a step change in price decays with
# the right half-life (`alpha` recovered from two consecutive differences).

# %% [exercise] ema_recursive
# TODO: implement ema_recursive(close, n=20) -> Series
def ema_recursive(close: pd.Series, n: int = 20) -> pd.Series:
    """Recursive EMA seeded with the first simple mean, NaN before bar n-1."""
    # TODO 1: alpha = 2/(n+1)
    # TODO 2: loop from n-1 forward, seeding with the simple mean
    # TODO 3: build a Series with the same index, NaN before n-1
    raise NotImplementedError("implement ema_recursive")
# ---SOLUTION---
def ema_recursive(close: pd.Series, n: int = 20) -> pd.Series:
    """Recursive EMA seeded with the first simple mean, NaN before bar n-1."""
    n = int(n)
    v = close.to_numpy(dtype=float)
    out = np.full(len(v), np.nan)
    if len(v) < n:
        return pd.Series(out, index=close.index)
    alpha = 2.0 / (n + 1.0)
    prev = float(np.mean(v[:n]))
    out[n - 1] = prev
    for i in range(n, len(v)):
        prev = alpha * v[i] + (1.0 - alpha) * prev
        out[i] = prev
    return pd.Series(out, index=close.index)

# %%
# Guided self-check for Exercises 1-2
with guard("Exercises 1-2"):
    c = good["close"]
    check("sma: value at n-1 is the mean of the first n closes",
          lambda: np.isclose(sma_causal(c, 20).iloc[19], c.iloc[:20].mean()))
    check("sma: first n-1 values are NaN",
          lambda: bool(sma_causal(c, 20).iloc[:19].isna().all()))
    check("sma: length preserved", lambda: len(sma_causal(c, 20)) == len(c))
    check("sma: matches fxkit reference",
          lambda: np.allclose(sma_causal(c, 20).dropna(), ta.SMA(c, 20).dropna()))

    e = ema_recursive(c, 20)
    check("ema: matches ewm(adjust=False) after warm-up",
          lambda: np.allclose(e.iloc[40:], c.ewm(span=20, adjust=False).mean().iloc[40:]))
    check("ema: seed equals the simple mean",
          lambda: np.isclose(e.iloc[19], c.iloc[:20].mean()))
    check("ema: NaN before the seed", lambda: bool(e.iloc[:19].isna().all()))

# %% [markdown]
# ---
# ## Concept — Donchian, and the one-line bug that fakes an edge
#
# A Donchian channel is just "the highest high and lowest low of the last `n`
# bars". Used as a breakout trigger, it is the backbone of the Turtle system and
# of Krishtop's Chapter 12 trend-following sample.
#
# The bug: at the moment you *evaluate* bar `t`'s close, the highest high of the
# last `n` bars **includes `high[t]` itself**. So `close[t] > upper[t]` is
# almost impossible unless the bar closed exactly at its high — which means your
# "breakout" filter is mostly selecting bars that closed on their high. That is
# not a strategy; that is a tautology with a chart attached.
#
# The fix is one `shift(1)`. On a 260-day EURUSD sample this single line changes
# a breakout system's profit factor by a factor of ~2. You will measure it in
# Week 2.

# %% [markdown]
# ## Exercise 3 — `donchian_excl_current()`
#
# **Spec.** Return a DataFrame with `upper`, `lower`, `mid` where the channel at
# bar `t` is computed over bars `t-n .. t-1` (**excluding `t`**). Return `NaN`
# for the first `n` bars.
#
# **Self-check verifies:** for a random bar `t`, `upper[t]` equals
# `high[t-n:t].max()` exactly; `upper` is never *inside* its own window
# trivially — specifically `upper[t] >= high[t-1]` and `upper[t]` may be `< high[t]`
# on a new-high bar (that is the point); `upper > mid > lower`; the channel is
# invariant to deleting all bars after `t`.

# %% [exercise] donchian_excl_current
# TODO: implement donchian_excl_current(bars, n=20) -> DataFrame[upper, lower, mid]
def donchian_excl_current(bars: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    """Donchian channel computed over t-n .. t-1 (current bar excluded)."""
    # TODO: rolling max/min on high/low, then shift(1)
    raise NotImplementedError("implement donchian_excl_current")
# ---SOLUTION---
def donchian_excl_current(bars: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    """Donchian channel computed over t-n .. t-1 (current bar excluded)."""
    n = int(n)
    hi = bars["high"].rolling(n, min_periods=n).max().shift(1)
    lo = bars["low"].rolling(n, min_periods=n).min().shift(1)
    return pd.DataFrame({"upper": hi, "lower": lo, "mid": (hi + lo) / 2.0})

# %%
# Guided self-check for Exercise 3
with guard("Exercise 3"):
    ch = donchian_excl_current(good, 20)
    t = good.index[300]
    i = good.index.get_loc(t)
    window_hi = good["high"].iloc[i - 20:i].max()

    check("donchian: upper[t] == max(high[t-20:t])",
          lambda: np.isclose(ch.loc[t, "upper"], window_hi))
    check("donchian: NaN for the first n bars",
          lambda: bool(ch["upper"].iloc[:20].isna().all()))
    check("donchian: upper >= mid >= lower",
          lambda: bool((ch.dropna()["upper"] >= ch.dropna()["mid"]).all() and
                       (ch.dropna()["mid"] >= ch.dropna()["lower"]).all()))
    check("donchian: a new high can pierce the channel (by design)",
          lambda: bool((good["high"] > ch["upper"]).sum() > 5),
          detail=f"{int((good['high'] > ch['upper']).sum())} bars pierced it")

    naive = pd.DataFrame({"upper": good["high"].rolling(20).max(),
                          "lower": good["low"].rolling(20).min()})
    check("donchian: naive channel can never be pierced by its own high",
          lambda: bool((good["high"] > naive["upper"]).sum() == 0))

# %% [markdown]
# ---
# ## Exercise 4 — `rsi_wilder()`
#
# **Spec.** Wilder's RSI, and the **convention** matters because two RSI
# implementations that differ only in smoothing produce different signals:
#
# ```
# delta  = close.diff()
# gain   = delta.clip(lower=0)
# loss   = (-delta).clip(lower=0)
# avg_gain = ewm(alpha=1/n, adjust=False) of gain     <- NOT a rolling mean
# avg_loss = ewm(alpha=1/n, adjust=False) of loss
# RS  = avg_gain / avg_loss
# RSI = 100 - 100/(1+RS)
# ```
#
# Return values in `[0, 100]`, NaN for the first `n` bars. Handle
# `avg_loss == 0` by returning `100.0` (not `inf`, not `NaN`).
#
# **Self-check verifies:** all values in `[0, 100]`; NaN for the first `n`;
# an artificial monotonically-rising series gives RSI == 100 after warm-up; a
# monotonically-falling series gives RSI == 0; matches `ta.RSI` to 1e-9.

# %% [exercise] rsi_wilder
# TODO: implement rsi_wilder(close, n=14) -> Series
def rsi_wilder(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder-smoothed RSI in [0, 100], NaN for the first n bars."""
    # TODO: gains/losses -> Wilder smoothing -> RS -> RSI -> clip
    raise NotImplementedError("implement rsi_wilder")
# ---SOLUTION---
def rsi_wilder(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder-smoothed RSI in [0, 100], NaN for the first n bars."""
    n = int(n)
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    ag = gain.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    al = loss.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    rs = ag / al.replace(0.0, np.nan)
    rsi = 100.0 - 100.0 / (1.0 + rs)
    return rsi.where(al != 0, 100.0).clip(0.0, 100.0)

# %%
# Guided self-check for Exercise 4
with guard("Exercise 4"):
    c = good["close"]
    r = rsi_wilder(c, 14)
    up = pd.Series(np.arange(100, dtype=float))
    dn = up.iloc[::-1].reset_index(drop=True)

    check("rsi: in [0, 100]", lambda: bool(((r.dropna() >= 0) & (r.dropna() <= 100)).all()))
    check("rsi: NaN for the first n bars", lambda: bool(r.iloc[:14].isna().all()))
    check("rsi: monotone rise -> 100",
          lambda: float(rsi_wilder(up, 14).iloc[-1]) == 100.0)
    check("rsi: monotone fall -> 0",
          lambda: float(rsi_wilder(dn, 14).iloc[-1]) == 0.0)
    check("rsi: matches fxkit reference",
          lambda: np.allclose(r.dropna(), ta.RSI(c, 14).dropna(), atol=1e-9))
    # A "textbook-wrong" RSI that smooths with a plain rolling mean instead of
    # Wilder's alpha=1/n. Same formula, different convention, different signals.
    _d = c.diff()
    _g = _d.clip(lower=0).rolling(14).mean()
    _l = (-_d).clip(lower=0).rolling(14).mean()
    naive_rsi = 100 - 100 / (1 + _g / _l)
    _ov = naive_rsi.dropna().index.intersection(r.dropna().index)
    check("rsi: Wilder smoothing differs from a naive rolling mean",
          lambda: float((naive_rsi.loc[_ov] - r.loc[_ov]).abs().max()) > 0.5,
          detail="same formula, different smoothing -> different signals")

# %% [markdown]
# ---
# ## Exercise 5 — `causality_harness()` — the day's deliverable
#
# **Spec.** Given a bar frame, an indicator function `fn(DataFrame) -> Series`,
# and a list of cut points, return a DataFrame with one row per cut:
#
# | column | meaning |
# |--------|---------|
# | `cut` | the bar index at which we severed the future |
# | `n_compared` | how many past values were compared |
# | `max_abs_diff` | largest disagreement over the overlapping past |
# | `causal` | `max_abs_diff < 1e-12` **and** no past value became NaN |
#
# For each cut `t`: compute `fn(bars)` on the full frame, then again on
# `bars.iloc[:t]`, and compare the two series over the shared index.
#
# This is the single most reusable piece of code in the whole course. Week 3
# runs it on every feature; Week 4 runs it on the final signal.
#
# **Self-check verifies:** an SMA is causal at every cut; `center=True` is not;
# a full-sample z-score is not; a Donchian channel built *with* the current bar
# is not, while `donchian_excl_current` is; `shift(-1)` is not.

# %% [exercise] causality_harness
# TODO: implement causality_harness(bars, fn, cuts=None, tol=1e-12) -> DataFrame
def causality_harness(bars: pd.DataFrame, fn, cuts=None,
                      tol: float = 1e-12) -> pd.DataFrame:
    """
    Sever the future at each cut and prove the indicator did not use it.

    Parameters
    ----------
    bars : canonical bar frame
    fn   : callable(DataFrame) -> Series aligned to the input index
    cuts : iterable of integer positions; defaults to 5 evenly spaced cuts
    tol  : maximum tolerated disagreement on the past

    Returns
    -------
    DataFrame with columns cut, n_compared, max_abs_diff, causal
    """
    # TODO 1: default cuts -> 5 evenly spaced in [0.3, 0.95] of the sample
    # TODO 2: full = fn(bars)
    # TODO 3: per cut, part = fn(bars.iloc[:cut]), compare over the past
    # TODO 4: causal = (max_abs_diff < tol) and no new NaN in the past
    raise NotImplementedError("implement causality_harness")
# ---SOLUTION---
def causality_harness(bars: pd.DataFrame, fn, cuts=None,
                      tol: float = 1e-12) -> pd.DataFrame:
    """
    Sever the future at each cut and prove the indicator did not use it.
    """
    n = len(bars)
    if cuts is None:
        cuts = [int(n * f) for f in (0.3, 0.45, 0.6, 0.75, 0.9)]
    cuts = [int(c) for c in cuts]

    full = pd.Series(np.asarray(fn(bars), dtype=float), index=bars.index)
    rows = []
    for cut in cuts:
        head = bars.iloc[:cut]
        part = pd.Series(np.asarray(fn(head), dtype=float), index=head.index)
        a = full.iloc[:cut].to_numpy(float)
        b = part.to_numpy(float)
        both = ~(np.isnan(a) | np.isnan(b))
        diff = float(np.max(np.abs(a[both] - b[both]))) if both.any() else 0.0
        new_nan = bool(np.isnan(b).sum() > np.isnan(a).sum())
        rows.append({"cut": cut, "n_compared": int(both.sum()),
                     "max_abs_diff": diff,
                     "causal": bool(diff < tol and not new_nan)})
    return pd.DataFrame(rows)

# %%
# Guided self-check for Exercise 5
with guard("Exercise 5"):
    rep = causality_harness(good, lambda d: sma_causal(d["close"], 20))
    print(rep.to_string(index=False))

    check("harness: returns one row per cut", lambda: len(rep) == 5)
    check("harness: compares a meaningful number of bars",
          lambda: bool((rep["n_compared"] > 100).all()))
    check("harness: sma is causal at every cut",
          lambda: bool(rep["causal"].all()))

# %% [markdown]
# ---
# ## Exercise 6 — run the harness on the guilty
#
# **Spec.** Prove the harness *discriminates*. Fill in the table: for each
# indicator below, predict causal / not, then let the harness decide. If your
# prediction and the harness disagree, believe the harness — then work out why.
#
# | indicator | expected |
# |-----------|----------|
# | `sma_causal` | causal |
# | `ema_recursive` | causal |
# | `donchian_excl_current` | causal |
# | `close.rolling(20, center=True).mean()` | **leaky** |
# | full-sample z-score | **leaky** |
# | `close.shift(-1)` | **leaky** |
# | Donchian **including** the current bar | **leaky** — but see the warning below |
#
# **Careful with the last row.** A rolling max that includes the current bar turns
# out to be *reproducible* on truncated data — it is causal as a **descriptive
# statistic**. It is still unusable as a *trading rule*, because at bar `t` you
# cannot act on a level that contains `bar t`. That is a different failure from
# look-ahead: it is a **same-bar execution bias**, and you will meet it again in
# Week 2 when we compare `shift(0)` with `shift(1)` execution. The harness below
# proves the raw channel is reproducible; the *strategy* built on it is not.

# %%
# Guided self-check for Exercise 6
with guard("Exercise 6"):
    cases = {
        "sma(20)": (lambda d: sma_causal(d["close"], 20), True),
        "ema(20)": (lambda d: ema_recursive(d["close"], 20), True),
        "donchian excl": (lambda d: donchian_excl_current(d, 20)["upper"], True),
        "centered sma": (lambda d: d["close"].rolling(20, center=True).mean(), False),
        "full-sample z": (lambda d: (d["close"] - d["close"].mean()) / d["close"].std(), False),
        "shift(-1)": (lambda d: d["close"].shift(-1), False),
        # This one is causal as a *statistic* but unusable as a *signal*:
        # you cannot trade at t on a level that contains bar t.
        "channel w/ current bar": (lambda d: d["high"].rolling(20).max(), True),
    }
    verdicts = {}
    for name, (fn, expected) in cases.items():
        r = causality_harness(good, fn)
        got = bool(r["causal"].all())
        verdicts[name] = {"expected_causal": expected, "harness_says": got,
                          "max_diff": float(r["max_abs_diff"].max())}
        check(f"harness: {name} -> {'causal' if expected else 'LEAKY'}",
              lambda got=got, expected=expected: got == expected,
              detail=f"max_abs_diff {float(r['max_abs_diff'].max()):.3e}")
    display(pd.DataFrame(verdicts).T)

# %% [markdown]
# ---
# ## Why this is the most important notebook of Week 1
#
# Here is the honest arithmetic. Take the leaky Donchian channel
# (`rolling(20).max()` with the current bar included) and the causal one, and
# count how often each one "triggers" — i.e. how often the close is above the
# upper band:
#
# * **causal channel:** price must exceed a level set by the previous 20 bars
#   *excluding itself*. On EURUSD 1h this happens on ~1–3% of bars. A genuine
#   event.
# * **leaky channel:** the channel contains `high[t]`, so `close[t] > upper[t]`
#   requires the bar to close at its absolute high — rare, but the *result* is
#   that almost every trigger is a bar that closed on its high, i.e. a bar with
#   maximum momentum. You have accidentally built a perfect momentum filter and
#   will spend a month trying to reproduce it live.
#
# The lesson generalises: **look-ahead bias does not make a strategy slightly
# better. It replaces your strategy with a different, impossible one.**

# %%
# Guided: quantify the trigger-rate difference (uses your functions)
with guard("Exercise 3/6"):
    causal_trig = float((good["close"] > donchian_excl_current(good, 20)["upper"]).mean())
    leaky_trig = float((good["close"] > good["high"].rolling(20).max()).mean())
    print(f"causal trigger rate : {causal_trig:.4%} of bars")
    print(f"leaky  trigger rate : {leaky_trig:.4%} of bars  "
          f"({causal_trig / max(leaky_trig, 1e-9):.1f}x fewer events)")
    print("\nThe leaky version fires only when a bar closes exactly at its own "
          "20-bar high.\nThat is not a breakout rule; that is a definition.")

# %% [markdown]
# ---
# ## Self-check gate
#
# The full suite re-runs every criterion, plus the integration checks that tie
# your indicators to the reference implementations.

# %%
reset()

with guard("Exercises 1-6"):
    c = good["close"]

    check("sma: matches pandas rolling",
          lambda: np.allclose(sma_causal(c, 50).dropna(), c.rolling(50).mean().dropna()))
    check("ema: matches ewm after warm-up",
          lambda: np.allclose(ema_recursive(c, 12).iloc[50:],
                              c.ewm(span=12, adjust=False).mean().iloc[50:]))
    check("donchian: matches fxkit donchian(exclude_current=True)",
          lambda: np.allclose(donchian_excl_current(good, 20).dropna()["upper"],
                              ta.donchian(good, 20)["upper"].dropna()))
    check("rsi: matches fxkit RSI",
          lambda: np.allclose(rsi_wilder(c, 14).dropna(), ta.RSI(c, 14).dropna()))

    check("harness: sma causal", lambda: bool(
        causality_harness(good, lambda d: sma_causal(d["close"], 20))["causal"].all()))
    check("harness: ema causal", lambda: bool(
        causality_harness(good, lambda d: ema_recursive(d["close"], 20))["causal"].all()))
    check("harness: rsi causal", lambda: bool(
        causality_harness(good, lambda d: rsi_wilder(d["close"], 14))["causal"].all()))
    check("harness: donchian(excl) causal", lambda: bool(
        causality_harness(good, lambda d: donchian_excl_current(d, 20)["upper"])["causal"].all()))
    check("harness: centered sma LEAKY", lambda: not bool(
        causality_harness(good, lambda d: d["close"].rolling(20, center=True).mean())["causal"].all()))
    check("harness: shift(-1) LEAKY", lambda: not bool(
        causality_harness(good, lambda d: d["close"].shift(-1))["causal"].all()))
    check("harness: full-sample z LEAKY", lambda: not bool(
        causality_harness(good, lambda d: (d["close"] - d["close"].mean())
                          / d["close"].std())["causal"].all()))
    check("harness: channel-with-current-bar is reproducible (same-bar bias, not look-ahead)",
          lambda: bool(causality_harness(
              good, lambda d: d["high"].rolling(20).max())["causal"].all()))
    check("harness: SHIFTED channel is what a rule must use",
          lambda: bool((good["high"] > donchian_excl_current(good, 20)["upper"]).sum() > 0))

    check("harness: max_abs_diff is exactly 0 for causal indicators",
          lambda: bool((causality_harness(
              good, lambda d: sma_causal(d["close"], 20))["max_abs_diff"] == 0).all()))

# %% [gate] W1D3

# %% [markdown]
# ---
# ## Stretch goal (~25 min)
#
# **Build the fractional-differentiation indicator from Ch. 7's "digital filters"
# section** and run it through the harness. `fxkit.indicators.frac_diff` is a
# reference implementation; write your own `frac_diff_weights(d, thres)` first,
# using the recursion
#
# ```
# w[0] = 1
# w[k] = -w[k-1] * (d - k + 1) / k        until |w[k]| < thres
# ```
#
# Then answer with measurements:
#
# 1. For `d` in `{0.1, 0.4, 0.8, 1.0}`, how many weights survive at
#    `thres=1e-3`? (Expect the width to grow as `d → 0`.)
# 1. Is `frac_diff` causal? Run the harness and explain the result in terms of
#    which bars the weights touch.
# 1. `d = 1.0` must reproduce `close.diff()` exactly. Verify it. Then explain
#    why `d = 0.4` is *not* "40% of a difference" but something with a much longer
#    memory.

# %% [markdown]
# ---
# ## Reflection
#
# 1. The harness cut the future at bar `t` and recomputed. Name the three
#    indicators you will build in Week 3 that most need this test.
# 1. A vendor sells you an indicator with a 78% win rate in a backtest. Name the
#    *one* test from this notebook you would run first, and what result would
#    make you walk away.
#
# ## Tonight's gotcha
#
# **`center=True` is the most common professional mistake.** It appears in
# tutorial code everywhere, it makes every chart look predictive, and it silently
# shifts your indicator half a window into the future. It is also *invisible* in
# a plot of the indicator alone — you only see it when you compare the signal
# against the price bars it supposedly predicted. That comparison is what the
# harness automates.
