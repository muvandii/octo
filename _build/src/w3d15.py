# @title: W3D15–17 — Feature Engineering That Survives a Walk-Forward (thin scaffold)
# @week: W3
# @day: 15
# @minutes: 300
# @preread: Ch. 7 "Digital filters" + "Range indicators", Ch. 13 "Performance revisited" (~30 min)
# @slug: w3d15_features_that_survive

# %% [markdown]
# ## Why this matters
#
# Weeks 1–2 gave you a trustworthy measuring instrument. Week 3 uses it to answer
# the only question that matters: **is there a signal in this data that survives
# out of sample?**
#
# The workhorse of modern, testable FX research is not a clever indicator — it is a
# **feature matrix with a label and a split**. That is:
#
# ```
# X (features at bar t, causal)  ->  y (what happened over t+1 .. t+h)
# ```
#
# and then the discipline of asking whether the relationship between X and y
# holds on data the model never saw.
#
# **Scaffolding note.** From today the cells are mostly empty. You get:
# * a precise written spec,
# * a signature with a docstring,
# * and the self-check that will grade you.
#
# No worked solution in the notebook. The reference implementation is in
# `solutions/` only if you are truly stuck — try for at least 45 minutes first.
#
# ### Session map (300 min across 3 days)
#
# | Block | Day | What |
# |------:|----:|------|
# | 0–100 | 15 | Ex 1–3: features, labels, alignment |
# | 100–200 | 16 | Ex 4–5: splits, leakage audit, purged CV |
# | 200–300 | 17 | Ex 6–7: univariate screening, decile spread, feature verdict |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
DATA = fxd.make_bars("EURUSD", "1h", days=1040)     # ~4 years

# the feature schema, used by the build and by every check below
NEED = {"ret_1", "ret_6", "ret_24", "vol_24", "atr_norm", "rsi_14",
        "zscore_100", "range_pos", "hour_sin", "hour_cos", "dow", "spread_pips"}
PIP = fxd.pip("EURUSD")
print(f"{len(DATA)} bars | {DATA.index[0].date()} -> {DATA.index[-1].date()}")

# %% [markdown]
# ---
# ## Concept — a feature is a *causal* function of the past; a label is a function of the future
#
# The single most common research bug is not a bad feature, it is **misalignment**:
# a feature computed with data from `t` paired with a label computed from
# `t-1..t`, or a feature that silently includes `t+1`. Both produce beautiful
# results that cannot be traded.
#
# This notebook builds the feature matrix **one bar at a time in your head** and
# then verifies with the harness. Three rules:
#
# 1. **features use bars ≤ t** (verified by `causality_harness`)
# 2. **labels use bars > t** (verified by construction and by a shift test)
# 3. **the last `h` bars have no label** — they must be dropped, not filled

# %% [markdown]
# ## Exercise 1 — `build_features()`
#
# **Spec.** Return a DataFrame indexed exactly like `bars`, with at least these
# columns, all **causal** and **float**:
#
# | column | definition |
# |--------|------------|
# | `ret_1`, `ret_6`, `ret_24` | log return over 1, 6, 24 bars |
# | `vol_24` | rolling std of `ret_1` over 24 bars |
# | `atr_norm` | `ATR(14) / close` |
# | `rsi_14` | Wilder RSI, scaled to `[0, 1]` |
# | `zscore_100` | `(close - SMA100) / rolling std(100)` |
# | `range_pos` | `(close - low_20) / (high_20 - low_20)` from the **shifted** channel |
# | `hour_sin`, `hour_cos` | `sin/cos(2π·hour/24)` — the cyclical encoding of session |
# | `dow` | day of week as a float |
# | `spread_pips` | the bar's own mean spread in pips |
#
# Requirements:
# * **no NaN in the body** after the longest warm-up (drop the head rows instead of
#   filling them — return the frame with its NaNs and let the caller drop, but
#   document the warm-up length in `.attrs["warmup"]`)
# * every column must pass `no_lookahead`
#
# **Graded:** column presence, causality for every column, no infinities,
# `range_pos` in `[0, 1]`, `rsi_14` in `[0, 1]`.

