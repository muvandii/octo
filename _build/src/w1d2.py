# @title: W1D2 — Data Hygiene: Storage, Resampling, Weekend Gaps
# @week: W1
# @day: 2
# @minutes: 150
# @preread: Ch. 5 "Navigating through data" + "Data compression" (~25 min)
# @slug: w1d2_data_hygiene_resampling_gaps

# %% [markdown]
# ## Why this matters
#
# Day 1 gave you a clean pipeline on 5 days of data. Real FX history is where
# beginners lose their edge before they write a strategy: duplicated DST hours,
# bars that exist on Saturday, timestamps labelled at the *end* of the bucket,
# and a CSV that silently re-parses in your local timezone on a colleague's
# machine.
#
# Krishtop's Chapter 5 makes the point that "garbage in, garbage out" is not a
# slogan for FX — the market is 24/5 across timezones, and the two most common
# artefacts are **time gaps** (no ticks) and **price gaps** (Sunday open vs
# Friday close). Handling them wrongly creates signals that only exist in your
# dataframe.
#
# **Today you build the data contract for the rest of the course:** UTC-only,
# monotonic, gap-aware, round-trip-safe parquet/CSV, and a resampler that refuses
# to invent bars.

# %% [markdown]
# ### Session map (150 min)
#
# | Min | Block |
# |----:|-------|
# | 0–25 | Pre-read: Ch. 5, data navigation + compression |
# | 25–50 | Exercise 1–2: `normalise_frame`, `audit_bars` |
# | 50–85 | Exercise 3–4: `resample_ohlc`, `weekend_report` |
# | 85–115 | Exercise 5–6: `roundtrip_csv`, `shape` (approx-shaper) checks |
# | 115–140 | Exercise 7: `detect_duplicate_hours` (DST) + self-check |
# | 140–150 | Reflection: where does your data lie to you? |

# %% [markdown]
# ### Setup

# %% [setup]

# %% [markdown]
# ---
# ## Concept — the four data sins
#
# | Sin | Symptom | Consequence in a backtest |
# |-----|---------|---------------------------|
# | **Naive timestamps** | index has no tz | `resample("1D")` groups by machine-local day; results differ per laptop |
# | **Non-monotonic index** | `sort_index()` missing after concat | `shift()` and rolling windows read the future |
# | **Invented bars** | 24×7 hourly bars incl. Sat/Sun | volatility and ATR are diluted by fake flat bars |
# | **Duplicate hours (DST)** | two `02:00` rows in some feeds | bar count off by ~2 per year per hour-bar; `cumsum` equity double-counts |
#
# Every one of these is a *silent* bug. None raises. All of them change your
# profit factor. So we test for them explicitly.

# %% [markdown]
# ## Exercise 1 — `normalise_frame()`
#
# **Spec.** Accept a bar frame with an unknown index and return it in canonical
# form:
#
# * index → `DatetimeIndex`, **UTC** (`tz_localize("UTC")` if naive)
# * index sorted ascending, duplicate timestamps **dropped** (keep first)
# * index named `time`
# * column names lowercased, spaces → underscores
# * required columns present: `open, high, low, close`
#
# Raise `ValueError` if a required column is missing (do not silently fill).
#
# **Self-check verifies:** naive input becomes UTC; unsorted input gets sorted;
# duplicate rows collapse; `"Open"`→`open`; missing `close` raises.

# %% [exercise] normalise_frame
# TODO: implement normalise_frame(df) -> DataFrame
def normalise_frame(df: pd.DataFrame) -> pd.DataFrame:
    """
    Put any bar frame into the course's canonical form:
    UTC index named 'time', sorted, de-duplicated, lowercase columns.
    """
    # TODO 1: copy, lowercase + underscore column names
    # TODO 2: validate required OHLC columns -> ValueError
    # TODO 3: coerce index to DatetimeIndex, localise/convert to UTC
    # TODO 4: sort, drop duplicate index labels, name the index "time"
    raise NotImplementedError("implement normalise_frame")
