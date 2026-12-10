# How the notebooks are built and verified

The `.ipynb` files are **generated**. The source of truth is `_build/src/*.py`, a
jupytext-flavoured text format. Never hand-edit a notebook — it will be overwritten
and the diff will be unreviewable.

```
_build/src/w2d9.py  ──build.py──►  notebooks/week2/w2d9_*.ipynb   (student: TODOs, red gate)
                                 solutions/week2/w2d9_*.ipynb    (solution: complete, green gate)
```

## Source format

```python
# @title: W2D9 — Spread, Slippage, Swap: the Three Ways Your Edge Dies
# @week: W2
# @day: 9
# @minutes: 165
# @preread: Ch. 13 "Average trade and trading costs" (~30 min)
# @slug: w2d9_costs_spread_slippage_swap

# %% [markdown]
# ## Why this matters
# ...

# %% [setup]
# (injected boilerplate: imports, ROOT, display(), plt, progress dir)

# %% [exercise] charge_spread
def charge_spread(bars, traded):
    """Charge half the bar spread per turn."""
    raise NotImplementedError("implement charge_spread")
# ---SOLUTION---
def charge_spread(bars, traded):
    """Charge half the bar spread per turn."""
    ...

# %% [check] Exercise 1
with guard("Exercise 1"):
    check("ex1: a buy pays half the spread", lambda: ...)

# %% [gate] W2D9
```

* `# %% [exercise]` — the cell is duplicated: the *student* copy keeps everything
  above `# ---SOLUTION---` and gets `@bounded` on every top-level `def`; the
  *solution* copy drops the separator and keeps everything.
* `# %% [check]`, `# %% [gate]` — become `check`/`gate` cells (the gate cell calls
  `report(...)`, is deliberately non-asserting, and never breaks the solution run).
* `# %% [setup]` — replaced with the shared preamble: `fxd`, `ta`, `fxe`, `fxc`,
  `check/report/reset/guard/bounded/try_or/no_lookahead`, `display`, `plt`, `ROOT`.

## Commands

```bash
.venv/bin/python _build/build.py                  # everything
.venv/bin/python _build/build.py --only w4cap     # substring match on source name
.venv/bin/python _build/verify.py --timeout 1800  # execute everything
.venv/bin/python _build/verify.py --only w3d18    # one notebook pair
```

> `--only` is a **substring** match. `--only w1` matches `w1d1…w1p`; `--only 1`
> also matches `w1d2`. Pass the full slug unless you mean the prefix.

## The two contracts

`verify.py` executes each notebook with `allow_errors=False` and then inspects the
gate output:

| Contract | Notebook | Requirement |
|---|---|---|
| **A — student** | `notebooks/…` | **zero** raised cells (unfinished TODOs return `None`, they do not raise) **and** the gate reports `INCOMPLETE` |
| **B — solution** | `solutions/…` | zero raised cells **and** the gate reports `ALL CHECKS PASSED` |

Both are required. A student notebook that crashes on cell 12 fails Contract A even
if the intended answer is obvious. A solution that scores 34/35 fails Contract B —
which is how every real bug in this repo was found.

Current state: **32 notebooks (16 pairs), all contracts satisfied.** Criteria counts
range from 7 to 35 per notebook.

## Why the student gate must never say `0/0`

A gate that dies before its first `check()` prints `0/0 INCOMPLETE`, which is
indistinguishable from "the notebook is empty" and useless as feedback. Rules learned
the hard way:

1. **Decorate every top-level `def`** in a student exercise cell, not just the first —
   otherwise the second stub raises `NameError` when the cell body runs.
2. **Never unpack or chain off a stub's return** (`a, b = f()`,
   `f().set_index(...)`). Normalise instead:
   `_r = f(); r = _r if isinstance(_r, list) else []`.
3. **Build the gate's own inputs from reference calls**, not from the learner's
   partially-filled cells, so criteria always register.
4. **Guard `display()`/`print()` of learner values** — a `None` reaching `pd.Series`
   inside the gate aborts the cell before `check()` runs.
5. **Keep module-level placeholders** (`oos: dict = {}`) in the setup cell for any
   name a later cell reads, so a skipped exercise cannot cause a `NameError`.

## Tests

`tests/test_fxkit.py` (48 tests) pins the helper module's behaviour — including the
three real bugs found while building the course: engine slicing dropping the
`spread` column, swap charged on `abs(position)`, and flat positions paying swap.
Run `make test` before changing anything in `fxkit/`.
