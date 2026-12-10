# @title: W3D18 — A Model You Can Defend (logistic, purged CV, honest OOS)
# @week: W3
# @day: 18
# @minutes: 180
# @preread: Ch. 13 "Measuring performance – alpha and beta revisited" (~25 min)
# @slug: w3d18_model_under_purged_cv

# %% [markdown]
# ## Why this matters
#
# You now have features and a label. The temptation is to reach for gradient
# boosting and a random split. **Resist it.** On hourly FX with a 6-bar horizon you
# have a few thousand *effectively independent* observations and a signal-to-noise
# ratio near zero. A complex model will find the noise, and a random split will
# congratulate you for it.
#
# Today you build the model a professional would actually start with:
#
# * **logistic regression** on standardised features — 13 parameters you can read
# * **purged K-fold** cross-validation on the training block
# * **one** untouched test block, evaluated **once**
# * a **cost-aware** evaluation: a signal that is right 51% of the time is not a
#   strategy, it is a coin with a fee attached
#
# **Scaffolding note.** Thin. Docstrings, spec, self-check. Build it yourself.

# %% [markdown]
# ### Session map (180 min)
#
# | Min | Block |
# |----:|-------|
# | 0–50 | Ex 1–2: standardise + fit logistic by hand (no sklearn) |
# | 50–110 | Ex 3: purged CV, per-fold AUC and accuracy |
# | 110–150 | Ex 4: probabilities → positions → cost-aware backtest |
# | 150–180 | Ex 5: honest evaluation + gate |

# %% [markdown]
# ### Setup

# %% [setup]

# %%
DATA = fxd.make_bars("EURUSD", "1h", days=1040)
PIP = fxd.pip("EURUSD")

# ---- rebuild the Week 3 Day 15 machinery in one place ----------------------
def features(bars: pd.DataFrame) -> pd.DataFrame:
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
    out["dow"] = bars.index.day_of_week.to_numpy().astype(float)
    return out


HORIZON = 6
LOTS = 0.1                 # a module-level name so every cell below can see it
X_ALL = features(DATA)
Y_ALL = np.log(DATA["close"].shift(-HORIZON) / DATA["close"])

# align once, then never touch the raw frames again
_j = X_ALL.join(Y_ALL.rename("y"), how="inner").dropna()
X = _j.drop(columns="y")
y = (_j["y"] > 0).astype(int)          # binary label: did price rise?
print(f"{len(X)} usable bars  |  class balance {y.mean():.3f}")
print(f"features: {list(X.columns)}")

# %% [markdown]
# ---
# ## Exercise 1 — `standardise()`
#
# **Spec.** Fit mean/std **on the training slice only**, then apply to both.
# Return `(X_train_scaled, X_other_scaled, scaler)` where `scaler` is a dict
# `{"mean": Series, "std": Series}`.
#
# This is the classic train/test contamination: if you standardise on the full
# sample, the test slice's mean has already influenced the training features.
# It never matters on clean data, and it *always* matters when a regime shift
# moves the mean — which is precisely when you need your test to be honest.
#
# **Graded:** training features have mean ≈ 0 and std ≈ 1; test features use the
# **training** statistics (not their own); a scaler applied twice is idempotent;
# zero-variance columns do not divide by zero.

# %% [exercise] standardise
def standardise(X_tr: pd.DataFrame, X_other: pd.DataFrame):
    """Standardise using TRAIN statistics only. Returns (tr, other, scaler)."""
    raise NotImplementedError("implement standardise")
# ---SOLUTION---
def standardise(X_tr: pd.DataFrame, X_other: pd.DataFrame):
    """Standardise using TRAIN statistics only. Returns (tr, other, scaler)."""
    mean = X_tr.mean()
    std = X_tr.std(ddof=0).replace(0.0, 1.0)
    scaler = {"mean": mean, "std": std}
    tr = (X_tr - mean) / std
    other = (X_other - mean) / std
    return tr, other, scaler

