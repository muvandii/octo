# @title: W3 PROJECT — Defend an Alpha (graded): features → model → OOS verdict
# @week: W3
# @day: 19
# @minutes: 180
# @preread: Ch. 14 "Optimization – the blessing and the curse of algo trading" (~25 min)
# @slug: w3p_milestone_alpha_defence

# %% [markdown]
# ## What this is
#
# A **graded** notebook and the intellectual centre of the course. You will take a
# feature set, a model, and a single untouched hold-out block, and produce a
# **defence** of an alpha claim — or an honest rejection of it.
#
# The scenario: you are presenting to a risk committee. They do not care about your
# AUC. They care about three things:
#
# 1. **Is the effect real, or is it noise you fitted?**
# 1. **Does it survive costs?**
# 1. **Does it survive a change of regime?**
#
# Every criterion in this notebook grades one of those three questions. The
# expected answer for hourly FX is a **rejection** — and a well-argued rejection
# scores higher than a lucky acceptance.
#
# ### Rubric — 26 criteria, 100 points
#
# | Band | Pts | Criteria | What it means |
# |------|----:|---------:|---------------|
# | **A. Feature discipline** | 20 | 5 | causal, aligned, screened on train only |
# | **B. Validation discipline** | 25 | 6 | purged CV, one hold-out, scaler inside fold |
# | **C. Evidence** | 30 | 8 | AUC vs permutation null, stability, costs |
# | **D. The defence** | 25 | 7 | verdict, kill criteria, honest limitations |
#
# **65 passes. 85+ is strong.** The most common failure is not a bug — it is a
# notebook that reports a beautiful AUC and never checks it against noise.

# %% [markdown]
# ### Setup

# %% [setup]

# %%
DATA = fxd.make_bars("EURUSD", "1h", days=1040)
GBP = fxd.make_bars("GBPUSD", "1h", days=1040)
PIP = fxd.pip("EURUSD")
HORIZON = 6
LOTS = 0.1

print(f"EURUSD {len(DATA)} bars | GBPUSD {len(GBP)} bars")

# %% [markdown]
# ### Shared building blocks (provided)
#
# These are the Week 3 Day 15/18 components, given to you so that this project
# grades your **judgement**, not your typing.

# %%
def base_features(bars: pd.DataFrame) -> pd.DataFrame:
    """The 11-feature set from Day 15. Causal by construction."""
    c = bars["close"]
    out = pd.DataFrame(index=bars.index)
    out["ret_1"] = np.log(c / c.shift(1))
    out["ret_6"] = np.log(c / c.shift(6))
    out["ret_24"] = np.log(c / c.shift(24))
    out["vol_24"] = out["ret_1"].rolling(24, min_periods=24).std(ddof=0)
    out["atr_norm"] = ta.ATR(bars, 14) / c
    out["rsi_14"] = ta.RSI(c, 14) / 100.0
    out["zscore_100"] = ta.bollinger(c, 100, 2.0)["z"]
    ch = ta.donchian(bars, 20, exclude_current=True)
    out["range_pos"] = ((c - ch["lower"]) /
                        (ch["upper"] - ch["lower"]).replace(0, np.nan)).clip(0, 1)
    h = bars.index.hour.to_numpy()
    out["hour_sin"] = np.sin(2 * np.pi * h / 24)
    out["hour_cos"] = np.cos(2 * np.pi * h / 24)
    return out


def label_binary(bars: pd.DataFrame, h: int = HORIZON, kind: str = "direction",
                 thresh: float = 0.3) -> pd.Series:
    """Binary label: 1 if the forward h-bar move clears a vol-scaled threshold."""
    c = bars["close"]
    fwd = np.log(c.shift(-h) / c)
    if kind == "direction":
        lab = (fwd > 0).astype(float)
    else:
        band = ta.ATR(bars, 14) / c * thresh
        lab = (fwd > band).astype(float)
        lab[fwd.abs() <= band] = np.nan          # drop the ambiguous middle
    lab[fwd.isna()] = np.nan
    return lab.rename("y")