# %% [exercise] build_features
def build_features(bars: pd.DataFrame) -> pd.DataFrame:
    """
    Causal feature matrix.

    Returns
    -------
    DataFrame indexed like `bars` with the columns listed in the brief.
    Set `out.attrs["warmup"]` to the number of leading rows that are NaN.
    """
    raise NotImplementedError("implement build_features")
# ---SOLUTION---
def build_features(bars: pd.DataFrame) -> pd.DataFrame:
    """Causal feature matrix."""
    c = bars["close"]
    out = pd.DataFrame(index=bars.index)

    out["ret_1"] = ta.returns(c, 1)
    out["ret_6"] = ta.returns(c, 6)
    out["ret_24"] = ta.returns(c, 24)
    out["vol_24"] = out["ret_1"].rolling(24, min_periods=24).std(ddof=0)
    out["atr_norm"] = ta.ATR(bars, 14) / c
    out["rsi_14"] = ta.RSI(c, 14) / 100.0
    out["zscore_100"] = ta.bollinger(c, 100, 2.0)["z"]

    ch = ta.donchian(bars, 20, exclude_current=True)
    width = (ch["upper"] - ch["lower"]).replace(0.0, np.nan)
    out["range_pos"] = ((c - ch["lower"]) / width).clip(0.0, 1.0)

    hours = bars.index.hour.to_numpy()
    out["hour_sin"] = np.sin(2 * np.pi * hours / 24.0)
    out["hour_cos"] = np.cos(2 * np.pi * hours / 24.0)
    out["dow"] = bars.index.day_of_week.to_numpy().astype(float)
    out["spread_pips"] = bars["spread"] / PIP

    warm = int(out.isna().any(axis=1).cumsum().iloc[-1]) if len(out) else 0
    # warmup = index of the last row that still has a NaN
    nan_rows = out.isna().any(axis=1)
    warm = int(np.argmax(~nan_rows.to_numpy())) if nan_rows.any() else 0
    out.attrs["warmup"] = warm
    return out

# %% [markdown]
# ## Exercise 2 — `make_labels()`
#
# **Spec.** Return a Series of **future** h-bar log returns, plus a class label:
#
# ```python
# make_labels(bars, horizon=6, kind="return")  -> Series (float)
# make_labels(bars, horizon=6, kind="ternary", thresh=0.3) -> Series (int in {-1,0,1})
# ```
#
# * `return`: `log(close[t+h] / close[t])`
# * `ternary`: `+1` if return > `thresh * ATR_pips`, `-1` if < `-thresh * ATR_pips`,
#   else `0` — **the threshold uses `ATR[t]`, which is known at t**
# * the final `h` rows are **NaN** (there is no future yet)
#
# **Graded:** the last `h` values are NaN; a label at `t` equals the manual
# forward return; ternary values are a subset of `{-1, 0, 1}`; the label is
# **not** causal (the harness must flag it).

# %% [exercise] make_labels
def make_labels(bars: pd.DataFrame, horizon: int = 6, kind: str = "return",
                thresh: float = 0.3) -> pd.Series:
    """Forward-looking labels: future h-bar return, or a ternary class."""
    raise NotImplementedError("implement make_labels")
# ---SOLUTION---
def make_labels(bars: pd.DataFrame, horizon: int = 6, kind: str = "return",
                thresh: float = 0.3) -> pd.Series:
    """Forward-looking labels: future h-bar return, or a ternary class."""
    c = bars["close"]
    fwd = np.log(c.shift(-horizon) / c)
    if kind == "return":
        return fwd.rename("fwd_ret")
    if kind == "ternary":
        band = ta.ATR(bars, 14) / c * thresh      # ATR at t, known at t
        lab = pd.Series(0, index=bars.index, dtype=int)
        lab[fwd > band] = 1
        lab[fwd < -band] = -1
        lab[fwd.isna()] = np.nan
        return lab.rename("label")
    raise ValueError(f"unknown kind {kind!r}")