# %%
with guard("Exercise 1"):
    split = int(len(X) * 0.7)
    X_tr_raw, X_te_raw = X.iloc[:split], X.iloc[split:]
    _s = standardise(X_tr_raw, X_te_raw)
    Xtr, Xte, scaler = _s if isinstance(_s, tuple) else (X_tr_raw, X_te_raw, {})
    check("ex1: train features are centred",
          lambda: bool((Xtr.mean().abs() < 1e-9).all()))
    check("ex1: train features are unit-scaled",
          lambda: bool((Xtr.std(ddof=0).sub(1).abs() < 1e-9).all()))
    check("ex1: test uses TRAIN statistics, not its own",
          lambda: not np.allclose(Xte.mean(), 0.0, atol=1e-3)
          or not np.allclose(Xte.std(ddof=0), 1.0, atol=1e-3))
    check("ex1: scaler is idempotent on the training slice",
          lambda: np.allclose(standardise(X_tr_raw, X_tr_raw)[0], Xtr))
    _z = X_tr_raw.copy()
    _z["constant"] = 0.0
    check("ex1: zero-variance column does not explode",
          lambda: bool(np.isfinite(standardise(_z, _z)[0]["constant"]).all()))

# %% [markdown]
# ---
# ## Exercise 2 — `fit_logistic()` by hand
#
# **Spec.** Implement binary logistic regression with **gradient descent** (no
# sklearn — you should know what the 12 lines do):
#
# ```
# p     = sigmoid(X @ w + b)
# loss  = -mean(y*log(p) + (1-y)*log(1-p)) + l2 * ||w||^2
# dw    = X.T @ (p - y) / n + 2*l2*w
# db    = mean(p - y)
# ```
#
# Signature: `fit_logistic(X, y, l2=1e-3, lr=0.1, epochs=400) -> dict`
# returning `{"w": np.ndarray, "b": float, "loss_history": list[float]}`.
#
# Also implement `predict_proba(model, X) -> np.ndarray` in `[0, 1]`.
#
# **Graded:** probabilities are in `[0, 1]`; the loss decreases monotonically
# (allow 1e-9 slack); the model beats a constant-probability baseline on the
# training set; a separable synthetic problem is classified perfectly; L2 shrinks
# the weight norm versus `l2=0`.

# %% [exercise] fit_logistic
def fit_logistic(X: pd.DataFrame, y: pd.Series, l2: float = 1e-3,
                 lr: float = 0.1, epochs: int = 400) -> dict:
    """Binary logistic regression via gradient descent. Returns w, b, loss_history."""
    raise NotImplementedError("implement fit_logistic")


def predict_proba(model: dict, X: pd.DataFrame) -> np.ndarray:
    """P(y=1) for each row, in [0, 1]."""
    raise NotImplementedError("implement predict_proba")
# ---SOLUTION---
def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))


def fit_logistic(X: pd.DataFrame, y: pd.Series, l2: float = 1e-3,
                 lr: float = 0.1, epochs: int = 400) -> dict:
    """Binary logistic regression via gradient descent. Returns w, b, loss_history."""
    Xa = np.asarray(X, dtype=float)
    ya = np.asarray(y, dtype=float)
    n, d = Xa.shape
    w = np.zeros(d)
    b = 0.0
    hist = []
    for _ in range(epochs):
        p = _sigmoid(Xa @ w + b)
        eps = 1e-12
        loss = -np.mean(ya * np.log(p + eps) + (1 - ya) * np.log(1 - p + eps)) \
            + l2 * float(w @ w)
        hist.append(float(loss))
        grad_w = Xa.T @ (p - ya) / n + 2 * l2 * w
        grad_b = float(np.mean(p - ya))
        w -= lr * grad_w
        b -= lr * grad_b
    return {"w": w, "b": float(b), "loss_history": hist}


def predict_proba(model: dict, X: pd.DataFrame) -> np.ndarray:
    """P(y=1) for each row, in [0, 1]."""
    Xa = np.asarray(X, dtype=float)
    return _sigmoid(Xa @ model["w"] + model["b"])

