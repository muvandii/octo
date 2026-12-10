#!/usr/bin/env python3
"""
_build/verify.py -- execute every notebook and enforce the two contracts.

Contract A (student notebooks in notebooks/):
    * every cell executes without raising an exception
      (TODO stubs raise NotImplementedError *inside a function*, never at module
      level, so the notebook still runs top to bottom)
    * the final `report(...)` gate must fail -- an unsolved notebook that passes
      its own self-check is a bug in the course, not a win for the student
Contract B (reference notebooks in solutions/):
    * every cell executes cleanly
    * the final gate must print ALL CHECKS PASSED

Usage
-----
    python _build/verify.py                 # all notebooks
    python _build/verify.py --only w1d1     # substring filter
    python _build/verify.py --timeout 600
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import nbformat
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError

ROOT = Path(__file__).resolve().parents[1]
GATE_OK = "ALL CHECKS PASSED"
RESULT_RE = re.compile(r"RESULT: (\d+)/(\d+) passed")


def outputs(nb: nbformat.NotebookNode) -> str:
    blob = []
    for c in nb.cells:
        if c.get("cell_type") != "code":
            continue
        for o in c.get("outputs", []):
            blob.append(o.get("text", ""))
            data = o.get("data", {})
            blob.append(data.get("text/plain", ""))
            if isinstance(blob[-1], list):
                blob[-1] = "".join(blob[-1])
    return "\n".join(str(b) for b in blob if b)


def run(path: Path, timeout: int) -> tuple[bool, str, str]:
    nb = nbformat.read(path, as_version=4)
    client = NotebookClient(nb, timeout=timeout, kernel_name="python3",
                            resources={"metadata": {"path": str(path.parent)}},
                            allow_errors=False)
    try:
        client.execute()
    except CellExecutionError as exc:
        return False, f"CELL ERROR: {str(exc).splitlines()[-1][:200]}", ""
    except Exception as exc:  # timeouts, kernel death
        return False, f"{type(exc).__name__}: {str(exc)[:200]}", ""
    out = outputs(nb)
    m = RESULT_RE.search(out)
    score = f"{m.group(1)}/{m.group(2)}" if m else "no-gate"
    return True, GATE_OK if GATE_OK in out else "gate-incomplete", score


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    problems: list[str] = []
    rows = []
    groups = [("student", ROOT / "notebooks", False),
              ("solution", ROOT / "solutions", True)]
    for label, base, must_pass in groups:
        for path in sorted(base.rglob("*.ipynb")):
            if ".ipynb_checkpoints" in str(path):
                continue
            if args.only and args.only not in path.name:
                continue
            t0 = time.perf_counter()
            ok, msg, score = run(path, args.timeout)
            dt = time.perf_counter() - t0
            status = "ok"
            if not ok:
                status = "RAN-ERROR"
                problems.append(f"{label}/{path.name}: {msg}")
            elif must_pass and msg != GATE_OK:
                status = "GATE-NOT-GREEN"
                problems.append(f"{label}/{path.name}: solution gate {msg} ({score})")
            elif (not must_pass) and msg == GATE_OK:
                status = "STUB-SOLVES-ITSELF"
                problems.append(f"{label}/{path.name}: student copy passes "
                                f"({score}) -- TODO stubs are not stubs")
            rows.append((label, path.name, score, f"{dt:5.1f}s", status))
            print(f"  [{status:<18}] {label:<8} {path.name:<44} {score:>6}  {dt:5.1f}s")

    print()
    if problems:
        print(f"FAILED: {len(problems)} problem(s)")
        for p in problems:
            print("  -", p)
        return 1
    print(f"OK: {len(rows)} notebooks executed, all contracts satisfied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
