#!/usr/bin/env python3
"""Assemble the self-contained pynq_deployment/ package.

Copies (never moves) the single sources of truth into the deployment folder:
    rtl/src, rtl/constraints, rtl/vivado/build.*   -> pynq_deployment/rtl/
    src/p34hdc                                     -> pynq_deployment/python/p34hdc
and generates the demonstration data:
    data/factory_model_D<D>.npz   factory model for every supported dimension
    data/quantizer.json           feature quantiser (fitted on the 4 training subjects)
    data/demo_user.npz            held-out subject: labelled adaptation + test windows,
                                  plus a raw envelope snippet for the PS-side pipeline demo
    MANIFEST.json                 sha256 of every file + what is / is not included

The overlay (.bit/.hwh) is NOT produced here: it needs Vivado (rtl/vivado/build.tcl).

Demo data derives from the HDC-EMG dataset (GPLv3, Rahimi et al.): forearm
gestures, a PROXY.  Keep it local; do not redistribute without GPL compliance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments"))
DEP = ROOT / "pynq_deployment"
DEMO_SUBJECT = 2          # S3: large cross-subject gap, so adaptation is clearly visible
DIMS = [1000, 2000, 4000, 6000, 8000, 10000]


def copy_tree(src: Path, dst: Path, patterns=("*",)) -> int:
    if dst.exists():
        shutil.rmtree(dst)
    n = 0
    for pat in patterns:
        for p in src.rglob(pat):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                out = dst / p.relative_to(src)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, out)
                n += 1
    return n


def sync_sources() -> dict:
    n = {"rtl/src": copy_tree(ROOT / "rtl" / "src", DEP / "rtl" / "src", ("*.v",)),
         "rtl/constraints": copy_tree(ROOT / "rtl" / "constraints", DEP / "rtl" / "constraints", ("*.xdc",)),
         "rtl/testbench": copy_tree(ROOT / "rtl" / "testbench", DEP / "rtl" / "testbench", ("*.v",)),
         "python/p34hdc": copy_tree(ROOT / "src" / "p34hdc", DEP / "python" / "p34hdc", ("*.py",))}
    viv = DEP / "rtl" / "vivado"
    viv.mkdir(parents=True, exist_ok=True)
    for f in ("build.tcl", "build.bat", "build.sh", "pynq_z2_ps7_preset.tcl"):
        shutil.copy2(ROOT / "rtl" / "vivado" / f, viv / f)
    n["rtl/vivado"] = 4
    docs = DEP / "docs"
    docs.mkdir(exist_ok=True)
    for f in ("REGISTER_MAP.md", "TROUBLESHOOTING.md", "HDC_SPECIFICATION.md", "BOARD_VALIDATION_TASKS.md"):
        shutil.copy2(ROOT / "docs" / f, docs / f)
    n["docs"] = 4
    return n


def build_data() -> dict:
    import common as C
    from p34hdc.classification.models import to_device_model, train_generic_wide
    from p34hdc.acquisition.loaders import load_hdc_emg
    from p34hdc.hdc.core import Encoder

    data = DEP / "data"
    data.mkdir(parents=True, exist_ok=True)
    from p34hdc.evaluation.protocol import write_split_manifest
    write_split_manifest(C.subjects())
    f = C.loso_folds("target")[DEMO_SUBJECT]
    f.quantizer.save(data / "quantizer.json")
    info = {"subject": f.subject, "task": "target (label 2 = event, everything else = non-event)", "models": {}}
    for D in DIMS:
        cfg = C.hdc_config(D, "target")
        Qtr = C.encode_chunked(Encoder(cfg), f.Ltr)
        m = to_device_model(cfg, train_generic_wide(Qtr, f.ytr, 2), C.INIT_MAG)
        m.save(data / f"factory_model_D{D}.npz")
        info["models"][D] = {"max_abs_acc": int(np.abs(m.acc).max()), "n_train_windows": int(len(f.ytr))}
    pool, test = np.flatnonzero(f.is_adapt), np.flatnonzero(~f.is_adapt)
    rng = np.random.default_rng(34)
    pool, test = rng.permutation(pool), rng.permutation(test)
    # raw snippet for the PS-side pipeline demonstration (first 6 s of the subject)
    rec = load_hdc_emg()[DEMO_SUBJECT]
    n_raw = int(6 * rec.fs)
    np.savez_compressed(
        data / "demo_user.npz",
        adapt_levels=f.Lte[pool].astype(np.uint8), adapt_labels=f.yte[pool].astype(np.uint8),
        test_levels=f.Lte[test].astype(np.uint8), test_labels=f.yte[test].astype(np.uint8),
        test_features=f.Xte[test].astype(np.float32),
        raw_snippet=rec.data[:n_raw].astype(np.float32), raw_fs=np.float32(rec.fs),
        frame_len=np.int32(50), n_frames=np.int32(4), hop_s=np.float32(f.hop_s), window_s=np.float32(f.window_s))
    info.update(n_adapt_windows=int(len(pool)), n_test_windows=int(len(test)),
                adapt_class_counts=np.bincount(f.yte[pool]).tolist(), test_class_counts=np.bincount(f.yte[test]).tolist())
    return info


def manifest(sync: dict, data: dict) -> None:
    files = {}
    for p in sorted(DEP.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.json" and "__pycache__" not in p.parts and ".ipynb_checkpoints" not in p.parts:
            files[p.relative_to(DEP).as_posix()] = {"bytes": p.stat().st_size,
                                                    "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
    bit = DEP / "overlay" / "hdc_bruxism.bit"
    hwh = DEP / "overlay" / "hdc_bruxism.hwh"
    man = {"package": "P34 HDC sleep-bruxism accelerator - PYNQ-Z2 deployment",
           "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
           "overlay_bitstream_present": bit.exists(), "overlay_hwh_present": hwh.exists(),
           "overlay_note": ("present" if bit.exists() and hwh.exists() else
                            "NOT PRESENT - generate with Vivado: rtl/vivado/build.tcl (see START_HERE_PYNQ.md step 2)"),
           "synced_sources": sync, "demo_data": data,
           "demo_data_note": "Derived from HDC-EMG (GPLv3): forearm gestures used as a proxy. Not bruxism data.",
           "files": files}
    (DEP / "MANIFEST.json").write_text(json.dumps(man, indent=1), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-data", action="store_true", help="only sync sources")
    a = ap.parse_args()
    s = sync_sources()
    print("synced:", s)
    d = {} if a.no_data else build_data()
    if d:
        print("demo data:", {k: v for k, v in d.items() if k != "models"})
    manifest(s, d)
    print("wrote pynq_deployment/MANIFEST.json")