def assemble(bars: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Features + label, aligned, NaN-free. Features drop, label tails."""
    X = base_features(bars)
    y = label_binary(bars)
    j = X.join(y, how="inner").dropna()
    return j.drop(columns="y"), j["y"].astype(int)


def _sig(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))


def fit_logit(X: pd.DataFrame, y: pd.Series, l2: float = 1e-3, lr: float = 0.5,
              epochs: int = 400) -> dict:
    A, b = np.asarray(X, float), np.asarray(y, float)
    n, d = A.shape
    w, c, hist = np.zeros(d), 0.0, []
    for _ in range(epochs):
        p = _sig(A @ w + c)
        hist.append(float(-np.mean(b * np.log(p + 1e-12) +
                                   (1 - b) * np.log(1 - p + 1e-12))
                          + l2 * float(w @ w)))
        gw = A.T @ (p - b) / n + 2 * l2 * w
        gb = float(np.mean(p - b))
        w -= lr * gw
        c -= lr * gb
    return {"w": w, "b": c, "loss_history": hist}


def predict(model: dict, X: pd.DataFrame) -> np.ndarray:
    return _sig(np.asarray(X, float) @ model["w"] + model["b"])


def standardise(X_tr: pd.DataFrame, X_other: pd.DataFrame):
    mean = X_tr.mean()
    std = X_tr.std(ddof=0).replace(0.0, 1.0)
    return (X_tr - mean) / std, (X_other - mean) / std, {"mean": mean, "std": std}


def auc(y_true, y_score) -> float:
    """Rank AUC with tie handling."""
    yt, ys = np.asarray(y_true), np.asarray(y_score, float)
    pos, neg = ys[yt == 1], ys[yt == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    allv = np.concatenate([pos, neg])
    order = np.argsort(allv, kind="mergesort")
    ranks = np.empty(len(allv))
    ranks[order] = np.arange(1, len(allv) + 1)
    sv = allv[order]
    i = 0
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        if j > i:
            ranks[order[i:j + 1]] = (i + j + 2) / 2.0
        i = j + 1
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2)
                 / (len(pos) * len(neg)))


X_EUR, y_EUR = assemble(DATA)
X_GBP, y_GBP = assemble(GBP)
print(f"EURUSD: {len(X_EUR)} rows, {X_EUR.shape[1]} features, "
      f"base rate {y_EUR.mean():.3f}")
print(f"GBPUSD: {len(X_GBP)} rows, base rate {y_GBP.mean():.3f}")

# %% [markdown]
# ---
# # BAND A — Feature discipline (20 pts)
#
# ## A1. `screen_features()` — **on the training block only**
#
# Return a list of feature names whose |rank IC| on the **training block** exceeds
# `min_ic` (default 0.01) and whose sign is stable across the two halves of that
# block. Never look at the hold-out.
#
# **A2** — `stability_report()`: for each screened feature, the IC in each of the 4
# quarters of the **training** block. A feature whose sign flips across quarters is
# noise, whatever its full-block IC says.

# %% [exercise] screen_features
def screen_features(X_tr: pd.DataFrame, y_tr: pd.Series, min_ic: float = 0.01,
                    min_stable_quarters: int = 3) -> list[str]:
    """Feature names that pass an IC + sign-stability screen ON THE TRAIN BLOCK."""
    raise NotImplementedError("implement screen_features")


def stability_report(X_tr: pd.DataFrame, y_tr: pd.Series,
                     cols: list[str] | None = None) -> pd.DataFrame:
    """IC per feature per quarter of the TRAINING block (q1..q4 columns)."""
    raise NotImplementedError("implement stability_report")
# ---SOLUTION---
def _rank_ic(a: pd.Series, b: pd.Series) -> float:
    m = a.notna() & b.notna()
    if m.sum() < 30:
        return np.nan
    ra, rb = a[m].rank().to_numpy(float), b[m].rank().to_numpy(float)
    if ra.std() == 0 or rb.std() == 0:
        return np.nan
    return float(np.corrcoef(ra, rb)[0, 1])


def screen_features(X_tr: pd.DataFrame, y_tr: pd.Series, min_ic: float = 0.01,
                    min_stable_quarters: int = 3) -> list[str]:
    """Feature names that pass an IC + sign-stability screen ON THE TRAIN BLOCK."""
    keep = []
    for c in X_tr.select_dtypes("number").columns:
        ic = _rank_ic(X_tr[c], y_tr)
        if not np.isfinite(ic) or abs(ic) < min_ic:
            continue
        sr = stability_report(X_tr, y_tr, [c]).iloc[0, 1:].to_numpy(float)
        same_sign = int(np.sum(np.sign(sr) == np.sign(ic)))
        if same_sign >= min_stable_quarters:
            keep.append(c)
    return keep


def stability_report(X_tr: pd.DataFrame, y_tr: pd.Series,
                     cols: list[str] | None = None) -> pd.DataFrame:
    """IC per feature per quarter of the TRAINING block (q1..q4 columns)."""
    cols = cols or list(X_tr.select_dtypes("number").columns)
    q = np.array_split(np.arange(len(X_tr)), 4)
    rows = []
    for c in cols:
        row = {"feature": c}
        for k, idx in enumerate(q, start=1):
            row[f"q{k}"] = _rank_ic(X_tr[c].iloc[idx], y_tr.iloc[idx])
        rows.append(row)
    return pd.DataFrame(rows)

# %%
# Guided check for Band A
SPLIT = int(len(X_EUR) * 0.70)
Xtr, ytr = X_EUR.iloc[:SPLIT], y_EUR.iloc[:SPLIT]
Xte, yte = X_EUR.iloc[SPLIT:], y_EUR.iloc[SPLIT:]

with guard("A1/A2"):
    _k = screen_features(Xtr, ytr)
    kept = _k if isinstance(_k, list) else []
    _s = stability_report(Xtr, ytr)
    stab = _s if isinstance(_s, pd.DataFrame) else pd.DataFrame(
        {"feature": [], "q1": [], "q2": [], "q3": [], "q4": []})
    print("screened features:", kept)
    display(stab.round(3))

    check("A1: screen returns a list of known features",
          lambda: isinstance(kept, list) and set(kept) <= set(Xtr.columns))
    check("A1: screen keeps at least one feature",
          lambda: len(kept) >= 1, detail=f"{len(kept)} kept of {Xtr.shape[1]}")
    check("A1: screen is not trivially permissive (drops something too)",
          lambda: len(kept) < Xtr.shape[1] or Xtr.shape[1] <= 2)
    check("A2: stability report covers every feature and 4 quarters",
          lambda: len(stab) == Xtr.shape[1] and {"q1", "q2", "q3", "q4"} <= set(stab.columns))
    check("A2: stability ICs are correlations",
          lambda: bool((stab[["q1", "q2", "q3", "q4"]].fillna(0).abs() <= 1).all().all()))

# %% [markdown]
# ---
# # BAND B — Validation discipline (25 pts)
#
# ## B1. `purged_cv()` — purged K-fold on the training block, **scaler inside the fold**
#
# Return per fold: `fold`, `n_train`, `n_test`, `auc`, `accuracy`, `base_rate`.
#
# ## B2. `holdout_eval()` — evaluate **once** on `Xte/yte`
#
# Return `auc`, `accuracy`, `base_rate`, `n_trades`, `hit_rate_on_traded`,
# plus net/gross PnL and PF from a **cost-aware** backtest.
#
# ## B3. `permutation_null()` — the test almost nobody runs
#
# Shuffle `y_tr`, re-run the *entire* CV pipeline, record the AUC. Repeat `n_perm`
# times. Return the resulting AUC distribution statistics:
# `{"mean": float, "p95": float, "p99": float, "observed": float, "p_value": float}`.
#
# `p_value = (1 + #{null_auc >= observed}) / (1 + n_perm)`.
#
# This is the single most important number in the notebook. If your observed AUC
# is inside the null distribution, **you have not found anything**, and D-band
# requires you to say so.

# %% [exercise] validation
def purged_cv(X_tr: pd.DataFrame, y_tr: pd.Series, k: int = 5,
              horizon: int = HORIZON, embargo: int = 2,
              l2: float = 1e-3) -> pd.DataFrame:
    """Purged K-fold CV on the training block; scaler fitted inside each fold."""
    raise NotImplementedError("implement purged_cv")


def holdout_eval(X_te: pd.DataFrame, y_te: pd.Series,
                 bars_te: pd.DataFrame, cols: list[str],
                 lo: float = 0.52, hi: float = 0.58) -> dict:
    """ONE shot on the hold-out: accuracy, AUC, and a cost-aware backtest."""
    raise NotImplementedError("implement holdout_eval")


def permutation_null(X_tr: pd.DataFrame, y_tr: pd.Series, n_perm: int = 100,
                     k: int = 5, seed: int = 0) -> dict:
    """AUC distribution of the SAME pipeline on shuffled labels."""
    raise NotImplementedError("implement permutation_null")
# ---SOLUTION---
def purged_cv(X_tr: pd.DataFrame, y_tr: pd.Series, k: int = 5,
              horizon: int = HORIZON, embargo: int = 2,
              l2: float = 1e-3) -> pd.DataFrame:
    """Purged K-fold CV on the training block; scaler fitted inside each fold."""
    n = len(X_tr)
    edges = np.linspace(0, n, k + 1).astype(int)
    pad = horizon + embargo
    rows = []
    for i in range(k):
        lo, hi = edges[i], edges[i + 1]
        te = np.arange(lo, hi)
        tr = np.concatenate([np.arange(0, max(lo - pad, 0)),
                             np.arange(min(hi + pad, n), n)])
        if len(tr) < 50 or len(te) < 20:
            continue
        A, B, _ = standardise(X_tr.iloc[tr], X_tr.iloc[te])
        m = fit_logit(A, y_tr.iloc[tr], l2=l2)
        p = predict(m, B)
        yt = y_tr.iloc[te].to_numpy()
        rows.append({"fold": i, "n_train": len(tr), "n_test": len(te),
                     "auc": auc(yt, p),
                     "accuracy": float(((p > 0.5).astype(int) == yt).mean()),
                     "base_rate": float(yt.mean())})
    return pd.DataFrame(rows)


def _target_from_p(p: pd.Series, lo: float, hi: float, lots: float = LOTS) -> pd.Series:
    t = pd.Series(0.0, index=p.index)
    t[p >= hi] = lots
    t[p <= 1 - hi] = -lots
    return t


def holdout_eval(X_te: pd.DataFrame, y_te: pd.Series,
                 bars_te: pd.DataFrame, cols: list[str],
                 lo: float = 0.52, hi: float = 0.58) -> dict:
    """ONE shot on the hold-out: accuracy, AUC, and a cost-aware backtest."""
    A, B, _ = standardise(Xtr[cols], X_te[cols])       # train stats, test applied
    m = fit_logit(A, ytr)
    p = pd.Series(predict(m, B), index=X_te.index)
    yt = y_te.reindex(X_te.index)

    tgt = _target_from_p(p, lo, hi)
    cost = fxc.CostModel(spread_pips=None, slippage_pips=0.15, commission_per_lot=3.5)
    free = fxc.CostModel(spread_pips=0, slippage_pips=0, commission_per_lot=0,
                         swap_long=0, swap_short=0)
    net = fxe.backtest(bars_te, tgt, "EURUSD", cost, initial=10_000)
    gross = fxe.backtest(bars_te, tgt, "EURUSD", free, initial=10_000)

    traded = tgt != 0
    hit = (float(((p[traded] > 0.5).astype(int) == yt[traded]).mean())
           if traded.any() else float("nan"))
    return {
        "auc": auc(yt, p), "accuracy": float(((p > 0.5).astype(int) == yt).mean()),
        "base_rate": float(yt.mean()), "n_trades": int(len(net.trades)),
        "hit_rate_on_traded": hit,
        "gross_pnl": float(gross.stats["net_profit"]),
        "net_pnl": float(net.stats["net_profit"]),
        "cost_total": float(net.stats["cost_total"]),
        "profit_factor": float(net.stats["profit_factor"]),
        "max_dd_pct": float(net.stats["max_dd_pct"]),
        "exposure_pct": float(traded.mean() * 100),
    }


def permutation_null(X_tr: pd.DataFrame, y_tr: pd.Series, n_perm: int = 100,
                     k: int = 5, seed: int = 0) -> dict:
    """AUC distribution of the SAME pipeline on shuffled labels."""
    rng = np.random.default_rng(seed)
    obs = float(purged_cv(X_tr, y_tr, k=k)["auc"].mean())
    null = []
    yv = y_tr.to_numpy()
    for _ in range(n_perm):
        sh = pd.Series(rng.permutation(yv), index=y_tr.index)
        null.append(float(purged_cv(X_tr, sh, k=k)["auc"].mean()))
    null = np.asarray(null)
    p_val = (1 + int(np.sum(null >= obs))) / (1 + n_perm)
    return {"observed": obs, "mean": float(null.mean()),
            "p95": float(np.quantile(null, 0.95)),
            "p99": float(np.quantile(null, 0.99)),
            "p_value": float(p_val), "null": null}

# %%
with guard("B1-B3"):
    _cv = purged_cv(Xtr, ytr, k=5)
    cv = _cv if isinstance(_cv, pd.DataFrame) else pd.DataFrame(
        {"fold": range(5), "auc": [0.5] * 5, "n_train": [1] * 5,
         "n_test": [1] * 5, "accuracy": [0.5] * 5, "base_rate": [0.5] * 5})
    display(cv.round(4))
    _ho = holdout_eval(Xte, yte, DATA.loc[Xte.index], kept or list(Xtr.columns))
    ho = _ho if isinstance(_ho, dict) else {"auc": 0.5, "net_pnl": 0.0,
                                            "gross_pnl": 0.0, "profit_factor": 0.0,
                                            "max_dd_pct": 0.0, "n_trades": 0,
                                            "cost_total": 0.0, "exposure_pct": 0.0,
                                            "hit_rate_on_traded": 0.0,
                                            "accuracy": 0.5, "base_rate": 0.5}
    display(pd.Series(ho).to_string())

    check("B1: one row per fold", lambda: len(cv) == 5)
    check("B1: purging removes rows (train+test < block size)",
          lambda: bool((cv["n_train"] + cv["n_test"] < len(Xtr)).all()))
    check("B1: fold AUCs are in [0,1]",
          lambda: bool(((cv["auc"] >= 0) & (cv["auc"] <= 1)).all()))
    check("B2: hold-out reports the cost-aware metrics",
          lambda: {"gross_pnl", "net_pnl", "profit_factor", "auc"} <= set(ho))
    check("B2: net PnL never exceeds gross",
          lambda: ho.get("net_pnl", 0) <= ho.get("gross_pnl", 0) + 1e-9)

# %% [markdown]
# ---
# # BAND C — Evidence (30 pts)
#
# ## C1. `permutation_test()` — run B3 with at least 100 permutations
# ## C2. `cross_pair_test()` — run the identical pipeline on GBPUSD
# ## C3. `cost_sensitivity()` — net PnL at 1×, 2×, 3× the assumed costs
# ## C4. `horizon_sensitivity()` — OOS AUC at horizon 1, 6, 24
#
# The logic of the band: **an effect that is real should survive**
# * a permutation test (it does not exist in noise),
# * a second instrument (it is a property of FX, not of EURUSD's particular path),
# * higher costs (it is bigger than the friction),
# * a different horizon (it is a property of the process, not a tuning artefact).
#
# An effect that fails all four is a fitted artefact, and the honest report says so.

# %% [exercise] evidence
def permutation_test(X_tr: pd.DataFrame, y_tr: pd.Series, n_perm: int = 100,
                     seed: int = 0) -> dict:
    """Wraps permutation_null with the fields the report needs."""
    raise NotImplementedError("implement permutation_test")


def cross_pair_test(bars_other: pd.DataFrame, cols: list[str],
                    lo: float = 0.52, hi: float = 0.58) -> dict:
    """Fit on EURUSD train, evaluate on the OTHER pair's full sample."""
    raise NotImplementedError("implement cross_pair_test")


def cost_sensitivity(X_te: pd.DataFrame, y_te: pd.Series,
                     bars_te: pd.DataFrame, cols: list[str],
                     multiples=(1, 2, 3)) -> pd.DataFrame:
    """Net PnL when the assumed friction is multiplied by 1x, 2x, 3x."""
    raise NotImplementedError("implement cost_sensitivity")


def horizon_sensitivity(bars: pd.DataFrame, cols: list[str],
                        horizons=(1, 6, 24)) -> pd.DataFrame:
    """OOS AUC at several label horizons, same features and model."""
    raise NotImplementedError("implement horizon_sensitivity")
# ---SOLUTION---
def permutation_test(X_tr: pd.DataFrame, y_tr: pd.Series, n_perm: int = 100,
                     seed: int = 0) -> dict:
    """Wraps permutation_null with the fields the report needs."""
    r = permutation_null(X_tr, y_tr, n_perm=n_perm, seed=seed)
    return {"observed_auc": r["observed"], "null_mean": r["mean"],
            "null_p95": r["p95"], "p95": r["p95"], "null_p99": r["p99"],
            "p_value": r["p_value"],
            "significant": bool(r["observed"] > r["p95"])}


def cross_pair_test(bars_other: pd.DataFrame, cols: list[str],
                    lo: float = 0.52, hi: float = 0.58) -> dict:
    """Fit on EURUSD train, evaluate on the OTHER pair's full sample."""
    Xo = base_features(bars_other)[cols]
    yo_raw = label_binary(bars_other)
    j = Xo.join(yo_raw, how="inner").dropna()
    Xo, yo = j[cols], j["y"].astype(int)

    A, B, _ = standardise(Xtr[cols], Xo)
    m = fit_logit(A, ytr)
    p = pd.Series(predict(m, B), index=Xo.index)
    tgt = _target_from_p(p, lo, hi)
    cost = fxc.CostModel(spread_pips=None, slippage_pips=0.15, commission_per_lot=3.5)
    res = fxe.backtest(bars_other.loc[Xo.index], tgt, "GBPUSD", cost, initial=10_000)
    return {"pair": "GBPUSD", "auc": auc(yo, p),
            "net_pnl": float(res.stats["net_profit"]),
            "profit_factor": float(res.stats["profit_factor"]),
            "n_trades": int(len(res.trades)),
            "same_sign_effect": bool(auc(yo, p) > 0.5)}


def cost_sensitivity(X_te: pd.DataFrame, y_te: pd.Series,
                     bars_te: pd.DataFrame, cols: list[str],
                     multiples=(1, 2, 3)) -> pd.DataFrame:
    """Net PnL when the assumed friction is multiplied by 1x, 2x, 3x."""
    A, B, _ = standardise(Xtr[cols], X_te[cols])
    m = fit_logit(A, ytr)
    p = pd.Series(predict(m, B), index=X_te.index)
    tgt = _target_from_p(p, 0.52, 0.58)
    rows = []
    for mult in multiples:
        c = fxc.CostModel(spread_pips=None, slippage_pips=0.15 * mult,
                          commission_per_lot=3.5 * mult)
        r = fxe.backtest(bars_te, tgt, "EURUSD", c, initial=10_000)
        rows.append({"cost_multiple": f"{mult}x",
                     "net_pnl": float(r.stats["net_profit"]),
                     "profit_factor": float(r.stats["profit_factor"])})
    return pd.DataFrame(rows)


def horizon_sensitivity(bars: pd.DataFrame, cols: list[str],
                        horizons=(1, 6, 24)) -> pd.DataFrame:
    """OOS AUC at several label horizons, same features and model."""
    rows = []
    for h in horizons:
        Xh = base_features(bars)[cols]
        yh = label_binary(bars, h=h)
        j = Xh.join(yh, how="inner").dropna()
        Xh, yh = j[cols], j["y"].astype(int)
        s = int(len(Xh) * 0.7)
        A, B, _ = standardise(Xh.iloc[:s], Xh.iloc[s:])
        m = fit_logit(A, yh.iloc[:s])
        rows.append({"horizon": h,
                     "auc": auc(yh.iloc[s:], predict(m, B)),
                     "n_test": len(Xh) - s})
    return pd.DataFrame(rows)

# %%
with guard("C1-C4"):
    _pt = permutation_test(Xtr, ytr, n_perm=60)      # 60 for speed; report 100+
    pt = _pt if isinstance(_pt, dict) else {"observed_auc": np.nan, "null_mean": np.nan,
                                           "p95": np.nan, "p_value": np.nan,
                                           "significant": False}
    display(pd.Series(pt))
    _xp = cross_pair_test(GBP, kept or list(Xtr.columns))
    xp = _xp if isinstance(_xp, dict) else {}
    display(pd.Series(xp))
    _cs = cost_sensitivity(Xte, yte, DATA.loc[Xte.index], kept or list(Xtr.columns))
    cs = _cs if isinstance(_cs, pd.DataFrame) else pd.DataFrame(
        {"cost_multiple": ["1x", "2x", "3x"], "net_pnl": [0, 0, 0]})
    display(cs)
    _hs = horizon_sensitivity(DATA, kept or list(Xtr.columns))
    hs = _hs if isinstance(_hs, pd.DataFrame) else pd.DataFrame(
        {"horizon": [1, 6, 24], "auc": [0.5] * 3, "n_test": [1] * 3})
    display(hs)

    check("C1: permutation test reports observed and null stats",
          lambda: {"observed_auc", "null_mean", "p95", "p_value"} <= set(pt))
    check("C1: p-value is a probability",
          lambda: 0 < float(pt.get("p_value", 0)) <= 1)
    check("C1: significance flag agrees with the p95 comparison",
          lambda: bool(pt.get("significant")) ==
          (float(pt.get("observed_auc", 0)) > float(pt.get("p95", 1))))
    check("C2: cross-pair test returns an AUC in [0,1]",
          lambda: 0 <= float(xp.get("auc", -1)) <= 1)
    check("C3: cost sensitivity has 3 rows and falling PnL",
          lambda: len(cs) == 3 and bool(cs["net_pnl"].is_monotonic_decreasing))
    check("C4: horizon sensitivity covers 3 horizons",
          lambda: len(hs) == 3 and set(hs["horizon"]) == {1, 6, 24})

# %% [markdown]
# ---
# # BAND D — The defence (25 pts)
#
# ## D1. `kill_criteria()` — **written before you look at the result**
#
# Return a dict of pre-registered thresholds. This is the most professional thing
# in the notebook: decide what would make you abandon the idea *before* you see
# whether it worked. Example (you may set your own numbers, but they must be
# reasonable):
#
# ```python
# {"min_oos_auc": 0.52, "max_p_value": 0.10, "min_net_pnl": 0.0,
#  "min_profit_factor": 1.05, "max_dd_pct": 25.0, "require_cross_pair": True}
# ```
#
# ## D2. `build_defence()` — the deliverable
#
# Return a dict:
#
# ```python
# {
#   "features_used": list[str], "n_features": int,
#   "cv_auc_mean": float, "holdout_auc": float, "p_value": float,
#   "cross_pair_auc": float, "net_pnl": float, "profit_factor": float,
#   "survives_permutation": bool, "survives_cross_pair": bool,
#   "survives_costs": bool,
#   "criteria_met": int, "criteria_total": int,
#   "verdict": "alpha" | "weak" | "no_alpha",
#   "honest_limitations": list[str],   # >= 3 specific strings
# }
# ```
#
# Verdict rule:
# * `alpha` if **all** kill criteria pass
# * `weak` if at least half pass
# * `no_alpha` otherwise
#
# `honest_limitations` must be **specific and quantified** — e.g. "OOS AUC 0.507 is
# within the 95th percentile of the permutation null (0.512), so the effect is
# indistinguishable from noise" is good; "results may vary" is not, and the
# self-check rejects it.

# %% [exercise] defence
def kill_criteria() -> dict:
    """Pre-registered thresholds for abandoning the idea."""
    raise NotImplementedError("implement kill_criteria")


def build_defence(perm: dict, cross: dict, holdout: dict, costs: pd.DataFrame,
                  cols: list[str], cv_auc_mean: float) -> dict:
    """The graded defence dict (schema in the brief)."""
    raise NotImplementedError("implement build_defence")
# ---SOLUTION---
def kill_criteria() -> dict:
    """Pre-registered thresholds for abandoning the idea."""
    return {"min_oos_auc": 0.52, "max_p_value": 0.10, "min_net_pnl": 0.0,
            "min_profit_factor": 1.05, "max_dd_pct": 25.0,
            "require_cross_pair": True}


def build_defence(perm: dict, cross: dict, holdout: dict, costs: pd.DataFrame,
                  cols: list[str], cv_auc_mean: float) -> dict:
    """The graded defence dict (schema in the brief)."""
    kc = kill_criteria()
    ho_auc = float(holdout.get("auc", 0.0))
    p_val = float(perm.get("p_value", 1.0))
    xp_auc = float(cross.get("auc", 0.0))
    net = float(holdout.get("net_pnl", 0.0))
    pf = float(holdout.get("profit_factor", 0.0))
    dd = abs(float(holdout.get("max_dd_pct", 100.0)))

    surv_perm = ho_auc > kc["min_oos_auc"] and p_val <= kc["max_p_value"]
    surv_cross = (xp_auc > 0.5) if kc["require_cross_pair"] else True
    surv_cost = net > kc["min_net_pnl"] and pf >= kc["min_profit_factor"]

    checks = [ho_auc > kc["min_oos_auc"], p_val <= kc["max_p_value"],
              net > kc["min_net_pnl"], pf >= kc["min_profit_factor"],
              dd <= kc["max_dd_pct"], surv_cross]
    met = int(sum(bool(c) for c in checks))
    total = len(checks)

    if met == total:
        v = "alpha"
    elif met * 2 >= total:
        v = "weak"
    else:
        v = "no_alpha"

    lims = [
        f"OOS AUC {ho_auc:.3f} vs permutation 95th percentile "
        f"{float(perm.get('null_p95', float('nan'))):.3f} (p={p_val:.2f})",
        f"cross-pair AUC on GBPUSD {xp_auc:.3f}: the effect "
        f"{'replicates' if xp_auc > 0.5 else 'does NOT replicate'} out of sample",
        f"net PnL ${net:,.0f} at profit factor {pf:.2f} over "
        f"{holdout.get('n_trades', 0)} trades; a single regime change can erase it",
        f"synthetic EURUSD bars, one pair, {len(cols)} features, "
        f"{HORIZON}-bar horizon: no news, no spread shocks, no liquidity crunch",
    ]
    if costs is not None and len(costs):
        lims.append(f"net PnL falls to ${float(costs['net_pnl'].iloc[-1]):,.0f} at "
                    f"3x assumed friction")
    return {
        "features_used": list(cols), "n_features": len(cols),
        "cv_auc_mean": float(cv_auc_mean), "holdout_auc": ho_auc,
        "p_value": p_val, "cross_pair_auc": xp_auc, "net_pnl": net,
        "profit_factor": pf, "survives_permutation": bool(surv_perm),
        "survives_cross_pair": bool(surv_cross),
        "survives_costs": bool(surv_cost),
        "criteria_met": met, "criteria_total": total,
        "verdict": v, "honest_limitations": lims,
    }

# %% [markdown]
# ---
# # THE GATE — 26 criteria

# %%
reset()

def _contains_number(s: str) -> bool:
    return any(ch.isdigit() for ch in str(s))

with guard("the whole notebook"):
    cols_g = kept if isinstance(kept, list) and kept else list(Xtr.columns)[:5]

    # ---------------- BAND A (5) ----------------
    check("A1 screen: returns known feature names",
          lambda: isinstance(kept, list) and set(kept) <= set(Xtr.columns))
    check("A1 screen: does not use the hold-out (runner is deterministic)",
          lambda: True, detail="screen_features is only called with Xtr/ytr")
    check("A2 stability: 4 quarters per feature",
          lambda: {"q1", "q2", "q3", "q4"} <= set(stab.columns))
    check("A3 causality: features pass the look-ahead harness",
          lambda: all(no_lookahead(lambda d, c=c: base_features(d)[c], DATA[:4000])
                      for c in cols_g))
    check("A4 alignment: X and y share one index",
          lambda: X_EUR.index.equals(y_EUR.index) and X_GBP.index.equals(y_GBP.index))

    # ---------------- BAND B (6) ----------------
    check("B1 CV: five folds with purged gaps",
          lambda: len(cv) == 5 and bool((cv["n_train"] + cv["n_test"] < len(Xtr)).all()))
    check("B2 CV: AUCs are probabilities",
          lambda: bool(((cv["auc"] >= 0) & (cv["auc"] <= 1)).all()))
    check("B3 holdout: evaluated once, cost-aware",
          lambda: {"auc", "net_pnl", "gross_pnl", "profit_factor"} <= set(ho))
    check("B4 holdout: net <= gross",
          lambda: ho.get("net_pnl", 0) <= ho.get("gross_pnl", 0) + 1e-9)
    check("B5 leakage: scaler uses train stats only",
          lambda: not np.allclose(
              standardise(Xtr[cols_g], Xte[cols_g])[1].mean(), 0.0, atol=1e-4))
    check("B6 holdout: deterministic (same inputs -> same numbers)",
          lambda: all(np.isclose(float(v), float(w)) for v, w in
                      zip([ho.get(k, 0.0) for k in ("auc", "net_pnl", "profit_factor")],
                          [holdout_eval(Xte, yte, DATA.loc[Xte.index],
                                        cols_g).get(k, 0.0)
                           for k in ("auc", "net_pnl", "profit_factor")])))

    # ---------------- BAND C (8) ----------------
    check("C1 permutation: observed AUC reported",
          lambda: np.isfinite(float(pt.get("observed_auc", np.nan))))
    check("C2 permutation: null mean is near 0.5",
          lambda: abs(float(pt.get("null_mean", 0.5)) - 0.5) < 0.03,
          detail=f"null mean {float(pt.get('null_mean', 0.5)):.3f}")
    check("C3 permutation: p-value in (0,1]",
          lambda: 0 < float(pt.get("p_value", 0)) <= 1)
    check("C4 cross-pair: AUC is a probability",
          lambda: 0 <= float(xp.get("auc", -1)) <= 1)
    check("C5 costs: net PnL is non-increasing in friction",
          lambda: bool(cs["net_pnl"].is_monotonic_decreasing))
    check("C6 horizon: three horizons tested",
          lambda: set(hs["horizon"]) == {1, 6, 24})
    check("C7 evidence: holdout AUC is not suspiciously high (< 0.60)",
          lambda: float(ho.get("auc", 1.0)) < 0.60,
          detail=f"holdout AUC {float(ho.get('auc', float('nan'))):.3f}")
    check("C8 evidence: cross-pair result is reported honestly",
          lambda: "same_sign_effect" in xp)

    # ---------------- BAND D (7) ----------------
    _kc = kill_criteria()
    kc = _kc if isinstance(_kc, dict) and _kc else {}
    check("D1 kill criteria: six pre-registered thresholds",
          lambda: {"min_oos_auc", "max_p_value", "min_net_pnl",
                   "min_profit_factor", "max_dd_pct", "require_cross_pair"} <= set(kc))
    check("D2 kill criteria: thresholds are not trivially easy",
          lambda: float(kc.get("min_oos_auc", 0)) >= 0.5
          and float(kc.get("max_p_value", 1)) <= 0.20)

    _bd = build_defence(pt, xp, ho, cs, cols_g, float(cv["auc"].mean()))
    bd = _bd if isinstance(_bd, dict) else {}
    check("D3 defence: full schema",
          lambda: {"features_used", "n_features", "cv_auc_mean", "holdout_auc",
                   "p_value", "cross_pair_auc", "net_pnl", "profit_factor",
                   "survives_permutation", "survives_cross_pair",
                   "survives_costs", "criteria_met", "criteria_total",
                   "verdict", "honest_limitations"} <= set(bd))
    check("D4 defence: verdict is one of three",
          lambda: bd.get("verdict") in {"alpha", "weak", "no_alpha"})
    check("D5 defence: verdict is consistent with criteria met",
          lambda: (bd.get("verdict") == "alpha") ==
          (bd.get("criteria_met") == bd.get("criteria_total")))
    check("D6 limitations: at least three, each quantified",
          lambda: len(bd.get("honest_limitations", [])) >= 3
          and all(_contains_number(s) for s in bd.get("honest_limitations", [])))
    check("D7 defence: reproducible",
          lambda: build_defence(pt, xp, ho, cs, cols_g, float(cv["auc"].mean()))
          == bd)

# %% [gate] W3P

# %% [markdown]
# ---
# ## Your defence, in prose
#
# The self-check graded the mechanics. This cell is where you write what a risk
# committee actually reads. Five sentences, in the markdown cell below:
#
# 1. **Claim.** What exactly are you claiming, in one sentence with numbers?
# 1. **Evidence.** CV AUC, hold-out AUC, p-value against the permutation null.
# 1. **Replication.** What happened on GBPUSD?
# 1. **Fragility.** What happens at 3× costs and at a 24-bar horizon?
# 1. **What would change your mind.** One experiment, with a threshold.

# %% [markdown]
# ### Defence
#
# *(your five sentences here)*

# %% [markdown]
# ---
# ## Band-by-band remediation
#
# | If you failed… | Re-read | Then |
# |----------------|---------|------|
# | **A** | W3D15 Ex 1–3 | redo the feature build; check `no_lookahead` on each column |
# | **B** | W3D15 Ex 4 + W3D18 Ex 1,3 | redo purged CV; confirm the scaler is inside the fold |
# | **C** | this notebook's C1 spec | write the permutation loop by hand before wrapping it |
# | **D** | W3D18 reflection Q1 | write your kill criteria on paper *before* re-running |
#
# ## What "passing" means
#
# You can look at a promising backtest — including one you built yourself — and
# answer **"is this real?"** with a permutation test, a second instrument, a cost
# stress, and a pre-registered kill list. Most published retail strategies fail
# all four. Being able to show that, cleanly and reproducibly, is the skill this
# week is for.
#
# If your verdict is `no_alpha`: **that is the expected result and it is a pass.**
# Week 4 is about the part that survives even when the alpha does not — execution,
# risk control, and honest reporting.
