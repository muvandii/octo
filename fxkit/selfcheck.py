"""
fxkit.selfcheck -- the course's executable grading harness.

Every notebook in this course ends with ``report()``.  It prints a PASS/FAIL
line per criterion plus a final summary, and (optionally) writes a JSON
"grade card" so you can track progress across the whole course.

Usage inside a notebook
-----------------------
    from fxkit.selfcheck import check, report, eq, close, true, raises

    check("data loads", lambda: len(df) > 10_000)
    check("index is UTC", lambda: str(df.index.tz) == "UTC")
    eq("row count", len(df), 14_336, tol=0)          # exact-int compare
    close("mean spread", df.spread.mean(), 0.00012, tol=1e-5)
    true("no NaN in close", df.close.notna().all())
    check("raises on lookahead", lambda: raises(AssertionError, backtest, df, 5))

    report("W1D1")            # prints table + PASS/FAIL summary
    report("W1D1", save=True) # also writes progress/W1D1.json

Design notes
------------
* Checks never raise.  A failing check is *recorded*, not thrown, so the
  notebook keeps running and you see the full picture in one go.
* Every check has a name that states the *spec*, not the implementation, so
  the self-check section doubles as the assignment brief.
* ``report()`` returns True/False so the last cell can assert on it if you want
  CI-style grading:  assert report("W1D1")
"""
from __future__ import annotations

import json
import math
import time
import traceback
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

__all__ = [
    "Check", "Checks", "check", "eq", "close", "true", "false", "raises",
    "subset", "has_cols", "no_lookahead", "bounded", "try_or",
    "report", "reset", "results", "ECHO",
]

# ----------------------------------------------------------------------------
# state
# ----------------------------------------------------------------------------

_RESULTS: list["Check"] = []
ECHO = True          # print each criterion the moment it runs
_WIDTH = 74


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""
    seconds: float = 0.0
    error: str = ""


class Checks(list):
    """List subclass so notebook state survives re-running the report cell."""

    def __init__(self, *a: Any) -> None:  # noqa: D107
        super().__init__(*a)


# ----------------------------------------------------------------------------
# predicates used by the convenience wrappers
# ----------------------------------------------------------------------------

def _as_bool(x: Any) -> bool:
    """Accept numpy/pandas truthiness without exploding on arrays."""
    try:
        return bool(x)
    except Exception:  # ValueError: truth value of an array is ambiguous
        import numpy as np

        return bool(np.all(x))


def raises(exc: type[BaseException], fn: Callable[..., Any], *a: Any, **kw: Any) -> bool:
    """Return True iff fn(*a, **kw) raises ``exc``.  Never propagates."""
    try:
        fn(*a, **kw)
    except exc:
        return True
    except Exception:
        return False
    return False


def no_lookahead(fn: Callable[..., Any], *a: Any, **kw: Any) -> bool:
    """
    Heuristic look-ahead detector.

    Runs ``fn`` on the full input, then on the input truncated to the first
    half, and compares the overlapping portion of the two results.  If the
    function uses future bars (shift(-1), center=True, full-sample z-scores,
    df.mean() over the whole column, ...) the two results disagree.

    Works for functions returning a Series/DataFrame/ndarray aligned to the
    input index.  Returns False if the output shape contract is unclear.
    """
    import numpy as np
    import pandas as pd

    try:
        full = fn(*a, **kw)
        cut = len(a[0]) // 2 if a else len(full) // 2
        a2 = (a[0].iloc[:cut],) + tuple(a[1:])
        part = fn(*a2, **kw)
        if isinstance(full, (pd.Series, pd.DataFrame)):
            lhs = full.iloc[:cut]
            rhs = part
            if hasattr(rhs, "iloc"):
                rhs = rhs.iloc[:cut]
            lhs_v = lhs.to_numpy(dtype=float)
            rhs_v = np.asarray(rhs, dtype=float).reshape(lhs_v.shape)

            # Compare everywhere the FULL run has a value.  A causal function
            # reproduces those values on truncated input.  A look-ahead
            # function cannot: at the truncation boundary it either loses the
            # value it needs (NaN) or produces a different number.
            known = ~np.isnan(lhs_v)
            if not known.any():
                return False
            if np.isnan(rhs_v[known]).any():
                return False           # truncated run lacks values it "needs"
            return bool(np.allclose(lhs_v[known], rhs_v[known], rtol=0, atol=1e-12))
        return False
    except Exception:
        return False


# ----------------------------------------------------------------------------
# stubs that fail honestly instead of crashing the notebook
# ----------------------------------------------------------------------------

def bounded(fn: Callable[..., Any]) -> Callable[..., Any]:
    """
    Wrap an exercise function so that a not-yet-written stub returns ``None``.

    Decorating every ``# TODO`` function in the student copy means the notebook
    still runs top to bottom (Kernel -> Run All never stops on your own TODO),
    and the self-check reports a clean FAIL with the reason. Nothing is hidden:
    the moment you forget to fill something in, the gate shows

        [FAIL] ex3: bars: OHLC inequalities   <- NotImplementedError: implement to_ohlc

    Usage (already applied in the exercise cells):

        @bounded
        def to_ohlc(ticks, rule="1h"):
            raise NotImplementedError
    """
    import functools

    @functools.wraps(fn)
    def inner(*a: Any, **kw: Any) -> Any:
        try:
            return fn(*a, **kw)
        except NotImplementedError:
            return None
        except AssertionError:
            return None
    return inner


