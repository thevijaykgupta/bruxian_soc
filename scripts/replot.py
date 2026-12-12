#!/usr/bin/env python3
"""Regenerate every experiment figure from the saved full-run JSON files (no recomputation)."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
JOBS = [("dimension_sweep/run.py", "E1_dimension_sweep.json"), ("adaptation/run.py", "E3_personalisation.json"),
        ("robustness/run.py", "E4_bitflip_robustness.json"), ("baselines/run.py", "E5_baseline_comparison.json"),
        ("hardware_benchmarks/run_hw_analysis.py", "E6_hardware_analysis.json")]
for script, res in JOBS:
    path = ROOT / "results" / res
    if not path.exists():
        print("missing", res, "- run the experiment first")
        continue
    spec = importlib.util.spec_from_file_location("exp_" + Path(script).parent.name + Path(script).stem,
                                                  ROOT / "experiments" / script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.plot(json.loads(path.read_text(encoding="utf-8")))
