"""fxkit -- tiny helper package imported by the course notebooks.

Contents
--------
selfcheck   : the PASS/FAIL harness every notebook ends with
data        : seeded synthetic FX ticks/bars + CSV loading
costs       : spread / slippage / swap / commission models
engine      : vectorised position-target backtester + metrics + walk-forward
indicators  : causal (no look-ahead) TA indicators
plot        : chart helpers that return Figures

Import convention in notebooks
------------------------------
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path.cwd().parents[1]))  # repo root
    from fxkit.selfcheck import check, report
"""
from __future__ import annotations

__version__ = "1.0.0"

from . import costs, data, engine, indicators, plot, selfcheck  # noqa: F401

__all__ = ["selfcheck", "data", "costs", "engine", "indicators", "plot",
           "__version__"]
