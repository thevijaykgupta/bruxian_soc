#!/usr/bin/env python3
"""One-command laptop workflow.

    python scripts/run_all.py --quick     # ~5 min smoke run (reduced experiments)
    python scripts/run_all.py             # everything (~1.5 h; RTL sim + Yosys if available)
    python scripts/run_all.py --only tests e3

Steps: env, inspect, demo, tests, lint, e1, e2, e3, e4, e5, e6, package, overlay
(the slow post-implementation netlist simulation is separate: scripts/run_postimpl_sim.py)
Each step's console output is saved in logs/run_all/<step>.log; a step that needs a
missing tool is skipped with the reason, never silently.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
PY = [sys.executable, "-W", "ignore"]


def steps(quick: bool) -> dict:
    q = ["--quick"] if quick else []
    return {
        "env":     PY + ["scripts/check_environment.py"],
        "inspect": PY + ["scripts/inspect_datasets.py"],
        "demo":    PY + ["scripts/demo_signal_processing.py"],
        "tests":   PY + ["-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-rs"]
                   + (["--deselect", "tests/test_rtl_equivalence.py"] if quick else []),
        "lint":    "LINT",
        "e1":      PY + ["experiments/dimension_sweep/run.py"] + q,
        "e3":      PY + ["experiments/adaptation/run.py"] + q,
        "e4":      PY + ["experiments/robustness/run.py"] + q,
        "e5":      PY + ["experiments/baselines/run.py"],
        "e2":      PY + ["experiments/hardware_benchmarks/run_sw_vs_rtl.py"] + q,
        "e6":      PY + ["experiments/hardware_benchmarks/run_hw_analysis.py"] + q,
        "package": PY + ["scripts/build_pynq_package.py"],
        "overlay": PY + ["scripts/verify_overlay.py"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", nargs="+")
    a = ap.parse_args()
    from p34hdc.hdc import rtl_sim

    logdir = ROOT / "logs" / "run_all"
    logdir.mkdir(parents=True, exist_ok=True)
    summary = []
    for name, cmd in steps(a.quick).items():
        if a.only and name not in a.only:
            continue
        if cmd == "LINT":
            sim = rtl_sim.find_simulator()
            if sim is None:
                summary.append((name, "SKIPPED (no simulator/verilator)", 0))
                continue
            cmd = sim["prefix"] + ["bash", "rtl/testbench/run_lint.sh"]
        t0 = time.time()
        print(f"=== {name}: {' '.join(str(c) for c in cmd[-3:])}", flush=True)
        with (logdir / f"{name}.log").open("w", encoding="utf-8", errors="replace") as fh:
            r = subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
        tail = (logdir / f"{name}.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:]
        status = "ok" if r.returncode == 0 else f"FAILED (exit {r.returncode})"
        summary.append((name, status + (f" | {tail[0][:90]}" if tail else ""), time.time() - t0))
        print(f"    {status} in {time.time() - t0:.0f} s", flush=True)
    print("\nSUMMARY")
    for n, s, t in summary:
        print(f"  {n:8s} {t:6.0f} s  {s}")
    return 1 if any("FAILED" in s for _, s, _ in summary) else 0


if __name__ == "__main__":
    sys.exit(main())
