# FX Python Lab — a 4-week, project-based forex course in notebooks

Built around Alex Krishtop, *Getting Started with Forex Trading Using Python*
(Packt, 2023). **Ninety percent of the time you are writing code, not reading.**
Every day ends in an executable self-check that prints PASS/FAIL per criterion, so
you never have to guess whether you got it right.

Two things make this course different from a tutorial series:

1. **Costs are modelled from the very first backtest** — spread, slippage, commission
   and swap, priced off the data itself, before you are allowed to look at a PnL.
2. **Every strategy claim must be defended.** The Week 3 project and the capstone
   make you run a permutation test and a walk-forward, and they reward an honest
   "no" above a lucky "yes".

---

## How to start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m ipykernel install --user --name python3

# generate the shared datasets (synthetic-but-realistic, deterministic)
.venv/bin/python -m fxkit.data            # or: make data

jupyter lab notebooks/week1/
```

Open `notebooks/week1/w1d1_bid_ask_pips_and_bars.ipynb`, `Kernel → Restart & Run
All`, and read the last cell. It prints `ALL CHECKS PASSED` when the day is done.
Solutions live in `solutions/` with the identical filename.

> **Read this once, now:** the self-check is the assignment. Every criterion's name
> states the spec ("buy limit fills at the level or better"), not the implementation.
> If your notebook says 14/17, the three red lines *are* the remaining work.

---

## The four weeks

| Week | Days | Theme | Ends with |
|------|------|-------|-----------|
| 1 | 1–5 | The market, the data, causal indicators, honest charts | **Project: a data pipeline you would trust with money** |
| 2 | 8–11 | The engine, the three costs, exits, strategy comparison | **Project: three strategies, one cost model, one verdict** |
| 3 | 15–19 | Features that survive, purged CV, defending an alpha | **Project: alpha defence, 26 graded criteria** |
| 4 | 22–28 | Risk, execution, live monitoring, the capstone | **Capstone: a parameter-swept strategy + written report** |

Twenty-one teaching notebooks: 15 day notebooks, 4 graded week-end projects, and a
four-day capstone in a single notebook. Days 6–7, 12–14 and 20–21 are deliberate
buffer days for the graded projects and for catching up.

**Per day (~150–180 min):** a 20–30 minute pre-read that unlocks that day's code, a
guided walkthrough with `# TODO` cells, an experiment, and the gate.

### Scaffolding fades on purpose

| | Weeks 1–2 | Week 3 | Week 4 |
|---|---|---|---|
| Docstrings | full spec | spec | spec only |
| Hints | step-by-step | key formulas | none |
| Self-check criteria | 7–24 | 9–26 | 9–35 |
| What you must supply | the code | the design | the judgement |

By Week 4 you are given a signature, a schema and a rubric — and nothing else.

---

## The self-check system

Every notebook imports one small module and ends with a gate:

```python
from fxkit.selfcheck import check, report, reset, guard, bounded, no_lookahead

with guard("Exercise 3"):
    check("ex3: stops are sign-aware", lambda: ...)
    check("ex3: swap is charged once per roll", lambda: ...)

# last cell of every notebook
reset()
with guard("the whole notebook"):
    check("gate: equity ends where the engine says", lambda: ...)
```

`check()` **never raises** — a failing criterion is recorded and printed, so one
run shows you every remaining problem. In the student notebooks, unfinished
functions are decorated with `@bounded` and return `None` instead of raising, so
`Restart & Run All` always completes and the gate always tells you where you stand.

```
========================
SELF-CHECK  W2D9   (9 criteria)
========================
[PASS] gate: spread cost matches the reference
[FAIL] gate: every cost component was computed and they add up
...
RESULT: 3/9 passed (33%)  ->  INCOMPLETE
```

The full rubric — a drop-in template you can reuse for your own research — is in
[`docs/selfcheck-template.md`](docs/selfcheck-template.md), and the execution
contract the build tools enforce is in [`docs/build.md`](docs/build.md).

---

## Repository layout

```
fxkit/                 the sanctioned "tiny helper module" the notebooks import
  data.py              synthetic-but-realistic ticks/bars, CSV save/load, pip()
  costs.py             CostModel (spread, slippage, commission, swap) + swap tables
  engine.py            the bar-by-bar backtester used all course long
  indicators.py        SMA, EMA, RSI, ATR, donchian, bollinger, frac_diff
  exits.py             stop/target/time exits with gap handling
  plot.py              chart helpers (three-panel audit, trade annotations)
  selfcheck.py         check/report/guard/bounded/try_or/no_lookahead
  bench.py             strategy comparison + ranking

notebooks/week{1..4}/  the student notebooks (TODOs, red gate)
solutions/week{1..4}/  the same notebooks, completed (green gate)
data/                  generated CSVs (one deliberately messy broker export)
_build/                source-of-truth .py -> .ipynb builder + verifier
tests/                 48 pytest tests pinning fxkit's behaviour
docs/                  rubric template, build contract, gotchas
```

Notebooks are **generated artifacts**: edit `_build/src/*.py`, then run
`.venv/bin/python _build/build.py`. Never hand-edit an `.ipynb`.

---

## Data

`data/` is generated deterministically (fixed seeds) so every learner sees the same
numbers and the same gate:

| file | what it is | used by |
|------|-----------|---------|
| `EURUSD_M1.csv` | 90 days of 1-minute EURUSD bars with a spread column | W1P, W2, capstone |
| `EURUSD_M1_messy.csv` | the same data as a broken broker export: `Date`+`Time` server-time columns, duplicate rows, a 6-hour Tuesday hole, impossible OHLC | W1P (regenerated if missing) |
| `EURUSD_H1.csv`, `GBPUSD_H1.csv` | 1040 days of hourly bars | W2–W4, capstone |

Regenerate with `make data`. Nothing here is real market data — see
[`docs/gotchas.md`](docs/gotchas.md) for what changes when you plug in a real
OANDA/Dukascopy/FXCM export.

---

## Free tools only

Python 3.11+, pandas, NumPy, matplotlib, mplfinance, Jupyter. `Backtesting.py` and
`Backtrader` are optional reading in Week 2 (the course ships its own engine so you
can see what those libraries do for you). No paid data, no paid API, no scipy.

---

## Where the book is

Each notebook names its pre-read chapter and section in the header. The mapping is
in [`docs/course-map.md`](docs/course-map.md), together with the day-by-day table:
pre-read, guided task, and exactly what each gate criterion verifies.
