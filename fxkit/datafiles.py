"""Generate the course datasets into ``data/``.

Deterministic (fixed seeds), so every learner sees the same numbers and the
same gate output.  Run once after checkout:

    python -m fxkit.data          # all files
    python -m fxkit.data --force  # overwrite existing files

Nothing here is real market data.  It is synthetic-but-realistic: weekend gaps,
overnight spread widening, session volatility, rollover swap flags.  Swap in a
real OANDA/Dukascopy/FXCM export whenever you like -- the bars just need
``open/high/low/close/spread`` on a UTC DatetimeIndex.
"""
from __future__ import annotations

import argparse
import pathlib

import pandas as pd

from . import data as fxd

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

SPECS = [
    # name, pair, rule, days, seed, ticks_per_hour
    ("EURUSD_M1.csv", "EURUSD", "1min", 90, 21, 60),
    ("EURUSD_H1.csv", "EURUSD", "1h", 1040, 5, 60),
    ("GBPUSD_H1.csv", "GBPUSD", "1h", 1040, 17, 60),
]


def make_messy_file(path: pathlib.Path) -> pathlib.Path:
    """Write a deliberately broken broker-style CSV (see docs/data.md)."""
    m1 = fxd.make_bars("EURUSD", "1min", days=90, ticks_per_hour=60, seed=21)
    df = m1.copy()
    eu = df.index.tz_convert("Europe/Athens")          # broker "server time"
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
    dup = out.iloc[[5000, 5000, 20_000]]                # broker re-sends
    out = pd.concat([out, dup]).sort_values(["Date", "Time"])
    dates = pd.Series(pd.to_datetime(out["Date"], format="%Y.%m.%d"))
    tuesdays = dates[dates.dt.day_of_week == 1]
    hole_day = tuesdays.iloc[len(tuesdays) // 2]        # a feed outage, mid-week
    hole = ((dates == hole_day) & (out["Time"] >= "06:00:00")
            & (out["Time"] < "12:00:00"))
    out = out[~hole]
    bad = out.sample(5, random_state=3).index              # impossible OHLC
    out.loc[bad, "High"] = out.loc[bad, "Low"] - 0.0002
    out.to_csv(path, index=False)
    return path


def main(force: bool = False) -> None:
    DATA.mkdir(exist_ok=True)
    for name, pair, rule, days, seed, tph in SPECS:
        path = DATA / name
        if path.exists() and not force:
            print(f"skip  {name} (exists)")
            continue
        bars = fxd.make_bars(pair, rule, days=days, seed=seed, ticks_per_hour=tph)
        fxd.save_bars(bars, str(path))
        print(f"wrote {name:<24} {len(bars):>7,} bars  {path.stat().st_size//1024:>5} KB")

    messy = DATA / "EURUSD_M1_messy.csv"
    if messy.exists() and not force:
        print(f"skip  {messy.name} (exists)")
    else:
        make_messy_file(messy)
        print(f"wrote {messy.name:<24} {'':>7} bars  "
              f"{messy.stat().st_size//1024:>5} KB")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    a = ap.parse_args()
    main(force=a.force)
