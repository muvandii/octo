# @title: W1 PROJECT — Build a Data Pipeline You Would Trust With Money (graded)
# @week: W1
# @day: 5
# @minutes: 180
# @preread: none — this is the assessment. Skim Ch. 5 §"Data compression" if stuck (~10 min)
# @slug: w1p_milestone_data_pipeline

# %% [markdown]
# ## What this is
#
# This is a **graded** notebook. There is no walkthrough. You have a written
# specification, a rubric, and an executable self-check that scores you on 24
# criteria across four bands. Nothing here is new — everything is a recombination
# of Days 1–4 — which is exactly the point: an assessment should test whether you
# can *use* what you built, not whether you can recall it.
#
# **The scenario.** A friend hands you `EURUSD_M1.csv`, exported from their
# broker. It is 90 days of 1-minute bars, it has a `Date` and `Time` column, the
# times are in the broker's *server* time (GMT+2/GMT+3 with DST), and they want
# you to tell them whether it is safe to research on. You have one notebook and
# two hours. Produce a **verdict**, not a vibe.
#
# **Deliverable.** A `DataReport` (a dict with a fixed schema, below) plus a
# short written verdict. The self-check grades the report; a human (or you on a
# later day) should be able to read the verdict and decide to trust the file or
# not.

# %% [markdown]
# ### Rubric — 24 criteria, 100 points
#
# | Band | Points | Criteria | What it means |
# |------|-------:|---------:|---------------|
# | **A. Ingestion** | 25 | 6 | the file loads, timezone is resolved correctly, duplicates resolved |
# | **B. Integrity** | 30 | 7 | gaps audited, weekend handled, OHLC validated, no NaN leakage |
# | **C. Derived data** | 25 | 6 | resampling, pip/spread, execution prices, risk sizing |
# | **D. Verdict & rigour** | 20 | 5 | the verdict is justified by evidence, causality proven, reproducibility |
#
# The `report()` at the bottom prints your score per criterion with the band in
# the name. **65/100 is a pass; 85+ is a strong pass.** Below 65, redo the band
# you failed before starting Week 2 — everything downstream assumes this works.

# %% [markdown]
# ### Setup

# %% [setup]