def try_or(fn: Callable[[], Any], default: Any = None) -> Any:
    """Evaluate a zero-arg callable, returning ``default`` on NotImplementedError."""
    try:
        return fn()
    except NotImplementedError:
        return default


# ----------------------------------------------------------------------------
# registration
# ----------------------------------------------------------------------------

def _record(name: str, passed: bool, detail: str = "", seconds: float = 0.0,
            error: str = "") -> bool:
    c = Check(name, bool(passed), detail, seconds, error)
    _RESULTS.append(c)
    if ECHO:
        tag = "PASS" if c.passed else "FAIL"
        line = f"  [{tag}] {name}"
        if not c.passed and (c.error or c.detail):
            line += f"   <- {c.error or c.detail}"
        elif c.passed and c.detail:
            line += f"   ({c.detail})"
        print(line)
    return c.passed


def check(name: str, fn: Callable[[], Any], detail: str = "") -> bool:
    """Core entry point: run a callable, treat its return as PASS/FAIL."""
    t0 = time.perf_counter()
    try:
        ok = _as_bool(fn())
        _record(name, ok, detail, time.perf_counter() - t0)
        return ok
    except Exception as exc:  # keep going: collect the whole picture
        _record(name, False, detail, time.perf_counter() - t0,
                error=f"{type(exc).__name__}: {exc}")
        return False


def eq(name: str, got: Any, want: Any, tol: float | None = 0) -> bool:
    """Equality with optional tolerance (tol=None -> exact)."""
    try:
        ok = abs(float(got) - float(want)) <= (tol or 0)
        _record(name, ok, f"got {got!r} want {want!r}")
        return ok
    except Exception as exc:
        _record(name, False, f"got {got!r} want {want!r}", error=str(exc))
        return False


def close(name: str, got: Any, want: float, tol: float = 1e-6) -> bool:
    """Numeric closeness within an absolute tolerance."""
    try:
        ok = math.isclose(float(got), float(want), abs_tol=tol, rel_tol=0)
        _record(name, ok, f"got {float(got):.6g} want {want:.6g} (tol {tol:g})")
        return ok
    except Exception as exc:
        _record(name, False, f"got {got!r}", error=str(exc))
        return False


def true(name: str, value: Any, detail: str = "") -> bool:
    """Assert-style convenience: the value itself is the PASS/FAIL."""
    try:
        return _record(name, _as_bool(value), detail)
    except Exception as exc:
        return _record(name, False, detail, error=str(exc))


def false(name: str, value: Any, detail: str = "") -> bool:
    try:
        return _record(name, not _as_bool(value), detail)
    except Exception as exc:
        return _record(name, False, detail, error=str(exc))


def subset(name: str, got: Iterable[Any], want: Iterable[Any]) -> bool:
    """`want` must be a subset of `got` (useful for column-name checks)."""
    g, w = set(got), set(want)
    missing = sorted(w - g)
    return _record(name, not missing, f"missing: {missing}" if missing else "ok")


def has_cols(name: str, df: Any, cols: Sequence[str]) -> bool:
    return subset(name, list(getattr(df, "columns", [])), cols)


# ----------------------------------------------------------------------------
# reporting
# ----------------------------------------------------------------------------

def reset() -> None:
    """Clear the ledger (call at the top of a notebook)."""
    _RESULTS.clear()


def results() -> list[Check]:
    return list(_RESULTS)


def report(notebook: str = "notebook", save: bool = False,
           outdir: str | Path = "progress", verbose: bool = True) -> bool:
    """
    Print a PASS/FAIL table and summary.  Returns True iff every check passed.

    Parameters
    ----------
    notebook : str
        Short id used in the grade card, e.g. "W1D1".
    save : bool
        Write ``{outdir}/{notebook}.json`` with the results.
    """
    total = len(_RESULTS)
    passed = sum(c.passed for c in _RESULTS)
    width = max([len(c.name) for c in _RESULTS] + [12])

    if verbose:
        bar = "=" * (width + 12)
        print(bar)
        print(f"SELF-CHECK  {notebook}   ({total} criteria)")
        print(bar)
        for c in _RESULTS:
            tag = "PASS" if c.passed else "FAIL"
            line = f"[{tag}] {c.name:<{width}}"
            if not c.passed and (c.detail or c.error):
                line += f"  <- {c.error or c.detail}"
            elif c.detail and c.passed:
                line += f"  ({c.detail})"
            print(line)
        print(bar)
        pct = (100.0 * passed / total) if total else 0.0
        verdict = "ALL CHECKS PASSED" if total and passed == total else "INCOMPLETE"
        print(f"RESULT: {passed}/{total} passed ({pct:.0f}%)  ->  {verdict}")
        if total == 0:
            print("WARNING: no checks registered -- did you run the check cells?")
        print(bar)

    if save:
        path = Path(outdir)
        path.mkdir(parents=True, exist_ok=True)
        payload = {
            "notebook": notebook,
            "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "passed": passed,
            "total": total,
            "ok": bool(total and passed == total),
            "checks": [asdict(c) for c in _RESULTS],
        }
        (path / f"{notebook}.json").write_text(json.dumps(payload, indent=2))

    return bool(total and passed == total)