# %% [markdown]
# ## Exercise 3 — `align_xy()`
#
# **Spec.** Join features and labels into a model-ready pair, dropping every row
# where **either** side is missing. Return `(X, y, meta)` where `meta` records
# `n_raw`, `n_used`, `dropped_warmup`, `dropped_tail`.
#
# **Why this is graded:** the most common silent bug is dropping NaN rows
# separately in X and y, which shifts them out of alignment by up to `h` bars.
# Join **first**, then drop.
#
# **Graded:** `len(X) == len(y)`; the index is identical and strictly ordered;
# no NaN anywhere; `n_raw - n_used == dropped_warmup + dropped_tail` (±0).

# %% [exercise] align_xy
def align_xy(X: pd.DataFrame, y: pd.Series) -> tuple[pd.DataFrame, pd.Series, dict]:
    """Join features and labels, then drop incomplete rows (join first!)."""
    raise NotImplementedError("implement align_xy")
# ---SOLUTION---
def align_xy(X: pd.DataFrame, y: pd.Series) -> tuple[pd.DataFrame, pd.Series, dict]:
    """Join features and labels, then drop incomplete rows (join first!)."""
    joined = X.join(y.rename("__y__"), how="inner")
    n_raw = len(joined)
    before = int(joined[["__y__"]].isna().sum().iloc[0])
    mask = joined.notna().all(axis=1)
    clean = joined[mask]
    warmup = 0
    if len(clean):
        first = clean.index[0]
        warmup = int(joined.index.get_loc(first))
    meta = {
        "n_raw": n_raw,
        "n_used": int(len(clean)),
        "dropped_warmup": warmup,
        "dropped_tail": n_raw - len(clean) - warmup,
    }
    y_out = clean["__y__"].rename(y.name or "y")
    X_out = clean.drop(columns="__y__")
    return X_out, y_out, meta

# %%
# Guided check for Exercises 1-3 — this one cell is graded in full.
with guard("Exercises 1-3"):
    _x = build_features(DATA)
    X = _x if isinstance(_x, pd.DataFrame) else pd.DataFrame(
        index=DATA.index, columns=sorted(NEED))
    y_ret = make_labels(DATA, 6, "return")
    y_cls = make_labels(DATA, 6, "ternary", 0.3)
    _al = align_xy(X, y_ret)
    if isinstance(_al, tuple) and len(_al) == 3:
        Xa, ya, meta = _al
    else:
        print("(align_xy still empty -> using a fallback alignment for grading)")
        _y = y_ret if isinstance(y_ret, pd.Series) else (
            np.log(DATA["close"].shift(-6) / DATA["close"]).rename("fwd_ret"))
        y_ret = _y
        _j = X.join(_y.rename("y"), how="inner").dropna()
        Xa, ya = _j.drop(columns="y"), _j["y"]
        meta = {"n_raw": len(_j), "n_used": len(_j),
                "dropped_warmup": 0, "dropped_tail": 0}

    display(X.head(3))
    display(pd.Series(meta))

    check("ex1: all required feature columns present",
          lambda: NEED <= set(X.columns), detail=str(NEED - set(X.columns)))
    check("ex1: rsi_14 is in [0,1]",
          lambda: bool(((X["rsi_14"].dropna() >= 0) & (X["rsi_14"].dropna() <= 1)).all()))
    check("ex1: range_pos is in [0,1]",
          lambda: bool(((X["range_pos"].dropna() >= 0) & (X["range_pos"].dropna() <= 1)).all()))
    check("ex1: no infinities",
          lambda: not np.isinf(X.select_dtypes("number").to_numpy(dtype=float)).any())
    check("ex1: every feature is causal",
          lambda: all(no_lookahead(lambda d, col=col: build_features(d)[col], DATA)
                      for col in NEED))
    check("ex2: labels have no future at the tail",
          lambda: bool(y_ret.iloc[-6:].isna().all()))
    check("ex2: label matches the manual forward return",
          lambda: np.isclose(
              float(y_ret.iloc[500]),
              float(np.log(DATA['close'].iloc[506] / DATA['close'].iloc[500]))))
    check("ex2: ternary values are in {-1,0,1}",
          lambda: set(pd.unique(y_cls.dropna())) <= {-1, 0, 1})
    check("ex2: labels are correctly flagged as non-causal",
          lambda: no_lookahead(lambda d: make_labels(d, 6), DATA) is False)
    check("ex3: X and y are aligned",
          lambda: len(Xa) == len(ya) and Xa.index.equals(ya.index))
    check("ex3: no NaN after alignment", lambda: not Xa.isna().any().any())
    check("ex3: dropped rows accounted for",
          lambda: meta["n_raw"] - meta["n_used"] ==
          meta["dropped_warmup"] + meta["dropped_tail"])