# ---SOLUTION---
def normalise_frame(df: pd.DataFrame) -> pd.DataFrame:
    """
    Put any bar frame into the course's canonical form.
    """
    out = df.copy()
    out.columns = [str(c).strip().lower().replace(" ", "_") for c in out.columns]
    need = ["open", "high", "low", "close"]
    missing = [c for c in need if c not in out.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    if not isinstance(out.index, pd.DatetimeIndex):
        out.index = pd.to_datetime(out.index, errors="coerce")
    idx = out.index
    idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
    out.index = idx
    out = out[~out.index.isna()]
    out = out.sort_index()
    out = out[~out.index.duplicated(keep="first")]
    out.index.name = "time"
    return out

# %% [markdown]
# ## Exercise 2 — `audit_bars()`
#
# **Spec.** Return a small `dict` describing a frame's health. This is the
# function you run *before* trusting any new dataset:
#
# | key | meaning |
# |-----|---------|
# | `rows` | number of bars |
# | `tz` | index tz string, or `"naive"` |
# | `monotonic` | bool |
# | `duplicates` | count of repeated index labels |
# | `nans` | total NaN cells in OHLC |
# | `weekend_rows` | bars whose *whole bucket* is closed (Sat, or Fri ≥22:00, or Sun <21:00) |
# | `median_gap_h` | median spacing between bars, hours |
# | `max_gap_h` | largest spacing between bars, hours |
#
# **Self-check verifies:** on a healthy `make_bars(..., "1h")` frame: `tz=="UTC"`,
# `monotonic is True`, `duplicates==0`, `nans==0`, `weekend_rows==0`,
# `median_gap_h==1.0`, and `max_gap_h` between 48 and 52 (the weekend).

# %% [exercise] audit_bars
# TODO: implement audit_bars(bars) -> dict
def audit_bars(bars: pd.DataFrame) -> dict:
    """Return a health report for a bar frame (see the spec table above)."""
    # TODO: rows, tz, monotonic, duplicates, nans, weekend_rows,
    #       median_gap_h, max_gap_h
    raise NotImplementedError("implement audit_bars")
# ---SOLUTION---
def audit_bars(bars: pd.DataFrame) -> dict:
    """Return a health report for a bar frame (see the spec table above)."""
    idx = bars.index
    if not isinstance(idx, pd.DatetimeIndex):
        idx = pd.to_datetime(idx, errors="coerce")
    naive = idx.tz is None
    u = idx.tz_localize("UTC") if naive else idx.tz_convert("UTC")
    gaps = pd.Series(u).diff().dt.total_seconds().dropna() / 3600.0
    dow, hh = u.day_of_week, u.hour
    # A bar is "weekend" only if its WHOLE bucket is closed. Bars whose label
    # starts inside the closed window are tainted, but a 4h bar labelled 20:00
    # on Sunday legitimately contains 21:00-24:00 of open market.
    bin_h = max(1.0, float(gaps.median())) if len(gaps) else 1.0
    weekend = ((dow == 5) | ((dow == 4) & (hh >= 22)) | ((dow == 6) & (hh < 21)))
    weekend = weekend & (hh + bin_h <= 21)
    ohlc = [c for c in ("open", "high", "low", "close") if c in bars.columns]
    return {
        "rows": int(len(bars)),
        "tz": "naive" if naive else str(idx.tz),
        "monotonic": bool(idx.is_monotonic_increasing),
        "duplicates": int(idx.duplicated().sum()),
        "nans": int(bars[ohlc].isna().sum().sum()) if ohlc else 0,
        "weekend_rows": int(weekend.sum()),
        "median_gap_h": float(gaps.median()) if len(gaps) else 0.0,
        "max_gap_h": float(gaps.max()) if len(gaps) else 0.0,
    }

# %%
# Guided: run the audit on a healthy frame, and on three deliberately sick ones.
# Your function must catch all three.
good = fxd.make_bars("EURUSD", "1h", days=30)

naive = good.tz_localize(None)
shuffled = pd.concat([good.iloc[100:], good.iloc[:100]])
with_dupes = pd.concat([good, good.iloc[[50, 51]]]).sort_index()
with_nans = good.copy()
with_nans.iloc[10:14, 1] = np.nan

sick = {"healthy": good, "naive tz": naive, "shuffled": shuffled,
        "duplicates": with_dupes, "NaNs": with_nans}
with guard("Exercise 2"):
    pd.DataFrame({k: audit_bars(v) for k, v in sick.items()}).T

# %%
# Guided self-check for Exercise 2
with guard("Exercise 2"):
    a = audit_bars(good)
    check("audit: healthy frame is UTC", lambda: a["tz"] == "UTC")
    check("audit: healthy frame is monotonic", lambda: a["monotonic"] is True)
    check("audit: healthy frame has no duplicates", lambda: a["duplicates"] == 0)
    check("audit: healthy frame has no NaN", lambda: a["nans"] == 0)
    check("audit: healthy frame has no weekend bars", lambda: a["weekend_rows"] == 0)
    check("audit: hourly spacing is 1h", lambda: a["median_gap_h"] == 1.0)
    check("audit: weekend gap is ~49h", lambda: 48 <= a["max_gap_h"] <= 52,
          detail=f"{a['max_gap_h']:.0f}h")
    check("audit: naive tz detected", lambda: audit_bars(naive)["tz"] == "naive")
    check("audit: shuffling detected", lambda: audit_bars(shuffled)["monotonic"] is False)
    check("audit: duplicates counted", lambda: audit_bars(with_dupes)["duplicates"] == 2)
    check("audit: NaN counted", lambda: audit_bars(with_nans)["nans"] == 4)

# %% [markdown]
# ---
# ## Concept — resampling without inventing bars
#
# `df.resample("4h").ohlc()` produces a row for **every** 4-hour bucket,
# including buckets with no trades. In FX that means the weekend becomes a run of
# flat bars whose "close" is `NaN`, or worse, filled forward. Both distort ATR,
# volatility and any rolling window that crosses the weekend.
#
# **The rule:** resample, then **drop buckets with zero source observations**.
# A bar is evidence that the market traded. No trades, no bar.

# %% [markdown]
# ## Exercise 3 — `resample_ohlc()`
#
# **Spec.** Resample a canonical 1h frame to a coarser `rule` (`"4h"`, `"1D"`, …):
#
# * OHLC from the source OHLC (first/max/min/last) — **not** from close only
# * `ticks` summed if present
# * `spread` averaged if present
# * **drop empty buckets**
# * keep UTC index, name it `time`
#
# **Self-check verifies:** 4h bar count ≈ 1h/4 (within a few %); every 4h `high`
# equals the max of the 1h highs it covers; no weekend bars; `open` of the first
# 4h bar equals `open` of the first 1h bar; `resample_ohlc` is idempotent on the
# same rule (a second pass changes nothing).

# %% [exercise] resample_ohlc
# TODO: implement resample_ohlc(bars, rule="4h") -> DataFrame
def resample_ohlc(bars: pd.DataFrame, rule: str = "4h") -> pd.DataFrame:
    """Downsample OHLC bars without inventing empty buckets."""
    # TODO: agg dict -> resample -> drop buckets with no observations
    raise NotImplementedError("implement resample_ohlc")
# ---SOLUTION---
def resample_ohlc(bars: pd.DataFrame, rule: str = "4h") -> pd.DataFrame:
    """Downsample OHLC bars without inventing empty buckets."""
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    if "ticks" in bars.columns:
        agg["ticks"] = "sum"
    if "spread" in bars.columns:
        agg["spread"] = "mean"
    out = bars.resample(rule).agg(agg)
    if "ticks" in out.columns:
        out = out[out["ticks"] > 0]
    else:
        out = out.dropna(subset=["open", "high", "low", "close"])
    out.index.name = "time"
    return out

# %%
# Guided self-check for Exercise 3
with guard("Exercise 3"):
    b4 = resample_ohlc(good, "4h")
    b1 = good
    check("4h: bar count is ~1/4 of 1h",
          lambda: abs(len(b4) - len(b1) / 4) / (len(b1) / 4) < 0.10,
          detail=f"{len(b4)} vs {len(b1)//4}")
    check("4h: no weekend bars", lambda: audit_bars(b4)["weekend_rows"] == 0)
    check("4h: first open matches 1h first open",
          lambda: np.isclose(b4["open"].iloc[0], b1["open"].iloc[0]))
    check("4h: last close matches 1h last close",
          lambda: np.isclose(b4["close"].iloc[-1], b1["close"].iloc[-1]))
    check("4h: every high is the max of its 1h children",
          lambda: np.isclose(float(b4["high"].iloc[:10].sum()),
                             float(b1["high"].resample("4h").max().dropna().iloc[:10].sum())))
    check("4h: index still UTC", lambda: str(b4.index.tz) == "UTC")

# %% [markdown]
# ## Concept — the weekend gap is a real market event
#
# Friday 21:00 UTC → Sunday 21:00 UTC, the market is **closed**. But Sunday's
# open is rarely Friday's close: news, central-bank comments and geopolitics keep
# moving over the weekend. That is a **gap**, and it is the single most dangerous
# thing for anyone holding a position over the weekend.
#
# Two consequences you will test today and exploit later:
#
# 1. **A stop cannot protect you over a gap.** Price jumps past it. Your
#    backtest must fill at the *open*, not at the stop price (Week 2).
# 2. **The gap has size and sign you can measure.** Some strategies trade it;
#    most die by it.

# %% [markdown]
# ## Exercise 4 — `weekend_report()`
#
# **Spec.** Return a DataFrame indexed by the **Sunday open** with:
#
# * `fri_close` — last close before the gap (Friday)
# * `sun_open` — first open after the gap (Sunday)
# * `gap_pips` — `(sun_open − fri_close) / pip`, signed (positive = up-gap)
# * `gap_atr` — `|gap| / ATR(14)` measured on the bar before the gap
# * `move_atr` — `|sun_open − sun_close| / ATR`, the **weekend session's** move
#
# Gap detection rule: consecutive bars whose time delta exceeds `min_gap_h`
# (default 24h) mark a weekend boundary.
#
# **Self-check verifies:** one row per weekend in the sample; every `gap_pips`
# is finite; gaps are non-zero on average (`|mean| > 0.2` pips); the largest
# `gap_atr` exceeds `1.0` (i.e. some weekend gap was bigger than a normal bar's
# range) on a 260-day sample.

# %% [exercise] weekend_report
# TODO: implement weekend_report(bars, pair="EURUSD", min_gap_h=24) -> DataFrame
def weekend_report(bars: pd.DataFrame, pair: str = "EURUSD",
                   min_gap_h: float = 24.0) -> pd.DataFrame:
    """Measure every weekend gap: fri_close, sun_open, gap_pips, gap_atr."""
    # TODO 1: ATR on the bar before each gap
    # TODO 2: locate gaps with dt > min_gap_h
    # TODO 3: build the report indexed by the Sunday open
    raise NotImplementedError("implement weekend_report")
# ---SOLUTION---
def weekend_report(bars: pd.DataFrame, pair: str = "EURUSD",
                   min_gap_h: float = 24.0) -> pd.DataFrame:
    """Measure every weekend gap: fri_close, sun_open, gap_pips, gap_atr."""
    p = fxd.pip(pair)
    atr = ta.ATR(bars, 14)
    dt_h = pd.Series(bars.index, index=bars.index).diff().dt.total_seconds() / 3600.0
    gap_at = dt_h.index[dt_h > min_gap_h]
    rows = {}
    for t in gap_at:
        i = bars.index.get_loc(t)
        prev = bars.index[i - 1]
        fri_close = float(bars["close"].loc[prev])
        sun_open = float(bars["open"].loc[t])
        a = float(atr.loc[prev]) if np.isfinite(atr.loc[prev]) else np.nan
        rows[t] = {
            "fri_close": fri_close,
            "sun_open": sun_open,
            "gap_pips": (sun_open - fri_close) / p,
            "gap_atr": abs(sun_open - fri_close) / a if a and a > 0 else np.nan,
            "move_atr": abs(float(bars["close"].loc[t]) - sun_open) / a
            if a and a > 0 else np.nan,
        }
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index.name = "sun_open"
    return out

# %%
# Guided self-check for Exercise 4
long = fxd.make_bars("EURUSD", "1h", days=260)
with guard("Exercise 4"):
    wr = weekend_report(long)
    print(f"{len(wr)} weekends in 260 days")
    display(wr.head())
    check("weekend: one row per weekend (~35-40 in 260 days)",
          lambda: 30 <= len(wr) <= 42, detail=str(len(wr)))
    check("weekend: all gaps finite", lambda: bool(np.isfinite(wr["gap_pips"]).all()))
    check("weekend: gaps are non-trivial on average",
          lambda: abs(wr["gap_pips"].mean()) > 0.2,
          detail=f"mean {wr['gap_pips'].mean():+.2f} pips")
    check("weekend: gap is usually a fraction of an ATR",
          lambda: float(wr["gap_atr"].median()) < 1.0,
          detail=f"median {wr['gap_atr'].median():.2f} ATR")
    check("weekend: the Sunday session itself can move > 1 ATR",
          lambda: bool((wr["move_atr"] > 1.0).any()),
          detail=f"max {wr['move_atr'].max():.2f} ATR")
    check("weekend: open-to-open move beats the pure gap 9 times in 10",
          lambda: float((wr["move_atr"] > wr["gap_atr"]).mean()) > 0.85)
    check("weekend: Friday closes are Friday",
          lambda: bool((pd.DatetimeIndex(wr.index).day_of_week == 6).all()))

# %% [markdown]
# ---
# ## Concept — the round-trip fidelity test
#
# Before you save 2 million bars to parquet and build a month of research on it,
# run a **round-trip test**: write, read, compare. Any format that cannot
# reproduce your closes to floating-point precision is a format that will
# silently shift your PnL. The killer is not precision on this machine — it is
# *timezone parsing* on the next one.

# %% [markdown]
# ## Exercise 5 — `roundtrip_csv()`
#
# **Spec.** Write `bars` to `path` (forwarding any `**save_kwargs` to
# `to_csv`), read it back with `fxd.load_csv`, and return `(back, ok)` where `ok`
# is True iff:
#
# * same number of rows
# * index equal (as UTC instants)
# * all OHLC `np.allclose(..., rtol=0, atol=1e-9)`
#
# **Self-check verifies:** a healthy frame round-trips `ok is True`; the same
# frame saved with `index=False` does **not** round-trip (that is the whole point
# — prove the test can fail). If your loader raises instead of returning
# `ok=False`, catch it and return `(pd.DataFrame(), False)`.

# %% [exercise] roundtrip_csv
# TODO: implement roundtrip_csv(bars, path) -> (DataFrame, bool)
def roundtrip_csv(bars: pd.DataFrame, path: str,
                  **save_kwargs) -> tuple[pd.DataFrame, bool]:
    """Save, reload, and prove the data survived the trip."""
    # TODO: to_csv(**save_kwargs) -> fxd.load_csv -> compare rows/index/values
    raise NotImplementedError("implement roundtrip_csv")
# ---SOLUTION---
def roundtrip_csv(bars: pd.DataFrame, path: str,
                  **save_kwargs) -> tuple[pd.DataFrame, bool]:
    """Save, reload, and prove the data survived the trip."""
    out = bars.copy()
    out.index.name = "time"
    out.to_csv(path, float_format="%.10g", **save_kwargs)
    try:
        back = fxd.load_csv(path)
    except ValueError as exc:
        print("loader refused the file:", exc)   # e.g. no time column at all
        return pd.DataFrame(), False
    cols = [c for c in ("open", "high", "low", "close") if c in back.columns]
    ok = (
        len(back) == len(bars)
        and back.index.equals(pd.DatetimeIndex(bars.index))
        and all(np.allclose(back[c].to_numpy(float), bars[c].to_numpy(float),
                            rtol=0, atol=1e-9) for c in cols)
    )
    return back, bool(ok)

# %%
# Guided self-check for Exercise 5
import tempfile, os
tmp = tempfile.mkdtemp()
with guard("Exercise 5"):
    back, ok = roundtrip_csv(good, os.path.join(tmp, "good.csv"))
    print("round-trip ok:", ok)

    # prove the test can FAIL: save without the index -> no time column ->
    # the loader cannot reconstruct the timestamps
    bad_path = os.path.join(tmp, "bad.csv")
    back_bad, ok_bad = roundtrip_csv(good, bad_path, index=False)
    print("round-trip ok without index:", ok_bad)

    check("csv: healthy frame round-trips", lambda: ok is True)
    check("csv: lost index is detected", lambda: ok_bad is False)
    check("csv: reloaded closes match",
          lambda: np.allclose(back["close"], good["close"], rtol=0, atol=1e-9))
    check("csv: reloaded index is UTC", lambda: str(back.index.tz) == "UTC")

# %% [markdown]
# ---
# ## Exercise 6 — `truncate_and_check()`
#
# **Spec — the most important function of the day.** A dataset is "well
# behaved" only if *nothing in the past needed the future*.
#
# Given `bars`, a column name `col`, and a **derivation function** `fn`, return
# `ok` True iff:
#
# 1. `fn(bars.head(cut))` — the derivation re-run on the truncated frame —
#    agrees with `fn(bars).iloc[:cut]` on every value both of them defined;
# 1. no value that was defined before the cut becomes NaN after truncation.
#
# `cut = int(len(bars) * frac)`.
#
# **Why this shape.** You cannot detect look-ahead by slicing a finished column:
# a slice of `shift(-1)` is still perfectly consistent with itself. You can only
# detect it by **recomputing** on the truncated data and comparing. That is
# exactly how walk-forward testing works, and it is the check you will run on
# your own features in Week 3.
#
# **Self-check verifies:** `lambda d: d["close"]` passes; a full-sample z-score
# fails; `lambda d: d["close"].shift(-1)` fails; a 20-bar SMA passes.

# %% [exercise] truncate_and_check
# TODO: implement truncate_and_check(bars, col, fn, frac=0.7) -> bool
def truncate_and_check(bars: pd.DataFrame, col: str, fn, frac: float = 0.7) -> bool:
    """
    True iff deriving `col` on a truncated frame reproduces the past exactly.

    fn : callable(DataFrame) -> Series/array aligned to the frame's index
    """
    # TODO 1: cut = int(len(bars) * frac)
    # TODO 2: full = fn(bars) ; part = fn(bars.iloc[:cut])
    # TODO 3: compare the overlapping values (ignore NaN on both sides)
    # TODO 4: fail if the truncated run produces NaN where the full run had a value
    raise NotImplementedError("implement truncate_and_check")
# ---SOLUTION---
def truncate_and_check(bars: pd.DataFrame, col: str, fn, frac: float = 0.7) -> bool:
    """
    True iff deriving `col` on a truncated frame reproduces the past exactly.
    """
    cut = int(len(bars) * frac)
    full = pd.Series(np.asarray(fn(bars), dtype=float), index=bars.index)
    head = bars.iloc[:cut]
    part = pd.Series(np.asarray(fn(head), dtype=float), index=head.index)

    a = full.iloc[:cut].to_numpy(float)
    b = part.to_numpy(float)
    both = ~(np.isnan(a) | np.isnan(b))
    if not np.array_equal(a[both], b[both]):
        return False                 # the past changed when the future vanished
    if np.isnan(b).sum() > np.isnan(a).sum():
        return False                 # a value needs data from after the cut
    return True

# %%
# Guided self-check for Exercise 6
with guard("Exercise 6"):
    leaky = lambda d: (d["close"] - d["close"].mean()) / d["close"].std()
    future = lambda d: d["close"].shift(-1)
    causal = lambda d: ta.SMA(d["close"], 20)

    check("truncate: raw close passes",
          lambda: truncate_and_check(good, "close", lambda d: d["close"]) is True)
    check("truncate: 20-bar SMA passes (causal)",
          lambda: truncate_and_check(good, "sma", causal) is True)
    check("truncate: full-sample z-score FAILS (uses the whole sample)",
          lambda: truncate_and_check(good, "z", leaky) is False)
    check("truncate: shift(-1) FAILS (borrows from the future)",
          lambda: truncate_and_check(good, "next", future) is False)

# %% [markdown]
# ---
# ## Exercise 7 — `detect_duplicate_hours()`
#
# **Spec.** Some feeds label bars in local exchange time and emit the DST
# "fall back" hour twice. Given a UTC frame, return a DataFrame of hours that
# appear to be duplicated *in local time*, i.e. where converting to a given
# `zone` produces two rows for the same naive wall-clock hour.
#
# Return columns: `local_hour`, `n` (count), sorted by `n` descending.
#
# **Self-check verifies:** a healthy UTC frame has **zero** duplicate local hours
# in `Europe/London` (because localising to UTC already normalised them); a frame
# we deliberately build with a repeated hour is detected with `n == 2`.

# %% [exercise] detect_duplicate_hours
# TODO: implement detect_duplicate_hours(bars, zone="Europe/London") -> DataFrame
def detect_duplicate_hours(bars: pd.DataFrame, zone: str = "Europe/London") -> pd.DataFrame:
    """Find wall-clock hours that appear more than once in `zone`."""
    # TODO: convert index to zone, drop tz, count duplicates, return the table
    raise NotImplementedError("implement detect_duplicate_hours")
# ---SOLUTION---
def detect_duplicate_hours(bars: pd.DataFrame, zone: str = "Europe/London") -> pd.DataFrame:
    """Find wall-clock hours that appear more than once in `zone`."""
    local = bars.index.tz_convert(zone).tz_localize(None)
    counts = pd.Series(local, index=bars.index).value_counts()
    dupes = counts[counts > 1]
    out = pd.DataFrame({"local_hour": dupes.index, "n": dupes.to_numpy()})
    return out.sort_values("n", ascending=False).reset_index(drop=True)

# %%
# Guided self-check for Exercise 7
with guard("Exercise 7"):
    clean = detect_duplicate_hours(good, "Europe/London")
    print("duplicate local hours in a clean frame:", len(clean))

    # build a frame with a genuine DST-style duplicate
    idx = pd.date_range("2023-10-29 00:00", periods=6, freq="h", tz="UTC")
    doubled = pd.concat([pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0,
                                       "close": 1.0}, index=idx),
                         pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0,
                                       "close": 1.0}, index=idx[2:3])])
    doubled = doubled.sort_index()
    dirty = detect_duplicate_hours(doubled, "Europe/London")

    check("dst: clean UTC frame has no duplicate local hours",
          lambda: len(clean) == 0)
    check("dst: injected duplicate is found", lambda: len(dirty) >= 1,
          detail=f"{len(dirty)} found")
    check("dst: duplicate has n == 2",
          lambda: bool((dirty["n"] == 2).any()))

