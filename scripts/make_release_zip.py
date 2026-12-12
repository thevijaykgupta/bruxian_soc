#!/usr/bin/env python3
"""Create P34_PYNQ2_FINAL_DEPLOYMENT.zip from pynq_deployment/ and verify it.

Refuses to package unless the overlay verification passes.  Writes a .sha256
file next to the ZIP and re-reads the archive (CRC test + manifest comparison).
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEP = ROOT / "pynq_deployment"
ZIP = ROOT / "P34_PYNQ2_FINAL_DEPLOYMENT.zip"
JUNK_DIRS = {"__pycache__", ".ipynb_checkpoints"}
JUNK_FILES = {"user_model.npz", "board_measurements.json"}


def main() -> int:
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_overlay.py")], capture_output=True, text=True)
    if r.returncode != 0 or "OVERLAY VERIFICATION PASSED" not in r.stdout:
        print(r.stdout[-2000:])
        print("ABORTED: overlay verification failed; no ZIP written")
        return 1
    shutil.copy2(ROOT / "PYNQ_DEPLOYMENT_GUIDE.md", DEP / "PYNQ_DEPLOYMENT_GUIDE.md")
    for p in list(DEP.rglob("*")):
        if p.is_dir() and p.name in JUNK_DIRS:
            shutil.rmtree(p)
        elif p.is_file() and (p.name in JUNK_FILES or p.suffix == ".pyc"):
            p.unlink()
    allowed_overlay = {"hdc_bruxism.bit", "hdc_bruxism.hwh", "BUILD_INFO.txt"}
    extra = [p.name for p in (DEP / "overlay").iterdir() if p.name not in allowed_overlay]
    if extra:
        print("ABORTED: unexpected files in overlay/:", extra)
        return 1
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_pynq_package.py"), "--no-data"], check=True,
                   capture_output=True)                        # re-sync sources + rewrite MANIFEST.json
    man = json.loads((DEP / "MANIFEST.json").read_text())
    data = sorted(p.name for p in (DEP / "data").iterdir())
    files = sorted(p for p in DEP.rglob("*") if p.is_file())
    ZIP.unlink(missing_ok=True)
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            z.write(p, Path("pynq_deployment") / p.relative_to(DEP))
    with zipfile.ZipFile(ZIP) as z:
        bad = z.testzip()
        names = set(z.namelist())
        mism = [k for k, v in man["files"].items()
                if hashlib.sha256(z.read("pynq_deployment/" + k)).hexdigest() != v["sha256"]]
    required = ["overlay/hdc_bruxism.bit", "overlay/hdc_bruxism.hwh", "overlay/BUILD_INFO.txt",
                "drivers/hdc_bruxism.py", "START_HERE_PYNQ.md", "PYNQ_DEPLOYMENT_GUIDE.md", "MANIFEST.json",
                "docs/REGISTER_MAP.md", "docs/TROUBLESHOOTING.md", "data/demo_user.npz", "data/quantizer.json",
                "data/factory_model_D2000.npz", "python/p34hdc/hdc/core.py", "rtl/src/hdc_bruxism_top.v",
                "rtl/vivado/build.tcl", "rtl/vivado/pynq_z2_ps7_preset.tcl"] + \
               [f"notebooks/{n}" for n in ("01_hardware_self_test.ipynb", "02_model_init_and_inference.ipynb",
                                           "03_on_device_personalisation.ipynb", "04_benchmark.ipynb")]
    missing = [f for f in required if "pynq_deployment/" + f not in names]
    digest = hashlib.sha256(ZIP.read_bytes()).hexdigest()
    (ROOT / (ZIP.name + ".sha256")).write_text(f"{digest}  {ZIP.name}\n", encoding="ascii")
    ok = bad is None and not mism and not missing and man["overlay_bitstream_present"] and man["overlay_hwh_present"]
    print(f"zip: {ZIP}  {ZIP.stat().st_size} bytes  {len(files)} files")
    print(f"sha256: {digest}")
    print(f"crc test: {'ok' if bad is None else bad} | manifest mismatches: {mism} | missing required: {missing}")
    print(f"data files: {data}")
    print("RELEASE ZIP", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
