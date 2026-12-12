#!/usr/bin/env python3
"""Detect tools, packages, datasets and hardware.  Nothing is assumed to be installed.

Exit code 0 when the CPU-only laptop workflow can run; optional items are reported
with the exact consequence of their absence.
"""
from __future__ import annotations

import importlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

REQUIRED = ["numpy", "scipy", "sklearn", "matplotlib"]
OPTIONAL = {"mne": "EDF reading (CAP Sleep inspection / demos)", "pytest": "automated tests",
            "pynq": "only exists on the PYNQ board; absence on a laptop is normal"}


def pkg(name):
    try:
        m = importlib.import_module(name)
        return getattr(m, "__version__", "installed")
    except Exception:                                   # noqa: BLE001
        return None


def tool(name):
    return shutil.which(name)


def questa_usable() -> str:
    if not tool("vsim"):
        return "not found"
    try:
        r = subprocess.run(["vsim", "-c", "-do", "quit -f"], capture_output=True, text=True, timeout=60,
                           cwd=str(ROOT / "build") if (ROOT / "build").exists() else None)
        return "found, but NO LICENCE (cannot simulate)" if "licens" in (r.stdout + r.stderr).lower() and r.returncode else "usable"
    except Exception:                                   # noqa: BLE001
        return "found, not runnable"


def main() -> int:
    from p34hdc.hdc import rtl_sim

    rep = {"python": platform.python_version(), "platform": platform.platform(), "packages": {}, "tools": {},
           "datasets": {}, "deliverables": {}}
    ok = sys.version_info >= (3, 9)
    print(f"Python {rep['python']} on {rep['platform']}  {'OK' if ok else 'TOO OLD (need >= 3.9)'}")
    print("\nPython packages")
    for p in REQUIRED:
        v = pkg(p)
        rep["packages"][p] = v
        ok &= v is not None
        print(f"  [{'ok' if v else 'MISSING'}] {p:12s} {v or '-> pip install -r environment/requirements.txt'}")
    for p, why in OPTIONAL.items():
        v = pkg(p)
        rep["packages"][p] = v
        print(f"  [{'ok' if v else '--'}] {p:12s} {v or 'not installed: ' + why}")

    print("\nHardware tools")
    sim = rtl_sim.simulator_description()
    rep["tools"]["rtl_simulator"] = sim
    print(f"  RTL simulator : {sim}")
    viv = tool("vivado")
    if not viv:                                  # installed but not on PATH?
        for base in (Path("C:/Xilinx/Vivado"), Path("/tools/Xilinx/Vivado"), Path("/opt/Xilinx/Vivado")):
            if base.is_dir():
                found = sorted((d for d in base.iterdir() if (d / "bin").is_dir()), reverse=True)
                if found:
                    viv = f"{found[0]} (not on PATH; rtl/vivado/build.bat and the scripts find it)"
                    break
    rep["tools"]["vivado"] = viv
    print(f"  Vivado        : {viv or 'NOT FOUND -> no bitstream, no timing/utilisation/power reports (rtl/vivado/build.tcl is ready)'}")
    for t, why in (("verilator", "lint (rtl/testbench/run_lint.sh)"), ("yosys", "resource estimate (E6)")):
        native = tool(t)
        wsl = None
        s = rtl_sim.find_simulator()
        if not native and s and s["kind"] == "wsl":
            r = subprocess.run(s["prefix"] + ["sh", "-c", f"command -v {t}"], capture_output=True, text=True)
            wsl = r.stdout.strip() or None
        rep["tools"][t] = native or (f"WSL:{wsl}" if wsl else None)
        print(f"  {t:13s} : {rep['tools'][t] or 'not found -> skipped: ' + why}")
    q = questa_usable()
    rep["tools"]["questa_modelsim"] = q
    print(f"  Questa/ModelSim: {q} (not required)")
    print(f"  MATLAB        : {tool('matlab') or 'not found'} (not required)")

    print("\nDatasets")
    from p34hdc.acquisition import loaders as L
    emg = L.HDC_EMG_MAT.exists()
    cap = sorted(p.name for p in L.CAP_DIR.glob("*.edf")) if L.CAP_DIR.exists() else []
    brux = L.find_bruxsense()
    rep["datasets"] = {"hdc_emg": emg, "capslpdb_edf": cap, "bruxsense": brux["available"]}
    print(f"  HDC-EMG (proxy, required for experiments): {'present' if emg else 'MISSING -> git clone https://github.com/abbas-rahimi/HDC-EMG upstream/HDC-EMG'}")
    print(f"  CAP Sleep EDF files: {cap or 'none -> python datasets/download_scripts/download_capslpdb.py'}")
    print(f"  BruxSense (private lab data): {'present' if brux['available'] else 'NOT AVAILABLE -> see datasets/README.md'}")

    print("\nDeliverables")
    bit = (ROOT / "pynq_deployment" / "overlay" / "hdc_bruxism.bit").exists()
    rep["deliverables"]["bitstream"] = bit
    info = ROOT / "pynq_deployment" / "overlay" / "BUILD_INFO.txt"
    detail = (" | " + info.read_text().splitlines()[2].strip()) if bit and info.exists() else ""
    print(f"  PYNQ overlay bitstream: {'present' + detail if bit else 'NOT GENERATED (needs Vivado)'}")
    print(f"  Physical PYNQ-Z2 board: {'this machine IS a PYNQ board' if rep['packages']['pynq'] else 'not connected / not required for the laptop workflow'}")

    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "logs" / "environment_check.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(f"\nLaptop CPU workflow: {'READY' if ok and emg else 'NOT READY (see MISSING items above)'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