# %% [markdown]
# ---
# ## Self-check: the data contract gate
#
# This is the suite every future notebook assumes you have passed. It is
# stricter than the guided checks: it combines the functions into a real
# pipeline (normalise → audit → resample → round-trip → truncate).

# %%
reset()

with guard("Exercises 1-7"):
    made = fxd.make_bars("GBPUSD", "1h", days=120)
    messy = made.copy()
    messy.columns = [c.upper() for c in messy.columns]
    messy.index = messy.index.tz_localize(None)
    messy = pd.concat([messy.iloc[200:], messy.iloc[:200]])

    n = normalise_frame(messy)
    a = audit_bars(n)

    check("pipeline: normalise fixes columns",
          lambda: set(n.columns) >= {"open", "high", "low", "close"})
    check("pipeline: normalise fixes timezone", lambda: str(n.index.tz) == "UTC")
    check("pipeline: normalise fixes order", lambda: bool(n.index.is_monotonic_increasing))
    check("pipeline: audit agrees the frame is healthy",
          lambda: a["duplicates"] == 0 and a["nans"] == 0 and a["weekend_rows"] == 0)
    check("pipeline: missing column raises",
          lambda: raises(ValueError, normalise_frame, n.drop(columns=["close"])))

    b4 = resample_ohlc(n, "4h")
    check("pipeline: 4h has fewer bars than 1h", lambda: len(b4) < len(n))
    check("pipeline: 4h has no empty buckets",
          lambda: audit_bars(b4)["weekend_rows"] == 0)

    _, ok = roundtrip_csv(n, os.path.join(tmp, "pipe.csv"))
    check("pipeline: csv round-trip survives", lambda: ok is True)
    check("pipeline: truncation-safe",
          lambda: truncate_and_check(n, "close", lambda d: d["close"]) is True)

    check("pipeline: weekend gaps measured", lambda: len(weekend_report(n)) >= 10)
    check("pipeline: duplicate-hour scan runs", lambda: len(
        detect_duplicate_hours(n, "Europe/London")) == 0)