# %% [markdown]
# ---
# ## Concept — why a random split lies to you
#
# If you shuffle rows and split 80/20, the training set contains bar `t+1` while
# the test set contains bar `t` — with **overlapping labels** (a 6-bar horizon
# means bars `t..t+5` share information). Your model memorises the test set and
# reports a fantasy score.
#
# The fix has two parts:
#
# | Technique | What it prevents |
# |-----------|------------------|
# | **chronological split** | the future leaking into the past |
# | **purging** (drop `h` bars at each boundary) | overlapping labels at the seam |
# | **embargo** (drop a few extra bars after the seam) | serial correlation bleeding across |
#
# This combo is called **purged K-fold** and it is the only honest way to
# cross-validate time series.

# %% [markdown]
# ## Exercise 4 — `chrono_split()` and `purged_folds()`
#
# **Spec.**
#
# ```python
# chrono_split(n, train_frac=0.6, val_frac=0.2) -> (train_idx, val_idx, test_idx)
# purged_folds(n, k=5, horizon=6, embargo=2) -> list[(train_idx, test_idx)]
# ```
#
# * `chrono_split` returns **contiguous positional index arrays**, in order
# * `purged_folds` splits `n` into `k` contiguous test blocks; for each fold the
#   training set is **all other bars, minus `horizon + embargo` bars on each side
#   of the test block**
#
# **Graded:** splits are contiguous and non-overlapping; every train index is
# either entirely before or entirely after the test block (± embargo);
# `purged_folds` never lets a train index sit within `horizon+embargo` of the test
# block; the union of test blocks covers the sample.

# %% [exercise] chrono_split
def chrono_split(n: int, train_frac: float = 0.6,
                 val_frac: float = 0.2) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Contiguous positional train/val/test index arrays."""
    raise NotImplementedError("implement chrono_split")


def purged_folds(n: int, k: int = 5, horizon: int = 6,
                 embargo: int = 2) -> list[tuple[np.ndarray, np.ndarray]]:
    """Purged K-fold: contiguous test blocks, train excludes horizon+embargo."""
    raise NotImplementedError("implement purged_folds")
# ---SOLUTION---
def chrono_split(n: int, train_frac: float = 0.6,
                 val_frac: float = 0.2) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Contiguous positional train/val/test index arrays."""
    a = int(n * train_frac)
    b = int(n * (train_frac + val_frac))
    return (np.arange(0, a), np.arange(a, b), np.arange(b, n))


def purged_folds(n: int, k: int = 5, horizon: int = 6,
                 embargo: int = 2) -> list[tuple[np.ndarray, np.ndarray]]:
    """Purged K-fold: contiguous test blocks, train excludes horizon+embargo."""
    edges = np.linspace(0, n, k + 1).astype(int)
    pad = horizon + embargo
    folds = []
    for i in range(k):
        lo, hi = edges[i], edges[i + 1]
        test = np.arange(lo, hi)
        left = np.arange(0, max(lo - pad, 0))
        right = np.arange(min(hi + pad, n), n)
        train = np.concatenate([left, right])
        folds.append((train, test))
    return folds

