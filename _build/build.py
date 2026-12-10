#!/usr/bin/env python3
"""
_build/build.py -- turn the course sources into two sets of notebooks.

Why this exists
---------------
Every notebook is authored ONCE, in ``_build/src/*.py`` in jupytext percent
format, with exercise cells written like this::

    # %% [exercise] build_bars
    # TODO: aggregate ticks into 1h OHLC bars
    def build_bars(ticks):
        raise NotImplementedError
    # ---SOLUTION---
    def build_bars(ticks):
        ...real implementation...

The build emits two notebooks per source:

    notebooks/...   the student copy: the TODO stub, so every cell RUNS
                    (raising NotImplementedError inside) and the self-check
                    honestly prints FAIL until it is done.
    solutions/...   the reference copy: the real implementation, self-check
                    must print ALL CHECKS PASSED.

That contract is what makes the course testable: ``make verify`` executes both
sets and asserts that the student notebooks contain no cell *errors* and the
solution notebooks report 100%.

Usage
-----
    python _build/build.py            # rebuild every notebook
    python _build/build.py --only W1  # just week 1
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "_build" / "src"

CELL_SEP = re.compile(r"^# %%(.*)$", re.M)
SOLUTION_SEP = "# ---SOLUTION---"

# Canonical setup cell, injected wherever a source writes "# %% [setup]".
# Keeping it in one place is why every notebook fails the same way and prints
# the same environment banner.
SETUP = r'''import pathlib, sys
from contextlib import contextmanager

ROOT = pathlib.Path.cwd()
while not (ROOT / "fxkit").exists() and ROOT != ROOT.parent:
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt

from fxkit import data as fxd
from fxkit import indicators as ta
from fxkit import costs as fxc
from fxkit import engine as fxe
from fxkit import plot as fxp
from fxkit.selfcheck import (check, close, eq, true, false, raises,
                             no_lookahead, reset, report, bounded)

pd.set_option("display.width", 110)
pd.set_option("display.max_columns", 24)
pd.set_option("display.float_format", lambda v: f"{v:,.6g}")
matplotlib.rcParams["figure.figsize"] = (11, 4)
matplotlib.rcParams["axes.grid"] = True
matplotlib.rcParams["grid.alpha"] = 0.25


@contextmanager
def guard(label):
    """Print a friendly note instead of crashing while a TODO is still empty."""
    try:
        yield
    except (NotImplementedError, TypeError, AttributeError, KeyError, ValueError) as exc:
        print(f"[{label} not run yet: {type(exc).__name__}: {exc}] "
              f"finish the exercise, then re-run this cell")


reset()
print("repo:", ROOT.name, "| pandas", pd.__version__, "| numpy", np.__version__)'''

GATE = r'''gate = report("{nb}", save=True)
if gate:
    print("\n>>> GATE PASSED. Log it and move on.")
else:
    print("\n>>> GATE NOT PASSED. Fix every FAIL line above, re-run that cell, "
          "then run this cell again. Do not start the next day yet.")'''


def die(msg: str) -> None:
    print(f"BUILD ERROR: {msg}", file=sys.stderr)
    raise SystemExit(1)


def parse(src_path: Path) -> list[tuple[str, str, str]]:
    """
    Split a percent-format source into (kind, arg, body) triples.

    kind is one of: md, code, exercise, check. arg holds the exercise/check id.
    """
    text = src_path.read_text()
    parts = CELL_SEP.split(text)
    # parts[0] is a preamble comment (ignored), then alternating header/body
    if parts and parts[0].strip() and not parts[0].strip().startswith("#"):
        die(f"{src_path.name}: preamble must be comments only")
    cells: list[tuple[str, str, str]] = []
    for i in range(1, len(parts), 2):
        header, body = parts[i].strip(), parts[i + 1]
        body = body.strip("\n")
        if header.startswith("[markdown]"):
            cells.append(("md", "", body))
        elif header.startswith("[exercise]"):
            rest = header[len("[exercise]"):].strip()
            arg = rest.split("|")[0].strip()
            if SOLUTION_SEP in body:
                # keep only what the student should see
                stub = body.split(SOLUTION_SEP)[0].rstrip()
                sol = body.split(SOLUTION_SEP)[1].strip("\n")
            else:
                stub, sol = body, body
            cells.append(("exercise", arg, stub + "\x00" + sol))
        elif header.startswith("[setup]"):
            cells.append(("setup", "", SETUP))
        elif header.startswith("[gate]"):
            cells.append(("gate", header[len("[gate]"):].strip(), ""))
        elif header.startswith("[check]"):
            arg = header[len("[check]"):].strip()
            cells.append(("check", arg, body))
        else:
            cells.append(("code", "", body))
    return cells


def _add_bounded(body: str) -> str:
    """Insert @bounded above EVERY top-level def in a student cell."""
    out = []
    for ln in body.splitlines():
        if ln.startswith("def "):
            out.append("@bounded")
        out.append(ln)
    return "\n".join(out)


def to_nb(cells: list[tuple[str, str, str]], *, student: bool, meta: dict) -> nbf.NotebookNode:
    nb = nbf.v4.new_notebook()
    head = [
        nbf.v4.new_markdown_cell(
            f"# {meta['title']}\n\n"
            f"**{meta['week']} · Day {meta['day']} · {meta['minutes']} min**  \n"
            f"Pre-read: {meta['preread']}  \n"
            f"Notebook: `{meta['slug']}`\n\n"
            "> Run every cell top to bottom (`Kernel → Restart & Run All`) before you\n"
            "> believe anything. The last cell is the self-check: it prints PASS/FAIL\n"
            "> per criterion and must say **ALL CHECKS PASSED** before you move on."
        )
    ]
    nb.cells.extend(head)
    for kind, arg, body in cells:
        if kind == "md":
            nb.cells.append(nbf.v4.new_markdown_cell(body))
        elif kind == "code":
            nb.cells.append(nbf.v4.new_code_cell(body))
        elif kind == "exercise":
            stub, sol = body.split("\x00")
            if student:
                # make the stub honest: unimplemented -> None -> clean FAIL,
                # instead of blowing up the whole notebook run
                stub = stub.replace("# ---SOLUTION---", "")
                stub = _add_bounded(stub)
            nb.cells.append(nbf.v4.new_code_cell(sol if not student else stub))
        elif kind == "check":
            nb.cells.append(nbf.v4.new_code_cell(body))
        elif kind == "setup":
            nb.cells.append(nbf.v4.new_code_cell(body))
        elif kind == "gate":
            nb.cells.append(nbf.v4.new_code_cell(GATE.format(nb=arg)))
    nb.metadata.update({
        "kernelspec": {"display_name": "Python 3", "language": "python",
                       "name": "python3"},
        "language_info": {"name": "python", "version": "3.11"},
        "course": {"week": meta["week"], "day": meta["day"],
                   "variant": "student" if student else "solution",
                   "minutes": meta["minutes"]},
    })
    return nb


HDR = re.compile(
    r"^#\s*@(title|week|day|minutes|preread|slug)\s*:\s*(.+)$", re.M)


def metadata(text: str, path: Path) -> dict:
    found = dict(HDR.findall(text))
    need = ("title", "week", "day", "minutes", "preread", "slug")
    missing = [k for k in need if k not in found]
    if missing:
        die(f"{path.name}: missing header keys {missing}")
    return {k: found[k].strip() for k in need}


def build_one(src_path: Path, only: str | None) -> tuple[Path, Path] | None:
    text = src_path.read_text()
    meta = metadata(text, src_path)
    if only and only not in src_path.name:
        return None
    cells = parse(src_path)
    week_dir = f"week{meta['week'][1]}" if meta["week"].startswith("W") else "week1"
    stub_dir = ROOT / "notebooks" / week_dir
    sol_dir = ROOT / "solutions" / week_dir
    stub_dir.mkdir(parents=True, exist_ok=True)
    sol_dir.mkdir(parents=True, exist_ok=True)
    slug = meta["slug"]
    student_nb = to_nb(cells, student=True, meta=meta)
    sol_nb = to_nb(cells, student=False, meta=meta)
    s_path = stub_dir / f"{slug}.ipynb"
    r_path = sol_dir / f"{slug}.ipynb"
    nbf.write(student_nb, s_path)
    nbf.write(sol_nb, r_path)
    n_ex = sum(1 for c in cells if c[0] == "exercise")
    n_ck = sum(1 for c in cells if c[0] == "check")
    print(f"  {slug:<46} cells={len(cells):>3} exercises={n_ex:>2} checks={n_ck}")
    return s_path, r_path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="substring filter on source name")
    args = ap.parse_args()
    sources = sorted(SRC.glob("*.py"))
    if not sources:
        die(f"no sources in {SRC}")
    print(f"building {len(sources)} notebook sources ->")
    for s in sources:
        build_one(s, args.only)
    print("done")


if __name__ == "__main__":
    main()