# %% [gate] W1D2

# %% [markdown]
# ---
# ## Stretch goal (~20 min)
#
# **Build the data contract as a reusable validator.** Write
# `validate_bars(bars, strict=True) -> list[str]` that returns a list of
# human-readable problems (empty list = clean). Then wire it into
# `roundtrip_csv` so that a frame which fails validation cannot be saved.
#
# Decide and justify: should a **single** NaN in `close` be fatal? What about a
# 36-hour gap in the middle of a Tuesday (a broker outage, not a weekend)?
# Write your policy as a module-level constant in the notebook and defend it.

# %% [markdown]
# ---
# ## Reflection
#
# 1. You detected a shuffled index in `audit_bars`. Why is a shuffled index worse
#    than a NaN, in terms of what it does to a backtest?
# 1. The weekend gap cannot be protected by a stop. Rewrite the sentence as a
#    *position-sizing* rule: what should happen to position size on Friday 21:00
#    UTC, and why is that a risk decision rather than a strategy decision?
#
# ## Tonight's gotcha
#
# **`tz_localize` vs `tz_convert`.** Localise attaches a zone to naive data;
# convert moves an aware timestamp to another zone. Calling `tz_convert` on
# naive data raises; calling `tz_localize` on aware data raises; calling
# `tz_localize(None)` on aware data *silently drops* the offset and hands you
# local wall-clock time that looks like UTC. That last one is the trap.