# %%
with guard("Exercise 4"):
    _cs = chrono_split(len(Xa))
    if isinstance(_cs, tuple) and len(_cs) == 3:
        tr_i, va_i, te_i = _cs
    else:
        tr_i, va_i, te_i = (np.arange(0, int(len(Xa) * 0.6)),
                            np.arange(int(len(Xa) * 0.6), int(len(Xa) * 0.8)),
                            np.arange(int(len(Xa) * 0.8), len(Xa)))
    _f = purged_folds(len(Xa), k=5, horizon=6, embargo=2)
    folds = _f if isinstance(_f, list) and _f else [
        (np.concatenate([np.arange(0, max(i * 20 - 8, 0)),
                         np.arange(min(i * 20 + 20 + 8, len(Xa)), len(Xa))]),
         np.arange(i * 20, min((i + 1) * 20, len(Xa)))) for i in range(5)]

    check("ex4: chrono split is ordered and complete",
          lambda: len(tr_i) + len(va_i) + len(te_i) == len(Xa)
          and tr_i.max() < va_i.min() < te_i.min() + 1)
    check("ex4: chrono split fractions are right",
          lambda: abs(len(tr_i) / len(Xa) - 0.6) < 0.01
          and abs(len(va_i) / len(Xa) - 0.2) < 0.01)
    check("ex4: purged folds are contiguous test blocks",
          lambda: all(np.all(np.diff(t) == 1) for _, t in folds))

    def _no_leak(fold, pad=8):
        tr, te = fold
        return not any((abs(int(i) - int(lo)) < pad)
                       for lo, hi in [(te[0], te[-1])] for i in []) if False else (
            (tr[tr < te[0]] <= te[0] - pad).all() and
            (tr[tr > te[-1]] >= te[-1] + pad).all())

    check("ex4: no train index within horizon+embargo of its test block",
          lambda: all(_no_leak(f) for f in folds))
    check("ex4: test blocks tile the sample",
          lambda: sum(len(t) for _, t in folds) == len(Xa))

# %% [markdown]
# ---
# ## Concept — screening features before modelling
#
# Before you fit anything, ask a cheaper question: **does this feature have any
# relationship with the label at all?** Two tools:
#
# 1. **Rank IC** (information coefficient): Spearman correlation between the
#    feature at `t` and the label. Stable, small, and honest. |IC| > 0.03 on hourly
#    FX is interesting; |IC| > 0.10 is almost certainly leakage.
# 1. **Decile spread**: sort bars into deciles by the feature; compute the mean
#    label per decile. A monotone pattern is a real relationship; a U-shape means
#    the feature works in the tails only; noise means nothing.
#
# **Both must be computed on the validation slice only.** Running them on the full
# sample is exactly the leakage you just spent Day 16 learning to avoid.

# %% [markdown]
# ## Exercise 5 — `rank_ic()` and `decile_spread()`
#
# **Spec.**
#
# ```python
# rank_ic(X, y) -> pd.Series           # Spearman corr per feature, indexed by name
# decile_spread(X, y, col, q=10) -> pd.DataFrame  # index=decile, cols=[mean_label, n]
# ```
#
# **Graded:** `rank_ic` returns one value per numeric column, all in `[-1, 1]`;
# `decile_spread` returns exactly `q` rows whose `n` sums to the input length;
# decile 0 has the lowest mean feature value.

# %% [exercise] screen
def rank_ic(X: pd.DataFrame, y: pd.Series) -> pd.Series:
    """Spearman rank correlation between each causal feature and the label."""
    raise NotImplementedError("implement rank_ic")


def decile_spread(X: pd.DataFrame, y: pd.Series, col: str,
                  q: int = 10) -> pd.DataFrame:
    """Mean label per quantile of `col` (index=decile, cols=[mean_label, n])."""
    raise NotImplementedError("implement decile_spread")
# ---SOLUTION---
def _spearman(a: pd.Series, b: pd.Series) -> float:
    """Spearman correlation via ranks + Pearson. No scipy dependency."""
    m = a.notna() & b.notna()
    if m.sum() < 3:
        return np.nan
    ra = a[m].rank().to_numpy(float)
    rb = b[m].rank().to_numpy(float)
    if ra.std() == 0 or rb.std() == 0:
        return np.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def rank_ic(X: pd.DataFrame, y: pd.Series) -> pd.Series:
    """Spearman rank correlation between each causal feature and the label."""
    num = X.select_dtypes("number")
    out = num.apply(lambda s: _spearman(s, y))
    return out.sort_values(key=lambda s: s.abs(), ascending=False).rename("rank_ic")