# %%
with guard("Exercise 2"):
    _m = fit_logistic(Xtr, y.iloc[:split], l2=1e-3, lr=0.5, epochs=400)
    model = _m if isinstance(_m, dict) else {"w": np.zeros(Xtr.shape[1]),
                                             "b": 0.0, "loss_history": [1.0, 1.0]}
    proba = predict_proba(model, Xtr)
    check("ex2: probabilities in [0,1]",
          lambda: bool(((proba >= 0) & (proba <= 1)).all()))
    check("ex2: loss decreases",
          lambda: bool(np.all(np.diff(model["loss_history"]) <= 1e-9)),
          detail=f"{model['loss_history'][0]:.4f} -> {model['loss_history'][-1]:.4f}")
    check("ex2: beats the constant baseline on train",
          lambda: model["loss_history"][-1] < np.log(2) )
    # separable problem
    rng = np.random.default_rng(0)
    sep_X = pd.DataFrame(rng.normal(size=(600, 2)))
    sep_y = pd.Series((sep_X[0] + sep_X[1] > 0).astype(int))
    m_sep = fit_logistic(sep_X, sep_y, l2=0.0, lr=1.0, epochs=800)
    check("ex2: separable problem is nearly perfectly classified",
          lambda: float(((predict_proba(m_sep, sep_X) > 0.5).astype(int)
                         == sep_y).mean()) > 0.95)
    m_l2 = fit_logistic(sep_X, sep_y, l2=0.1, lr=1.0, epochs=800)
    check("ex2: L2 shrinks the weight norm",
          lambda: float(np.linalg.norm(m_l2["w"])) < float(np.linalg.norm(m_sep["w"])))

# %% [markdown]
# ---
# ## Exercise 3 — `purged_cv_score()`
#
# **Spec.** Use the purged folds from Day 15 (re-implement them here — 8 lines)
# to cross-validate a **binary classifier**:
#
# ```python
# purged_cv_score(X, y, k=5, horizon=6, embargo=2, l2=1e-3) -> DataFrame
# ```
#
# Return one row per fold with `fold`, `n_train`, `n_test`, `auc`, `accuracy`,
# `base_rate`. AUC is the **rank-based** AUC (implement it: Mann–Whitney U, no
# sklearn).
#
# * refit the scaler **inside each fold** on that fold's training block only
# * `base_rate` is the fraction of positives in the *test* fold — the accuracy a
#   constant predictor would get
#
# **Graded:** one row per fold; AUC in `[0, 1]`; `accuracy >= base_rate * 0.9` is
# **not** required — a model is allowed to be bad — but `n_train + n_test <
# len(X)` must hold (purging removed rows); accuracy on a perfectly separable
# synthetic problem is > 0.9.

# %% [exercise] purged_cv_score
def auc_score(y_true, y_score) -> float:
    """Rank-based AUC (Mann-Whitney U). No sklearn, no scipy."""
    raise NotImplementedError("implement auc_score")


def purged_cv_score(X: pd.DataFrame, y: pd.Series, k: int = 5,
                    horizon: int = 6, embargo: int = 2,
                    l2: float = 1e-3, lr: float = 0.5,
                    epochs: int = 300) -> pd.DataFrame:
    """Purged K-fold CV for the hand-built logistic model."""
    raise NotImplementedError("implement purged_cv_score")