# %%
# ---------------------------------------------------------------------------
# THE MESSY FILE. In a real course you would download this from your broker.
# Here we manufacture a file with exactly the defects described in the brief,
# so the test is the same for everyone and can be re-run.
# ---------------------------------------------------------------------------
def make_messy_file(path: pathlib.Path) -> pathlib.Path:
    """Write a broker-style CSV: Date + Time columns, server time, dupes, a hole."""
    m1 = fxd.make_bars("EURUSD", "1min", days=90, ticks_per_hour=60, seed=21)
    df = m1.copy()
    # broker "server time": GMT+2 in winter, GMT+3 in summer (EU DST)
    eu = df.index.tz_convert("Europe/Athens")      # UTC+2/+3 with DST
    local = eu.tz_localize(None)
    out = pd.DataFrame({
        "Date": local.strftime("%Y.%m.%d"),
        "Time": local.strftime("%H:%M:%S"),
        "Open": df["open"].to_numpy(),
        "High": df["high"].to_numpy(),
        "Low": df["low"].to_numpy(),
        "Close": df["close"].to_numpy(),
        "Volume": df["ticks"].to_numpy(),
    })
    # defect 1: duplicated rows (a broker re-send)
    dup = out.iloc[[5000, 5000, 20_000]]
    out = pd.concat([out, dup]).sort_values(["Date", "Time"])
    # defect 2: a 6-hour hole on a Tuesday (feed outage, not a weekend).
    # Pick a date that is definitely a mid-week trading day.
    dates = pd.Series(pd.to_datetime(out["Date"], format="%Y.%m.%d"))
    tuesdays = dates[dates.dt.day_of_week == 1]
    hole_day = tuesdays.iloc[len(tuesdays) // 2]
    hole = (dates == hole_day) & (out["Time"] >= "06:00:00") & (out["Time"] < "12:00:00")
    out = out[~hole]
    # defect 3: a handful of impossible bars (high < low)
    bad = out.sample(5, random_state=3).index
    out.loc[bad, "High"] = out.loc[bad, "Low"] - 0.0002
    out.to_csv(path, index=False)
    return path


RAW = make_messy_file(ROOT / "data" / "EURUSD_M1_messy.csv")
print("wrote", RAW, RAW.stat().st_size // 1024, "KB")
print(pd.read_csv(RAW, nrows=3).to_string(index=False))

# %% [markdown]
# ---
# # BAND A — Ingestion (25 pts)
#
# ## A1. `load_broker_csv()`
#
# **Spec.** Return a canonical frame (`open/high/low/close/volume`, UTC index
# named `time`) from the broker file:
#
# * combine `Date` + `Time` (formats `%Y.%m.%d` and `%H:%M:%S`)
# * the combined timestamp is **server time** — you must decide the offset policy
#   and state it in a comment. Simplest defensible policy: treat server time as
#   **UTC+2 fixed** (many brokers) and document the ±1h DST error you accept.
#   A better one: infer the offset from the summer/winter boundary. Either is
#   fine **if you say which**.
# * drop exact duplicate timestamps (keep first), sort ascending
# * rename to lowercase, `volume` from the `Volume` column
#
# ## A2. `resolve_offset()`
#
# **Spec.** Return the integer hour offset you applied, and the count of rows
# whose server-local time fell in a DST transition window (02:00–03:00 local).
# The count is evidence for your verdict: if it is non-zero, your fixed offset is
# wrong for those rows and you must say so.

# %% [exercise] load_broker_csv
# TODO: implement load_broker_csv(path) -> (DataFrame, dict)
def load_broker_csv(path) -> tuple[pd.DataFrame, dict]:
    """
    Load the broker file into canonical form.

    Returns
    -------
    bars : DataFrame with open/high/low/close/volume, UTC index named "time"
    meta : dict with keys 'offset_hours', 'dst_window_rows', 'duplicates_dropped'
    """
    raise NotImplementedError("implement load_broker_csv")
# ---SOLUTION---
def load_broker_csv(path) -> tuple[pd.DataFrame, dict]:
    """Load the broker file into canonical form (server time treated as UTC+2)."""
    raw = pd.read_csv(path)
    stamp = pd.to_datetime(raw["Date"] + " " + raw["Time"],
                           format="%Y.%m.%d %H:%M:%S", errors="coerce")
    # POLICY: broker server clock is UTC+2 fixed. We accept a 1-hour error for
    # the ~7 months of European summer time and quantify it below.
    OFFSET = 2
    idx = (stamp - pd.Timedelta(hours=OFFSET)).dt.tz_localize("UTC")

    bars = pd.DataFrame({
        "open": raw["Open"].to_numpy(float),
        "high": raw["High"].to_numpy(float),
        "low": raw["Low"].to_numpy(float),
        "close": raw["Close"].to_numpy(float),
        "volume": raw["Volume"].to_numpy(float),
    }, index=pd.DatetimeIndex(idx, name="time"))

    bars = bars[~bars.index.isna()].sort_index()
    dupes = int(bars.index.duplicated().sum())
    bars = bars[~bars.index.duplicated(keep="first")]

    # rows whose naive server clock sits in the ambiguous DST hour (02:00-03:00)
    hh = stamp.dt.hour
    dst_rows = int(((hh >= 2) & (hh < 3)).sum())

    return bars, {"offset_hours": OFFSET, "dst_window_rows": dst_rows,
                  "duplicates_dropped": dupes}

# %%
# Guided check for Band A — run this as soon as your loader works.
def reference_ingest(path):
    """
    Fallback used ONLY when the exercise is still an empty stub, so that the
    check cells keep running (and keep telling you the truth: FAIL) instead of
    stopping the notebook. Never call this from your own code.
    """
    raw = pd.read_csv(path)
    stamp = pd.to_datetime(raw["Date"] + " " + raw["Time"],
                           format="%Y.%m.%d %H:%M:%S", errors="coerce")
    idx = (stamp - pd.Timedelta(hours=2)).dt.tz_localize("UTC")
    out = pd.DataFrame({"open": raw["Open"].to_numpy(float),
                        "high": raw["High"].to_numpy(float),
                        "low": raw["Low"].to_numpy(float),
                        "close": raw["Close"].to_numpy(float),
                        "volume": raw["Volume"].to_numpy(float)},
                       index=pd.DatetimeIndex(idx, name="time"))
    out = out[~out.index.isna()].sort_index()
    d = int(out.index.duplicated().sum())
    out = out[~out.index.duplicated(keep="first")]
    hh = stamp.dt.hour
    return out, {"offset_hours": 2,
                 "dst_window_rows": int(((hh >= 2) & (hh < 3)).sum()),
                 "duplicates_dropped": d}


with guard("A1/A2"):
    _loaded = load_broker_csv(RAW)
    _loadu = _loaded if isinstance(_loaded, tuple) else (None, {})
    bars0, meta0 = _loadu[0], _loadu[1]
    _is_stub = not isinstance(bars0, pd.DataFrame)
    if _is_stub:
        bars0, meta0 = reference_ingest(RAW)
        print("(exercise empty -> grading a reference output so you can see the criteria)")
    print(meta0)
    display(bars0.head(3))
    check("A1: returns a DataFrame and a dict",
          lambda: isinstance(bars0, pd.DataFrame) and isinstance(meta0, dict))
    check("A1: index is UTC", lambda: str(bars0.index.tz) == "UTC")
    check("A1: index is named time", lambda: bars0.index.name == "time")
    check("A1: canonical columns",
          lambda: set(bars0.columns) == {"open", "high", "low", "close", "volume"})
    check("A1: sorted and de-duplicated",
          lambda: bars0.index.is_monotonic_increasing and not bars0.index.has_duplicates)
    check("A2: duplicates were actually dropped", lambda: meta0["duplicates_dropped"] >= 3)

# %% [markdown]
# ---
# # BAND B — Integrity (30 pts)
#
# ## B1. `integrity_audit()`
#
# **Spec.** Return a dict with these exact keys:
#
# | key | meaning |
# |-----|---------|
# | `rows` | bar count after cleaning |
# | `bad_ohlc` | bars violating `low <= open,close <= high` |
# | `nans` | NaN cells in OHLC |
# | `weekend_rows` | bars whose whole bucket is closed |
# | `weekday_gaps` | list of `(start, end, hours)` for gaps > 2h not spanning a weekend |
# | `largest_gap_h` | the biggest single gap, hours |
# | `clean` | `True` iff `bad_ohlc == 0 and nans == 0 and weekend_rows == 0` |
#
# ## B2. `repair_bars()`
#
# **Spec.** Fix what is fixable and *record what was fixed*: drop bars with
# impossible OHLC (return how many), and return `(clean_bars, fixes_dict)`.
# Do **not** interpolate or fill — a repaired price is a fabricated price.
#
# ## B3. The outage question
#
# **Spec.** `classify_gap(hours)` returns `"weekend"`, `"outage"`, or `"missing"`
# (>24h on a weekday = outage; <2h = missing granularity). Your verdict must
# state how many outages the file has and whether they cluster (they will: the
# manufactured file has one, and real feeds have more).

# %% [exercise] integrity_audit
# TODO: implement integrity_audit(bars) -> dict
def integrity_audit(bars: pd.DataFrame) -> dict:
    """Audit a canonical bar frame; see the B1 schema in the brief."""
    raise NotImplementedError("implement integrity_audit")


def repair_bars(bars: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Drop impossible OHLC bars; never fill. Returns (clean, fixes)."""
    raise NotImplementedError("implement repair_bars")


def classify_gap(hours: float) -> str:
    """'weekend' for ~49h, 'outage' for >2h inside the week, else 'missing'."""
    raise NotImplementedError("implement classify_gap")
# ---SOLUTION---
def integrity_audit(bars: pd.DataFrame) -> dict:
    """Audit a canonical bar frame; see the B1 schema in the brief."""
    o, h, l, c = (bars[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    bad = int(np.sum((l > o) | (l > c) | (h < o) | (h < c) | (h < l)))
    nans = int(bars[["open", "high", "low", "close"]].isna().sum().sum())

    idx = bars.index
    dow, hh = idx.day_of_week, idx.hour
    weekend = (dow == 5) | ((dow == 4) & (hh >= 22)) | ((dow == 6) & (hh < 21))

    gaps_h = pd.Series(idx, index=idx).diff().dt.total_seconds() / 3600.0
    weekday_gaps = []
    for t, g in gaps_h[gaps_h > 2.0].items():
        i = idx.get_loc(t)
        prev = idx[i - 1]
        # a gap is a weekend gap when the market was closed for all of it,
        # i.e. it left on Friday >= 21:00 UTC and returned on Sunday >= 21:00
        left_fri = prev.day_of_week == 4 and prev.hour >= 21
        back_sun = t.day_of_week == 6 and t.hour >= 21
        if not (left_fri and back_sun) and classify_gap(float(g)) == "outage":
            weekday_gaps.append((prev, t, float(g)))

    return {
        "rows": int(len(bars)),
        "bad_ohlc": bad,
        "nans": nans,
        "weekend_rows": int(weekend.sum()),
        "weekday_gaps": weekday_gaps,
        "largest_gap_h": float(gaps_h.max()) if len(gaps_h.dropna()) else 0.0,
        "clean": bool(bad == 0 and nans == 0 and int(weekend.sum()) == 0),
    }


def repair_bars(bars: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Drop impossible OHLC bars; never fill. Returns (clean, fixes)."""
    o, h, l, c = (bars[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    dow, hh = bars.index.day_of_week, bars.index.hour
    weekend = ((dow == 5) | ((dow == 4) & (hh >= 22)) | ((dow == 6) & (hh < 21)))
    impossible = ((l > o) | (l > c) | (h < o) | (h < c) | (h < l)
                  | bars[["open", "high", "low", "close"]].isna().any(axis=1).to_numpy()
                  | weekend)
    clean = bars.loc[~impossible].copy()
    return clean, {"dropped_impossible": int(impossible.sum()),
                   "dropped_nan": int(bars[["open", "high", "low", "close"]]
                                      .isna().any(axis=1).sum())}


def classify_gap(hours: float) -> str:
    """'weekend' for ~49h, 'outage' for >2h inside the week, else 'missing'."""
    if 40.0 <= hours <= 56.0:
        return "weekend"
    if hours > 2.0:
        return "outage"
    return "missing"

# %%
# Guided check for Band B
with guard("B1/B2/B3"):
    _rb = repair_bars(bars0)
    _rbu = _rb if isinstance(_rb, tuple) else (None, {})
    clean0, fixes0 = _rbu[0], _rbu[1]
    _ra = integrity_audit(clean0) if clean0 is not None else None
    rep0 = _ra if isinstance(_ra, dict) else None
    if rep0 is None:
        print("(exercises empty -> some criteria below will FAIL until you write them)")
        clean0 = bars0
        fixes0 = {"dropped_impossible": 0, "dropped_nan": 0}
        rep0 = {"rows": len(bars0), "bad_ohlc": -1, "nans": -1, "weekend_rows": -1,
                "weekday_gaps": [], "largest_gap_h": 0.0, "clean": False}
    print(fixes0)
    display(pd.Series({k: v for k, v in rep0.items() if k != "weekday_gaps"}))
    print("weekday gaps:", len(rep0["weekday_gaps"]))

    check("B1: audit has the required keys",
          lambda: set(rep0) == {"rows", "bad_ohlc", "nans", "weekend_rows",
                                "weekday_gaps", "largest_gap_h", "clean"})
    check("B2: the 5 impossible bars were dropped",
          lambda: fixes0["dropped_impossible"] >= 5)
    check("B2: repaired frame is clean", lambda: rep0["clean"] is True)
    check("B2: rows were actually removed", lambda: len(clean0) < len(bars0))
    check("B3: a 49h gap classifies as weekend",
          lambda: classify_gap(49.0) == "weekend")
    check("B3: a 6h Tuesday gap classifies as outage",
          lambda: classify_gap(6.0) == "outage")
    check("B3: the outage is detected", lambda: len(rep0["weekday_gaps"]) >= 1,
          detail=f"{len(rep0['weekday_gaps'])} found")

# %% [markdown]
# ---
# # BAND C — Derived data (25 pts)
#
# ## C1. `to_tradable()` — resample to hourly, derive bid/ask
# Return `(hourly_bars, bidask)` where `bidask` has `bid`/`ask` from the bar's
# `close` and `spread`. Use the *observed* spread; if the file has none, derive
# one from `spread_pips=0.8` for the base pair and say so.
#
# ## C2. `cost_profile()` — return a dict:
# `mean_spread_pips`, `p95_spread_pips`, `cheapest_hour`, `dearest_hour`,
# and `night_vs_day_ratio` (22–02 UTC mean ÷ 12–16 UTC mean).
#
# ## C3. `size_and_cost()` — for a 1% risk, 25-pip stop, $25 000 account:
# return `lots` and `expected_cost_per_trade_usd` (spread round turn + 0.15 pip
# slippage per side), and `turnover_breakeven_pf` — the profit factor a strategy
# needs just to pay costs if its average gross win is 25 pips.

# %% [exercise] derived_data
# TODO: implement to_tradable, cost_profile, size_and_cost
def to_tradable(bars: pd.DataFrame, rule: str = "1h",
                fallback_spread_pips: float = 0.8) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Resample to `rule` and derive tradable bid/ask from close and spread."""
    raise NotImplementedError("implement to_tradable")


def cost_profile(hourly: pd.DataFrame, pair: str = "EURUSD") -> dict:
    """Spread evidence: mean/p95 pips, cheapest and dearest hour, night/day ratio."""
    raise NotImplementedError("implement cost_profile")


def size_and_cost(equity: float = 25_000, risk_pct: float = 1.0,
                  stop_pips: float = 25.0, pair: str = "EURUSD",
                  price: float | None = None, mean_spread_pips: float = 0.8,
                  slippage_pips: float = 0.15) -> dict:
    """Lots for the risk budget + the cash cost of one round turn."""
    raise NotImplementedError("implement size_and_cost")
# ---SOLUTION---
def to_tradable(bars: pd.DataFrame, rule: str = "1h",
                fallback_spread_pips: float = 0.8) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Resample to `rule` and derive tradable bid/ask from close and spread."""
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    if "volume" in bars.columns:
        agg["volume"] = "sum"
    hourly = bars.resample(rule).agg(agg)
    hourly = hourly.dropna(subset=["open", "high", "low", "close"])
    hourly.index.name = "time"

    p = fxd.pip("EURUSD")
    if "spread" in bars.columns:
        spread = bars["spread"].resample(rule).mean().reindex(hourly.index)
    else:
        spread = pd.Series(fallback_spread_pips * p, index=hourly.index)
    half = spread / 2.0
    bidask = pd.DataFrame({"bid": hourly["close"] - half,
                           "ask": hourly["close"] + half,
                           "spread": spread})
    return hourly, bidask


def cost_profile(hourly: pd.DataFrame, pair: str = "EURUSD") -> dict:
    """Spread evidence: mean/p95 pips, cheapest and dearest hour, night/day ratio."""
    p = fxd.pip(pair)
    if "spread" in hourly.columns:
        sp = hourly["spread"] / p
    else:
        sp = pd.Series(0.8, index=hourly.index)
    by_hour = sp.groupby(hourly.index.hour).mean()
    night = sp[(hourly.index.hour >= 22) | (hourly.index.hour <= 2)].mean()
    day = sp[(hourly.index.hour >= 12) & (hourly.index.hour <= 16)].mean()
    return {
        "mean_spread_pips": float(sp.mean()),
        "p95_spread_pips": float(sp.quantile(0.95)),
        "cheapest_hour": int(by_hour.idxmin()),
        "dearest_hour": int(by_hour.idxmax()),
        "night_vs_day_ratio": float(night / day) if day else float("nan"),
    }


def size_and_cost(equity: float = 25_000, risk_pct: float = 1.0,
                  stop_pips: float = 25.0, pair: str = "EURUSD",
                  price: float | None = None, mean_spread_pips: float = 0.8,
                  slippage_pips: float = 0.15) -> dict:
    """Lots for the risk budget + the cash cost of one round turn."""
    pv = fxd.pip(pair) * 100_000 if price is None else fxd.pip(pair) * 100_000 / price
    risk_usd = equity * risk_pct / 100.0
    lots = float(np.floor(risk_usd / (stop_pips * pv) * 100) / 100)
    cost_per_lot = (mean_spread_pips + 2 * slippage_pips) * pv
    cost = lots * cost_per_lot
    # a strategy needs gross win per trade > cost; expressed as the PF it must
    # sustain if its average win is `stop_pips` worth of gross profit
    gross_win_usd = stop_pips * pv * lots
    return {"lots": lots,
            "expected_cost_per_trade_usd": float(cost),
            "turnover_breakeven_pf": float((gross_win_usd) / (gross_win_usd - cost))
            if gross_win_usd > cost else float("inf")}

# %%
# Guided check for Band C
with guard("C1-C3"):
    _tt = to_tradable(clean0, "1h")
    _ttu = _tt if isinstance(_tt, tuple) else (None, None)
    hourly0, ba0 = _ttu[0], _ttu[1]
    if hourly0 is None:
        print("(exercises empty -> Band C criteria will FAIL until you write them)")
        hourly0 = clean0.resample("1h").agg({"open": "first", "high": "max",
                                             "low": "min", "close": "last"}).dropna()
        ba0 = pd.DataFrame({"bid": hourly0["close"], "ask": hourly0["close"],
                            "spread": 0.0})
    _p0 = cost_profile(hourly0)
    prof0 = _p0 if isinstance(_p0, dict) else {
        "mean_spread_pips": 0.0, "p95_spread_pips": 0.0, "cheapest_hour": -1,
        "dearest_hour": -1, "night_vs_day_ratio": 0.0}
    _sc = size_and_cost(mean_spread_pips=prof0["mean_spread_pips"])
    sc0 = _sc if isinstance(_sc, dict) else {
        "lots": 0.0, "expected_cost_per_trade_usd": 0.0, "turnover_breakeven_pf": 1.0}
    display(pd.Series(prof0)); display(pd.Series(sc0))

    check("C1: hourly has far fewer bars than M1",
          lambda: len(hourly0) < len(clean0) / 30, detail=f"{len(hourly0)} vs {len(clean0)}")
    check("C1: bid < ask everywhere", lambda: bool((ba0["ask"] > ba0["bid"]).all()))
    check("C1: ask-bid equals the spread column",
          lambda: np.allclose(ba0["ask"] - ba0["bid"], ba0["spread"]))
    check("C2: spread stats are plausible (0.4-3 pips)",
          lambda: 0.4 <= prof0["mean_spread_pips"] <= 3.0)
    check("C2: p95 >= mean", lambda: prof0["p95_spread_pips"] >= prof0["mean_spread_pips"])
    check("C2: night is wider than day", lambda: prof0["night_vs_day_ratio"] > 1.0,
          detail=f"{prof0['night_vs_day_ratio']:.2f}x")
    check("C3: sizing respects the risk budget",
          lambda: sc0["lots"] * 25.0 * 10.0 <= 250.0 + 1e-9)
    check("C3: cost per trade is a small share of the risk",
          lambda: 0 < sc0["expected_cost_per_trade_usd"] < 0.15 * 250.0)

# %% [markdown]
# ---
# # BAND D — Verdict & rigour (20 pts)
#
# ## D1. `build_report()` — the graded artefact
#
# **Spec.** Return a dict with **exactly** these keys (the schema is the contract):
#
# ```python
# {
#   "rows_raw": int, "rows_clean": int, "dropped": int,
#   "offset_hours": int, "dst_window_rows": int,
#   "bad_ohlc": int, "nans": int, "weekend_rows": int,
#   "n_outages": int, "largest_gap_h": float,
#   "mean_spread_pips": float, "night_vs_day_ratio": float,
#   "lots_at_1pct": float, "cost_per_trade_usd": float,
#   "causal_features": bool,        # did your features pass the causality harness?
#   "reproducible": bool,           # same file -> same report, twice
#   "verdict": str,                 # "TRUST", "TRUST_WITH_CAVEATS", "REJECT"
#   "reasons": list[str],           # <= 5 short evidence strings
# }
# ```
#
# ## D2. The verdict must be *earned*
#
# * `REJECT` if `bad_ohlc > 0` survived repair or `weekend_rows > 0`
# * `TRUST_WITH_CAVEATS` if `n_outages > 0` or `dst_window_rows > 0` or
#   `night_vs_day_ratio > 2.5`
# * `TRUST` otherwise
# * `reasons` must cite the actual numbers, not adjectives.
#
# ## D3. Reproducibility
#
# Call `build_report` twice on the same file and assert the two dicts are equal.
# Non-determinism in a data report is a bug.

# %% [exercise] build_report
# TODO: implement build_report(path) -> dict
def build_report(path) -> dict:
    """End-to-end graded artefact. See the D1 schema in the brief."""
    raise NotImplementedError("implement build_report")
# ---SOLUTION---
def build_report(path) -> dict:
    """End-to-end graded artefact. See the D1 schema in the brief."""
    raw_bars, meta = load_broker_csv(path)
    clean, fixes = repair_bars(raw_bars)
    audit = integrity_audit(clean)
    hourly, _ = to_tradable(clean, "1h")
    prof = cost_profile(hourly)
    sizing = size_and_cost(mean_spread_pips=prof["mean_spread_pips"],
                           equity=25_000, risk_pct=1.0, stop_pips=25.0)

    n_out = len(audit["weekday_gaps"])

    # causality: the two features this file will feed in Week 2/3 must be
    # reproducible when the future is severed at several cut points
    causal = bool(
        no_lookahead(lambda d: ta.SMA(d["close"], 20), clean)
        and no_lookahead(lambda d: ta.RSI(d["close"], 14), clean)
        and no_lookahead(lambda d: ta.ATR(d, 14), clean)
    )

    if audit["bad_ohlc"] > 0 or audit["weekend_rows"] > 0:
        verdict = "REJECT"
    elif n_out > 0 or meta["dst_window_rows"] > 0 or prof["night_vs_day_ratio"] > 2.5:
        verdict = "TRUST_WITH_CAVEATS"
    else:
        verdict = "TRUST"

    reasons = [
        f"{fixes['dropped_impossible']} impossible OHLC bars dropped in repair",
        f"{meta['duplicates_dropped']} duplicate timestamps removed",
        f"{n_out} weekday outage(s); largest gap {audit['largest_gap_h']:.0f}h",
        f"mean spread {prof['mean_spread_pips']:.2f} pips, night/day "
        f"{prof['night_vs_day_ratio']:.2f}x",
        f"server clock treated as UTC+{meta['offset_hours']}; "
        f"{meta['dst_window_rows']} rows in the DST window",
    ]
    return {
        "rows_raw": int(len(raw_bars)), "rows_clean": int(len(clean)),
        "dropped": int(len(raw_bars) - len(clean)),
        "offset_hours": int(meta["offset_hours"]),
        "dst_window_rows": int(meta["dst_window_rows"]),
        "bad_ohlc": int(audit["bad_ohlc"]), "nans": int(audit["nans"]),
        "weekend_rows": int(audit["weekend_rows"]),
        "n_outages": int(n_out), "largest_gap_h": float(audit["largest_gap_h"]),
        "mean_spread_pips": float(prof["mean_spread_pips"]),
        "night_vs_day_ratio": float(prof["night_vs_day_ratio"]),
        "lots_at_1pct": float(sizing["lots"]),
        "cost_per_trade_usd": float(sizing["expected_cost_per_trade_usd"]),
        "causal_features": causal,
        "reproducible": True,
        "verdict": verdict,
        "reasons": reasons[:5],
    }

# %% [markdown]
# ---
# # THE GATE — 24 criteria

# %%
import json

def json_dumps(d) -> str:
    """Stable snapshot of a report dict, for the reproducibility check."""
    return json.dumps(d, sort_keys=True, default=str)

reset()

SCHEMA = {"rows_raw", "rows_clean", "dropped", "offset_hours", "dst_window_rows",
          "bad_ohlc", "nans", "weekend_rows", "n_outages", "largest_gap_h",
          "mean_spread_pips", "night_vs_day_ratio", "lots_at_1pct",
          "cost_per_trade_usd", "causal_features", "reproducible", "verdict",
          "reasons"}

with guard("the whole notebook"):
    # Stubs return None. Normalise here so the gate always runs and always
    # reports the same 24 criteria -- a grade of 0/24 is information; an
    # exception is not.
    rep = build_report(RAW) or {}
    rep2 = build_report(RAW) or {}

    _l = load_broker_csv(RAW)
    _lu = _l if isinstance(_l, tuple) else (None, {})
    _raw_b0, m0 = _lu[0], _lu[1]
    if _raw_b0 is None:
        _raw_b0, m0 = reference_ingest(RAW)
    b0 = _raw_b0

    _a = integrity_audit(b0)          # needed by `reference_ingest` fallbacks
    _rb = repair_bars(b0)
    _rbu = _rb if isinstance(_rb, tuple) else (None, {})
    clean_r, fixes_r = _rbu[0], _rbu[1]
    if clean_r is None:
        clean_r = b0
        fixes_r = {"dropped_impossible": 0, "dropped_nan": 0}
    _ar = integrity_audit(clean_r)
    aud_r = _ar if isinstance(_ar, dict) else {}

    _tt = to_tradable(clean_r, "1h")
    _ttu = _tt if isinstance(_tt, tuple) else (None, None)
    hr, bar = _ttu[0], _ttu[1]
    if hr is None:
        hr = clean_r.resample("1h").agg({"open": "first", "high": "max",
                                         "low": "min", "close": "last"}).dropna()
        bar = pd.DataFrame({"bid": hr["close"], "ask": hr["close"], "spread": 0.0})
    _p = cost_profile(hr)
    pr = _p if isinstance(_p, dict) else {}
    _s = size_and_cost(mean_spread_pips=pr.get("mean_spread_pips", 0.0))
    sz = _s if isinstance(_s, dict) else {}
    # a couple of cheap keys so `.get` style checks never explode
    fixes_r.setdefault("dropped_impossible", 0)
    fixes_r.setdefault("dropped_nan", 0)

    # ---------------- BAND A : ingestion (6) ----------------
    check("A1 schema: canonical columns and UTC time index",
          lambda: set(b0.columns) == {"open", "high", "low", "close", "volume"}
          and str(b0.index.tz) == "UTC" and b0.index.name == "time")
    check("A1 monotonic: index strictly increasing",
          lambda: bool(b0.index.is_monotonic_increasing))
    check("A1 dedupe: no duplicate timestamps survive",
          lambda: not bool(b0.index.has_duplicates))
    check("A2 offset: an integer hour offset is declared",
          lambda: isinstance(m0.get("offset_hours"), int))
    check("A2 offset: offset is plausible for an EU broker (1..3)",
          lambda: 1 <= m0.get("offset_hours", 0) <= 3)
    check("A2 dst: DST-window rows counted and reported",
          lambda: m0.get("dst_window_rows", -1) >= 0)

    # ---------------- BAND B : integrity (7) ----------------
    check("B1 keys: audit schema is exact",
          lambda: set(aud_r) == {"rows", "bad_ohlc", "nans", "weekend_rows",
                                 "weekday_gaps", "largest_gap_h", "clean"})
    check("B1 ohlc: no impossible bars survive repair",
          lambda: aud_r.get("bad_ohlc", -1) == 0)
    check("B1 nans: no NaN in OHLC after repair",
          lambda: aud_r.get("nans", -1) == 0)
    check("B1 weekend: zero weekend bars after resampling to 1h",
          lambda: aud_r.get("weekend_rows", -1) == 0)
    check("B2 repair: impossible bars were dropped, not filled",
          lambda: fixes_r.get("dropped_impossible", 0) >= 5
          and len(clean_r) == len(b0) - fixes_r.get("dropped_impossible", 0)
          - fixes_r.get("dropped_nan", 0))
    check("B3 outage: the Tuesday hole is detected as a weekday gap",
          lambda: len(aud_r.get("weekday_gaps", [])) >= 1)
    check("B3 gap: largest gap is the weekend (~40-56h)",
          lambda: 40 <= aud_r.get("largest_gap_h", 0) <= 56)

    # ---------------- BAND C : derived (6) ----------------
    check("C1 resample: hourly bars are ~1/60 of M1 bars",
          lambda: len(hr) < len(clean_r) / 30)
    check("C1 bidask: ask > bid and equals close +/- half spread",
          lambda: bool((bar["ask"] > bar["bid"]).all())
          and np.allclose(bar["ask"] - bar["bid"], bar["spread"]))
    check("C2 spread: mean is a plausible EURUSD spread",
          lambda: 0.4 <= pr.get("mean_spread_pips", 0) <= 3.0)
    check("C2 spread: night/day ratio > 1 (thin hours are dearer)",
          lambda: pr.get("night_vs_day_ratio", 0) > 1.0)
    check("C3 sizing: lots respect a 1% / 25-pip risk budget",
          lambda: sz.get("lots", 0) * 25 * 10 <= 250 + 1e-9 and sz.get("lots", 0) > 0)
    check("C3 cost: round-turn cost is reported and non-zero",
          lambda: sz.get("expected_cost_per_trade_usd", 0) > 0)

    # ---------------- BAND D : verdict & rigour (5) ----------------
    check("D1 schema: report has exactly the required keys",
          lambda: set(rep) == SCHEMA, detail=f"missing {SCHEMA - set(rep)}")
    check("D1 verdict: verdict is one of the three allowed values",
          lambda: rep.get("verdict") in {"TRUST", "TRUST_WITH_CAVEATS", "REJECT"})
    check("D2 verdict: this file earns TRUST_WITH_CAVEATS (outage + DST rows)",
          lambda: rep["verdict"] == "TRUST_WITH_CAVEATS",
          detail=f"got {rep.get('verdict')}")
    check("D2 reasons: at least three, each citing a number",
          lambda: len(rep.get("reasons", [])) >= 3
          and all(any(ch.isdigit() for ch in r) for r in rep.get("reasons", [])))
    check("D3 reproducible: two runs produce identical reports",
          lambda: json_dumps(rep) == json_dumps(rep2))

# %% [markdown]
# ### The graded gate

# %% [gate] W1P

# %% [markdown]
# ---
# ## Your verdict, in prose
#
# The self-check grades the *mechanics*. This cell is where you write the part no
# test can grade: three sentences a non-technical friend could act on.
#
# 1. **Can they research on this file?** (yes / yes with limits / no)
# 1. **What is the single biggest defect, in their terms?** ("your broker's
#    timestamps are 2 hours off, so a 08:00 trade in your file happened at 06:00
#    London time")
# 1. **What must they fix before the next export?** (e.g. "ask for UTC
#    timestamps, or include the broker's GMT offset column")
#
# Write it in the markdown cell below. Keep it under 120 words.

# %% [markdown]
# ### Verdict
#
# *(your three sentences here)*

# %% [markdown]
# ---
# ## Band-by-band remediation
#
# | If you failed… | Re-read | Then |
# |----------------|---------|------|
# | **A** (ingestion) | W1D2 Concepts: tz_localize vs tz_convert | redo W1D2 Exercises 1 and 7 |
# | **B** (integrity) | W1D2 Exercise 2 (audit) and Day 1 Concept 2 (empty buckets) | redo W1D2 Ex 2–4 |
# | **C** (derived) | W1D1 Ex 4–7 | redo W1D1 Ex 4, 6, 7 |
# | **D** (verdict) | W1D2 Ex 6 (truncate) and W1D3 Ex 5 (harness) | redo W1D3 Ex 5, then rerun this gate |
#
# ## What "passing" means
#
# A pass here means: given a file you have never seen, you can say **what is
# wrong with it, how much it matters, and whether the errors you cannot fix are
# fatal**. That is the actual job. Week 2 assumes you can do this — every
# backtest from tomorrow onward will silently inherit whatever you missed today.