def decile_spread(X: pd.DataFrame, y: pd.Series, col: str,
                  q: int = 10) -> pd.DataFrame:
    """Mean label per quantile of `col` (index=decile, cols=[mean_label, n])."""
    s = X[col]
    buckets = pd.qcut(s.rank(method="first"), q, labels=False)
    g = y.groupby(buckets)
    return pd.DataFrame({"mean_label": g.mean(), "n": g.size()})

# %%
with guard("Exercise 5"):
    # IMPORTANT: screening happens on the validation slice only
    Xv, yv = Xa.iloc[va_i], ya.iloc[va_i]
    _ic = rank_ic(Xv, yv)
    ic = _ic if isinstance(_ic, pd.Series) else pd.Series(0.0, index=Xv.columns)
    display(ic.to_frame().round(4))
    _ds = decile_spread(Xv, yv, "zscore_100")
    ds = _ds if isinstance(_ds, pd.DataFrame) else pd.DataFrame(
        {"mean_label": [0.0] * 10, "n": [len(Xv) // 10] * 10})
    display(ds.round(6))

    check("ex5: rank_ic covers every numeric feature",
          lambda: set(ic.index) == set(Xv.select_dtypes("number").columns))
    check("ex5: rank_ic values are correlations",
          lambda: bool(((ic.dropna() >= -1) & (ic.dropna() <= 1)).all()))
    check("ex5: decile_spread returns q rows", lambda: len(ds) == 10)
    check("ex5: decile counts sum to the slice length",
          lambda: int(ds["n"].sum()) == len(Xv))
    check("ex5: deciles are ordered by feature value",
          lambda: bool((Xv["zscore_100"].groupby(
              pd.qcut(Xv["zscore_100"].rank(method="first"), 10, labels=False)
          ).mean().diff().dropna() > 0).all()))
    check("ex5: |IC| is small enough to be believable (< 0.10)",
          lambda: bool((ic.abs().dropna() < 0.10).all()),
          detail=f"max |IC| {ic.abs().max():.4f}")

# %% [markdown]
# ---
# ## Exercise 6 — `feature_verdict()`
#
# **Spec — the day's deliverable.** Given an IC series and a decile frame,
# classify each feature:
#
# ```python
# {"feature": str, "ic": float, "ic_sign_stable": bool, "monotone": bool,
#  "verdict": "use" | "investigate" | "drop", "reason": str}
# ```
#
# Decision rule (implement it exactly):
# * `drop` if `|IC| < 0.01`
# * `use` if `|IC| >= 0.02` **and** the decile means are monotone (or
#   anti-monotone) **and** the sign is stable across both halves of the slice
# * otherwise `investigate`
#
# `ic_sign_stable` = the sign of the IC on the first half equals the sign on the
# second half of the slice.
#
# **Graded:** returns one row per feature; verdicts are a subset of the three
# allowed strings; a hand-built perfectly monotone feature is classified `use`; a
# pure-noise feature is `drop`.

# %% [exercise] feature_verdict
def feature_verdict(X: pd.DataFrame, y: pd.Series) -> pd.DataFrame:
    """Per-feature IC, stability, monotonicity, and a use/investigate/drop verdict."""
    raise NotImplementedError("implement feature_verdict")
# ---SOLUTION---
def feature_verdict(X: pd.DataFrame, y: pd.Series) -> pd.DataFrame:
    """Per-feature IC, stability, monotonicity, and a use/investigate/drop verdict."""
    mid = len(X) // 2
    rows = []
    for col in X.select_dtypes("number").columns:
        ic_all = _spearman(X[col], y)
        ic_a = _spearman(X[col].iloc[:mid], y.iloc[:mid])
        ic_b = _spearman(X[col].iloc[mid:], y.iloc[mid:])
        stable = bool(np.sign(ic_a) == np.sign(ic_b)) and not np.isnan(ic_a + ic_b)
        d = decile_spread(X, y, col)
        means = d["mean_label"].to_numpy(float)
        # allow a hair of noise so a numerically monotone feature is not
        # rejected by floating-point dust
        diffs = np.diff(means)
        eps = 1e-12 * max(1.0, float(np.nanmax(np.abs(means))))
        mono = bool((diffs >= -eps).all() or (diffs <= eps).all())

        if abs(ic_all) < 0.01:
            v, why = "drop", "no relationship"
        elif abs(ic_all) >= 0.02 and mono and stable:
            v, why = "use", "stable, monotone, material"
        else:
            v, why = "investigate", ("unstable" if not stable else
                                     "non-monotone" if not mono else "weak")
        rows.append({"feature": col, "ic": ic_all, "ic_sign_stable": stable,
                     "monotone": mono, "verdict": v, "reason": why})
    return pd.DataFrame(rows).sort_values("ic", key=lambda s: s.abs(),
                                          ascending=False).reset_index(drop=True)

# %%
with guard("Exercise 6"):
    _fv = feature_verdict(Xv, yv)
    fv = _fv if isinstance(_fv, pd.DataFrame) else pd.DataFrame(
        [{"feature": c, "ic": 0.0, "ic_sign_stable": False, "monotone": False,
          "verdict": "drop", "reason": "not implemented"} for c in Xv.columns])
    display(fv.round(4))

    check("ex6: one row per feature", lambda: len(fv) == len(ic))
    check("ex6: verdict strings are valid",
          lambda: set(fv["verdict"]) <= {"use", "investigate", "drop"})
    check("ex6: every row has a reason", lambda: bool(fv["reason"].notna().all()))

    rng = np.random.default_rng(0)
    n_demo = 12_000        # enough that a noise feature's |IC| stays under 0.01
    demo_x = pd.DataFrame({
        "perfect": np.arange(n_demo, dtype=float),
        "noise": rng.normal(size=n_demo),
        "inverted": -np.arange(n_demo, dtype=float),
    })
    demo_y = pd.Series(np.arange(n_demo, dtype=float) + rng.normal(0, 3, n_demo))
    _dv = feature_verdict(demo_x, demo_y)
    demo_v = (_dv if isinstance(_dv, pd.DataFrame)
              else pd.DataFrame(index=["perfect", "noise", "inverted"],
                                columns=["verdict"], data="drop")).set_index(
        "feature", drop=False) if False else (
        _dv.set_index("feature") if isinstance(_dv, pd.DataFrame)
        else pd.DataFrame({"verdict": "drop"}, index=["perfect", "noise", "inverted"]))
    check("ex6: a perfectly monotone feature is 'use'",
          lambda: demo_v.loc["perfect", "verdict"] == "use")
    check("ex6: a monotone inverse feature is also 'use'",
          lambda: demo_v.loc["inverted", "verdict"] == "use")
    check("ex6: pure noise is 'drop'",
          lambda: demo_v.loc["noise", "verdict"] == "drop")

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

with guard("Exercises 1-6"):
    _X = build_features(DATA)
    X_ = _X if isinstance(_X, pd.DataFrame) else pd.DataFrame(index=DATA.index)
    _y = make_labels(DATA, 6, "return")
    y_ = _y if isinstance(_y, pd.Series) else np.log(
        DATA["close"].shift(-6) / DATA["close"]).rename("fwd_ret")
    _al = align_xy(X_, y_)
    if isinstance(_al, tuple) and len(_al) == 3:
        Xa_, ya_, meta_ = _al
    else:
        _j = X_.join(y_.rename("y"), how="inner").dropna()
        Xa_, ya_ = _j.drop(columns="y"), _j["y"]
        meta_ = {"n_raw": len(_j), "n_used": len(_j),
                 "dropped_warmup": 0, "dropped_tail": 0}

    check("gate: feature schema complete", lambda: NEED <= set(X_.columns))
    check("gate: all features causal",
          lambda: all(no_lookahead(lambda d, c=c: build_features(d)[c], DATA)
                      for c in NEED))
    check("gate: labels non-causal by design",
          lambda: no_lookahead(lambda d: make_labels(d, 6), DATA) is False)
    check("gate: X/y aligned and NaN-free",
          lambda: len(Xa_) == len(ya_) and not Xa_.isna().any().any())
    check("gate: alignment bookkeeping adds up",
          lambda: meta_["n_raw"] - meta_["n_used"] ==
          meta_["dropped_warmup"] + meta_["dropped_tail"])

    _c = chrono_split(len(Xa_))
    tr_, va_, te_ = _c if (isinstance(_c, tuple) and len(_c) == 3) else (
        np.arange(0, int(len(Xa_) * 0.6)),
        np.arange(int(len(Xa_) * 0.6), int(len(Xa_) * 0.8)),
        np.arange(int(len(Xa_) * 0.8), len(Xa_)))
    _pf = purged_folds(len(Xa_), 5, 6, 2)
    folds_ = _pf if isinstance(_pf, list) and _pf else [
        (np.arange(0, max(i * 20 - 8, 0)), np.arange(i * 20, min((i + 1) * 20, len(Xa_))))
        for i in range(5)]
    check("gate: chronological split is ordered",
          lambda: tr_.max() < va_.min() and va_.max() < te_.min())
    check("gate: purged folds respect the embargo",
          lambda: all(((tr_[tr_ < te_[0]] <= te_[0] - 8).all() and
                       (tr_[tr_ > te_[-1]] >= te_[-1] + 8).all())
                      for tr_, te_ in folds_))

    Xv_, yv_ = Xa_.iloc[va_], ya_.iloc[va_]
    _ic_ = rank_ic(Xv_, yv_)
    ic_ = _ic_ if isinstance(_ic_, pd.Series) else pd.Series(
        0.0, index=Xv_.select_dtypes("number").columns)
    check("gate: IC is computed for every feature",
          lambda: len(ic_) == len(Xv_.select_dtypes("number").columns))
    check("gate: IC magnitudes are believable", lambda: bool((ic_.abs() < 0.10).all()))
    _fv_ = feature_verdict(Xv_, yv_)
    fv_ = _fv_ if isinstance(_fv_, pd.DataFrame) else pd.DataFrame(
        [{"feature": c, "ic": 0.0, "ic_sign_stable": False, "monotone": False,
          "verdict": "drop", "reason": "not implemented"}
         for c in Xv_.select_dtypes("number").columns])
    check("gate: at least one feature survives screening",
          lambda: bool((fv_["verdict"] != "drop").any()),
          detail=f"{int((fv_['verdict'] == 'use').sum())} usable, "
                 f"{int((fv_['verdict'] == 'investigate').sum())} to investigate")

    print("\nfeature screening summary:")
    display(fv_.groupby("verdict").size().to_frame("n"))

# %% [gate] W3D15

# %% [markdown]
# ---
# ## Stretch goal (~40 min)
#
# **Add three features that are *supposed* to be predictive and test whether they
# are:**
#
# 1. **Session dummies** — separate "London only", "NY only", "overlap" flags.
#    Hypothesis: volatility clusters in the overlap, so a trend feature should be
#    more reliable there. Test it by computing IC **within each session**.
# 1. **Realised skew** over 24 bars. Hypothesis: FX has negative skew in risk-off
#    regimes.
# 1. **Spread percentile** — the bar's spread relative to its trailing 24h
#    distribution. Hypothesis: wide-spread bars are illiquid and should be
#    excluded, which is a *feature on the cost*, not the price.
#
# Then answer: does conditioning on session **raise** the IC of the existing
# features? If yes, that is a genuine interaction effect and worth keeping. If no,
# you have learned that the session is already priced into `atr_norm`.
#
# ## Reflection
#
# 1. Your best feature has |IC| = 0.03. Translate that into a statement about
#    edge: roughly what fraction of bars does it need to be right about to beat a
#    2-pip round-turn cost?
# 1. You screened on the validation slice, not the test slice. What exactly would
#    go wrong if you screened on the test slice and then reported test
#    performance?
#
# ## Tonight's gotcha
#
# **`pd.concat([X, y], axis=1)` then `dropna()` is not the same as
# `X.dropna().join(y.dropna())`.** The second silently misaligns if either side
# dropped different rows. Always join first, drop second — and assert
# `len(X) == len(y)` before you fit anything.
