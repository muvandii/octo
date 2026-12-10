# The reusable self-check

Drop this into any research notebook. It runs every criterion, never raises on a
failure, and prints one line per criterion plus a PASS/FAIL summary. Copy the code
block, or just `pip`-install this repo and import it.

---

## Drop-in

```python
# ── cell 1: the harness (no dependencies beyond stdlib + pandas) ─────────────
from __future__ import annotations
import traceback, time
from dataclasses import dataclass, field

@dataclass
class Check:
    name: str; passed: bool; detail: str = ""; error: str = ""; seconds: float = 0.0

_RESULTS: list[Check] = []

def check(name: str, fn, detail: str = "") -> bool:
    """Run one criterion. Never raises: a failure is recorded and printed."""
    t0 = time.perf_counter()
    try:
        ok, err = bool(fn()), ""
    except Exception as exc:                      # noqa: BLE001 - intentional
        ok, err = False, f"{type(exc).__name__}: {exc}"
    _RESULTS.append(Check(name, ok, detail, err, time.perf_counter() - t0))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:<62}"
          + (f"  <- {err}" if err else (f"  ({detail})" if detail else "")))
    return ok

def eq(name, got, want, tol=0.0):
    return check(name, lambda: abs(got - want) <= tol, f"{got} vs {want}")

def raises(name, exc, fn, *a, **kw):
    def _t():
        try:
            fn(*a, **kw)
        except exc:
            return True
        except Exception:
            return False
        return False
    return check(name, _t)

def reset() -> None:
    _RESULTS.clear()

def report(label: str) -> bool:
    n, ok = len(_RESULTS), sum(c.passed for c in _RESULTS)
    bar = "=" * 68
    print(f"\n{bar}\nSELF-CHECK  {label}   ({n} criteria)\n{bar}")
    for c in _RESULTS:
        if not c.passed:
            print(f"  [FAIL] {c.name}" + (f"  <- {c.error}" if c.error else ""))
    if n == 0:
        print("  nothing ran — did the cell above error out?")
    pct = 0 if not n else 100 * ok / n
    print(f"{bar}\nRESULT: {ok}/{n} passed ({pct:.0f}%)  ->  "
          f"{'ALL CHECKS PASSED' if ok == n and n else 'INCOMPLETE'}\n{bar}")
    return ok == n and n > 0
```

## Usage

```python
reset()

check("data loads", lambda: len(df) > 10_000)
check("index is UTC", lambda: str(df.index.tz) == "UTC")
eq("row count", len(df), 14_336, tol=0)
check("no NaN in close", lambda: df["close"].notna().all())
raises("truncation harness catches shift(-1)",
       AssertionError, no_lookahead, lambda d: d["close"].shift(-1), df)

report("W1D3")     # prints the table; returns True iff every criterion passed
```

Output:

```
  [PASS] data loads
  [PASS] index is UTC
  [FAIL] row count                                                   <- 14336 vs 14335
  ...
====================================================================
SELF-CHECK  W1D3   (5 criteria)
====================================================================
  [FAIL] row count
====================================================================
RESULT: 4/5 passed (80%)  ->  INCOMPLETE
====================================================================
```

---

## Four rules that make a gate worth having

**1. Name the spec, not the implementation.**
`"buy limit fills at the level or better"` ✔ — `"limit_fill returns 1.084"` ✘.
The list of criteria should read as the assignment brief, because that is what the
learner works from when they come back to a red gate the next morning.

**2. Never let a missing function stop the run.**
If a TODO is unwritten, the notebook must still execute top to bottom. Two ways:
decorate stubs so they return `None` instead of raising, and normalise the values
your gate depends on:

```python
def bounded(fn):
    """A not-yet-written stub returns None instead of raising."""
    @functools.wraps(fn)
    def inner(*a, **kw):
        try:
            return fn(*a, **kw)
        except NotImplementedError:
            return None
    return inner

# in the gate: never index, unpack, or chain off a stub's return
_raw = screen_features(Xtr, ytr)
kept = _raw if isinstance(_raw, list) else []
```

A gate that dies halfway prints `0/0 INCOMPLETE`, which tells the learner nothing.
A gate that prints `7/9` with two red lines tells them exactly what to do.

**3. Test the property, not the number, when the number is arbitrary.**
`abs(max_dd) <= 100` tests nothing. `dd == -25.0` on a hand-built equity of
`[100, 120, 90, 100, 125]` tests the arithmetic. Prefer hand-built fixtures whose
answer you can compute on paper for the checks that matter, and use monotonicity /
range / schema checks for the rest.

**4. One criterion must be able to fail for the right reason.**
A criterion that passes on a stub is worse than no criterion. Before shipping a
gate, run it against the *unsolved* notebook: every criterion you care about must be
red. The `verify.py` contract in this repo enforces exactly that — student notebook:
zero cell errors **and** a red gate; solution notebook: `ALL CHECKS PASSED`.

---

## Contract the build tools enforce

| | student notebook | solution notebook |
|---|---|---|
| executes top to bottom | ✔ no cell raises | ✔ no cell raises |
| gate result | red (`INCOMPLETE`) | `ALL CHECKS PASSED` |
| criteria registered | ✔ (never `0/0`) | ✔ all |

This is checked by `_build/verify.py` on every notebook, in CI, on every build.