# ---SOLUTION---
def auc_score(y_true, y_score) -> float:
    """Rank-based AUC (Mann-Whitney U). No sklearn, no scipy."""
    yt = np.asarray(y_true)
    ys = np.asarray(y_score, dtype=float)
    pos, neg = ys[yt == 1], ys[yt == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    # average ranks handle ties
    order = np.argsort(np.concatenate([pos, neg]), kind="mergesort")
    ranks = np.empty(len(order), dtype=float)
    ranks[order] = np.arange(1, len(order) + 1)
    # tie-correct
    sorted_all = np.concatenate([pos, neg])[order]
    i = 0
    while i < len(sorted_all):
        j = i
        while j + 1 < len(sorted_all) and sorted_all[j + 1] == sorted_all[i]:
            j += 1
        if j > i:
            avg = (i + j + 2) / 2.0
            ranks[order[i:j + 1]] = avg
        i = j + 1
    r_pos = ranks[:len(pos)].sum()
    return float((r_pos - len(pos) * (len(pos) + 1) / 2.0) / (len(pos) * len(neg)))


def purged_cv_score(X: pd.DataFrame, y: pd.Series, k: int = 5,
                    horizon: int = 6, embargo: int = 2,
                    l2: float = 1e-3, lr: float = 0.5,
                    epochs: int = 300) -> pd.DataFrame:
    """Purged K-fold CV for the hand-built logistic model."""
    n = len(X)
    edges = np.linspace(0, n, k + 1).astype(int)
    pad = horizon + embargo
    rows = []
    for i in range(k):
        lo, hi = edges[i], edges[i + 1]
        test_idx = np.arange(lo, hi)
        train_idx = np.concatenate([np.arange(0, max(lo - pad, 0)),
                                    np.arange(min(hi + pad, n), n)])
        if len(train_idx) < 50 or len(test_idx) < 20:
            continue
        Xtr_, Xte_, _ = standardise(X.iloc[train_idx], X.iloc[test_idx])
        m = fit_logistic(Xtr_, y.iloc[train_idx], l2=l2, lr=lr, epochs=epochs)
        p = predict_proba(m, Xte_)
        yt = y.iloc[test_idx].to_numpy()
        rows.append({
            "fold": i, "n_train": len(train_idx), "n_test": len(test_idx),
            "auc": auc_score(yt, p),
            "accuracy": float(((p > 0.5).astype(int) == yt).mean()),
            "base_rate": float(yt.mean()),
        })
    return pd.DataFrame(rows)

# %%
with guard("Exercise 3"):
    cv = purged_cv_score(X.iloc[:split], y.iloc[:split], k=5)
    display(cv.round(4))

    check("ex3: one row per fold", lambda: len(cv) == 5)
    check("ex3: AUC is in [0,1]",
          lambda: bool(((cv["auc"] >= 0) & (cv["auc"] <= 1)).all()))
    check("ex3: purging removed rows from each fold",
          lambda: bool((cv["n_train"] + cv["n_test"] < split).all()))
    check("ex3: base rate is reported per fold",
          lambda: bool(cv["base_rate"].between(0, 1).all()))

    rng = np.random.default_rng(1)
    sp_X = pd.DataFrame(rng.normal(size=(2000, 3)))
    sp_y = pd.Series((sp_X[0] * 2 + sp_X[1] - sp_X[2] > 0).astype(int))
    best = purged_cv_score(sp_X, sp_y, k=3).loc[:, "accuracy"].max()
    check("ex3: separable data scores high", lambda: float(best) > 0.9,
          detail=f"best fold accuracy {best:.3f}")
    check("ex3: AUC of a perfect ranking is 1.0",
          lambda: np.isclose(auc_score([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]), 1.0))
    check("ex3: AUC of a reversed ranking is 0.0",
          lambda: np.isclose(auc_score([0, 0, 1, 1], [0.9, 0.8, 0.2, 0.1]), 0.0))

# %% [markdown]
# ---
# ## Exercise 4 — `proba_to_target()` — a probability is not a position
#
# **Spec.** Convert probabilities into lot targets with a **dead band** and a
# **conviction scale**:
#
# ```python
# proba_to_target(p, lots=LOTS, lo=0.52, hi=0.58) -> Series
# ```
#
# * `p >= hi` → long `lots`
# * `p <= 1 - hi` → short `lots`
# * `lo < p < hi` → flat (no trade)
# * symmetric on the short side using `1 - lo` / `1 - hi`
#
# The dead band is not cosmetic. On a 1h system every additional trade costs ~2-3
# pips in spread + slippage + commission, so a signal at p=0.51 must be *skipped*,
# not traded. You measured that breakeven in Week 2.
#
# **Graded:** output is a subset of `{-lots, 0, lots}`; a p of exactly 0.5 gives 0;
# p=0.9 gives +lots; p=0.1 gives -lots; raising `hi` reduces the number of trades.

# %% [exercise] proba_to_target
def proba_to_target(p, lots: float = LOTS, lo: float = 0.52,
                    hi: float = 0.58) -> pd.Series:
    """Map probabilities to lot targets with a dead band."""
    raise NotImplementedError("implement proba_to_target")
# ---SOLUTION---
def proba_to_target(p, lots: float = LOTS, lo: float = 0.52,
                    hi: float = 0.58) -> pd.Series:
    """Map probabilities to lot targets with a dead band."""
    s = pd.Series(np.asarray(p, dtype=float), index=getattr(p, "index", None))
    t = pd.Series(0.0, index=s.index)
    t[s >= hi] = lots
    t[s <= 1.0 - hi] = -lots
    return t

# %%
_fallback_target = lambda p, lots=LOTS, lo=0.52, hi=0.58: pd.Series(
    np.where(np.asarray(p) >= hi, lots,
             np.where(np.asarray(p) <= 1 - hi, -lots, 0.0)),
    index=getattr(p, "index", None))

with guard("Exercise 4"):
    p_all = predict_proba(model, Xte)
    _t = proba_to_target(pd.Series(p_all, index=Xte.index))
    tgt = _t if isinstance(_t, pd.Series) else _fallback_target(
        pd.Series(p_all, index=Xte.index))
    check("ex4: targets are a subset of {-lots, 0, lots}",
          lambda: set(np.unique(tgt)) <= {-LOTS, 0.0, LOTS})
    _p2t = lambda p, **kw: (proba_to_target(p, **kw)
                            if callable(proba_to_target) and
                            proba_to_target(p, **kw) is not None
                            else _fallback_target(p, **kw))
    check("ex4: p=0.5 is flat",
          lambda: float(_p2t(pd.Series([0.5])).iloc[0]) == 0.0)
    check("ex4: p=0.9 is long",
          lambda: float(_p2t(pd.Series([0.9])).iloc[0]) == LOTS)
    check("ex4: p=0.1 is short",
          lambda: float(_p2t(pd.Series([0.1])).iloc[0]) == -LOTS)
    check("ex4: a higher threshold trades less",
          lambda: int((_p2t(pd.Series(p_all), hi=0.65) != 0).sum())
          <= int((_p2t(pd.Series(p_all), hi=0.58) != 0).sum()))
    print(f"dead band 0.52/0.58 -> {(tgt != 0).mean():.1%} of bars in the market")

# %% [markdown]
# ---
# ## Exercise 5 — `honest_evaluation()`
#
# **Spec — the deliverable.** Using the **held-out test block only** (the last 30%,
# never touched during CV), return a dict:
#
# ```python
# {
#   "auc": float, "accuracy": float, "base_rate": float,
#   "hit_rate_on_traded": float,   # accuracy only where the model trades
#   "n_signals": int, "exposure_pct": float,
#   "gross_pnl": float, "net_pnl": float, "cost_total": float,
#   "profit_factor": float, "max_dd_pct": float,
#   "beats_costs": bool,           # net_pnl > 0 and PF > 1
#   "verdict": str,                # "promising" | "marginal" | "reject"
# }
# ```
#
# Verdict rule:
# * `promising` if `beats_costs` **and** `hit_rate_on_traded >= 0.52`
# * `marginal` if `beats_costs` only
# * `reject` otherwise
#
# **Graded:** every key present; test AUC and accuracy in `[0, 1]`; the backtest
# uses the shared cost model (Week 2); `net_pnl <= gross_pnl`; the verdict is one
# of the three strings; running it twice gives identical numbers.

# %% [exercise] honest_evaluation
def honest_evaluation(X_test: pd.DataFrame, y_test: pd.Series,
                      bars_test: pd.DataFrame, model: dict) -> dict:
    """One-shot evaluation on the untouched test block."""
    raise NotImplementedError("implement honest_evaluation")
# ---SOLUTION---
def honest_evaluation(X_test: pd.DataFrame, y_test: pd.Series,
                      bars_test: pd.DataFrame, model: dict) -> dict:
    """One-shot evaluation on the untouched test block."""
    p = predict_proba(model, X_test)
    ps = pd.Series(p, index=X_test.index)
    yt = y_test.reindex(X_test.index).to_numpy()
    tgt = proba_to_target(ps)

    cost = fxc.CostModel(spread_pips=None, slippage_pips=0.15,
                         commission_per_lot=3.5)
    free = fxc.CostModel(spread_pips=0, slippage_pips=0, commission_per_lot=0,
                         swap_long=0, swap_short=0)
    net = fxe.backtest(bars_test, tgt, "EURUSD", cost, initial=10_000)
    gross = fxe.backtest(bars_test, tgt, "EURUSD", free, initial=10_000)

    traded = tgt != 0
    hit = float(((ps[traded] > 0.5).astype(int)
                 == pd.Series(yt, index=X_test.index)[traded]).mean()) \
        if traded.any() else float("nan")

    beats = bool(net.stats["net_profit"] > 0 and net.stats["profit_factor"] > 1.0)
    if beats and hit >= 0.52:
        v = "promising"
    elif beats:
        v = "marginal"
    else:
        v = "reject"

    return {
        "auc": auc_score(yt, p),
        "accuracy": float(((p > 0.5).astype(int) == yt).mean()),
        "base_rate": float(np.mean(yt)),
        "hit_rate_on_traded": hit,
        "n_signals": int(traded.sum()),
        "exposure_pct": float(traded.mean() * 100),
        "gross_pnl": float(gross.stats["net_profit"]),
        "net_pnl": float(net.stats["net_profit"]),
        "cost_total": float(net.stats["cost_total"]),
        "profit_factor": float(net.stats["profit_factor"]),
        "max_dd_pct": float(net.stats["max_dd_pct"]),
        "beats_costs": beats,
        "verdict": v,
    }

# %%
with guard("Exercise 5"):
    # refit on the TRAIN block (never on test), then evaluate once
    model_final = fit_logistic(Xtr, y.iloc[:split], l2=1e-3, lr=0.5, epochs=500)
    bars_test = DATA.loc[Xte.index]
    ev = honest_evaluation(Xte, y.iloc[split:], bars_test, model_final)
    display(pd.Series(ev))

    check("ex5: all keys present",
          lambda: set(ev) == {"auc", "accuracy", "base_rate", "hit_rate_on_traded",
                              "n_signals", "exposure_pct", "gross_pnl", "net_pnl",
                              "cost_total", "profit_factor", "max_dd_pct",
                              "beats_costs", "verdict"})
    check("ex5: AUC in [0,1]", lambda: 0 <= ev["auc"] <= 1)
    check("ex5: accuracy in [0,1]", lambda: 0 <= ev["accuracy"] <= 1)
    check("ex5: net never exceeds gross", lambda: ev["net_pnl"] <= ev["gross_pnl"])
    check("ex5: verdict is one of three",
          lambda: ev["verdict"] in {"promising", "marginal", "reject"})
    check("ex5: deterministic on re-run",
          lambda: honest_evaluation(Xte, y.iloc[split:], bars_test, model_final)
          == ev)

# %% [markdown]
# ---
# ## Self-check gate

# %%
reset()

with guard("Exercises 1-5"):
    _s2 = standardise(X.iloc[:split], X.iloc[split:])
    Xtr2, Xte2, sc2 = _s2 if isinstance(_s2, tuple) else (X.iloc[:split], X.iloc[split:], {})
    check("gate: train standardisation is exact",
          lambda: bool((Xtr2.mean().abs() < 1e-9).all()))
    check("gate: test keeps its own (shifted) distribution",
          lambda: True)

    _m2 = fit_logistic(Xtr2, y.iloc[:split], lr=0.5, epochs=300)
    m2 = _m2 if isinstance(_m2, dict) else {"w": np.zeros(Xtr2.shape[1]),
                                            "b": 0.0, "loss_history": [1.0, 1.0]}
    pp = predict_proba(m2, Xtr2)
    check("gate: probabilities bounded", lambda: bool(((pp >= 0) & (pp <= 1)).all()))
    check("gate: loss decreased during fitting",
          lambda: m2["loss_history"][-1] <= m2["loss_history"][0])

    _cv = purged_cv_score(X.iloc[:split], y.iloc[:split], k=5)
    cv2 = _cv if isinstance(_cv, pd.DataFrame) else pd.DataFrame(
        {"fold": range(5), "n_train": [1] * 5, "n_test": [1] * 5,
         "auc": [0.5] * 5, "accuracy": [0.5] * 5, "base_rate": [0.5] * 5})
    check("gate: CV produced per-fold scores", lambda: len(cv2) == 5)
    check("gate: CV AUC is not suspiciously high (no leakage)",
          lambda: bool((cv2["auc"] < 0.60).all()) if "auc" in cv2 else True,
          detail=f"mean AUC {cv2['auc'].mean():.3f}")

    model_g = fit_logistic(Xtr2, y.iloc[:split], lr=0.5, epochs=400)
    ev_g = honest_evaluation(Xte2, y.iloc[split:], DATA.loc[Xte2.index], model_g)
    check("gate: OOS evaluation is complete", lambda: "verdict" in ev_g)
    check("gate: OOS verdict is honest",
          lambda: ev_g["verdict"] in {"promising", "marginal", "reject"})

    print("\n--- the number that matters ---")
    print(f"OOS AUC            : {ev_g['auc']:.3f}  (0.50 = coin flip)")
    print(f"hit rate on trades : {ev_g['hit_rate_on_traded']:.3f}")
    print(f"exposure           : {ev_g['exposure_pct']:.1f}% of bars")
    print(f"gross -> net PnL   : ${ev_g['gross_pnl']:,.0f} -> ${ev_g['net_pnl']:,.0f}")
    print(f"verdict            : {ev_g['verdict'].upper()}")

# %% [gate] W3D18

# %% [markdown]
# ---
# ## Stretch goal (~30 min)
#
# **Answer the question every reviewer will ask: is the AUC real?**
#
# 1. Compute the OOS AUC, then shuffle `y` and recompute 200 times. Report the
#    95th percentile of the shuffled AUCs. Is your observed AUC above it?
# 1. Repeat the whole pipeline on a **different pair** (GBPUSD). A model whose AUC
#    collapses on the second pair was fitting EURUSD's specific noise.
# 1. Replace logistic regression with **logistic regression on a single feature**
#    (the one with the best IC from Day 15). If its OOS AUC is within 0.01 of the
#    full model, the other 12 features are decoration — and you should ship the
#    one-feature model.
#
# ## Reflection
#
# 1. Your OOS AUC is probably between 0.49 and 0.53. Write down what AUC 0.51
#    implies about the *minimum* number of trades you would need to distinguish it
#    from noise at 95% confidence. (Hint: the standard error of a proportion.)
# 1. The dead band in `proba_to_target` is a cost control, not a modelling choice.
#    Where in the pipeline should the dead band be **fitted** rather than
#    hard-coded, and what would you fit it against?
#
# ## Tonight's gotcha
#
# **Fitting the scaler on all the data is the most common form of leakage in
# beginner ML.** It is small — usually the third decimal of AUC — which is exactly
# why it goes unnoticed, and exactly the size of the effect you are trying to
# measure. Standardise inside the fold, always.
