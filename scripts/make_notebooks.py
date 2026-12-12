#!/usr/bin/env python3
"""Generate the PYNQ notebooks (plain JSON, no jupyter dependency).

Every notebook runs unchanged in two places:
    * on the PYNQ-Z2  (pynq importable + overlay present) -> real programmable logic
    * on a laptop                                          -> bit-exact software emulator
tests/test_notebooks.py executes all code cells against the emulator.
"""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "pynq_deployment" / "notebooks"

SETUP = '''import sys, json, time
import numpy as np
sys.path.insert(0, "../drivers")
from hdc_bruxism import HdcBruxism
from p34hdc.hdc.core import HDCConfig, HDCModel
from pathlib import Path

BITFILE = Path("../overlay/hdc_bruxism.bit")
try:
    import pynq                                    # only exists on the board
    ON_BOARD = BITFILE.exists()
    if not ON_BOARD:
        print("pynq found but", BITFILE, "is missing -> build it with Vivado (START_HERE_PYNQ.md, step 2)")
except ImportError:
    ON_BOARD = False

if ON_BOARD:
    hdc = HdcBruxism.from_overlay(str(BITFILE))
else:
    hdc = HdcBruxism.emulated(HDCConfig(D=2000, n_feat=8, n_frames=4, n_class=2))
    print("*** NO BOARD: running on the bit-exact SOFTWARE EMULATOR. Nothing below is a hardware result. ***")
cfg = hdc.cfg
print("backend :", hdc.bus.name)
print("config  :", cfg)'''

METRICS = '''def metrics(y_true, y_pred):
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    tp = int(((y_true == 1) & (y_pred == 1)).sum()); fn = int(((y_true == 1) & (y_pred == 0)).sum())
    fp = int(((y_true == 0) & (y_pred == 1)).sum()); tn = int(((y_true == 0) & (y_pred == 0)).sum())
    sens = tp / max(tp + fn, 1); spec = tn / max(tn + fp, 1)
    return {"sensitivity": round(sens, 4), "specificity": round(spec, 4),
            "balanced_accuracy": round((sens + spec) / 2, 4), "accuracy": round((tp + tn) / len(y_true), 4),
            "tp": tp, "fn": fn, "fp": fp, "tn": tn}

demo = np.load("../data/demo_user.npz")
factory_file = f"../data/factory_model_D{cfg.D}.npz"
print("demo windows: adapt", demo["adapt_levels"].shape, " test", demo["test_levels"].shape)
print("NOTE: demo data is forearm-gesture EMG (HDC-EMG), a proxy. It is not sleep-bruxism data.")'''

NB = {}

NB["01_hardware_self_test.ipynb"] = [
    ("md", "# 01 - Hardware self-test\n\nLoads the overlay and verifies the accelerator against the bit-exact software model:\n"
           "identification, LFSR item memory, inference, both on-device learning modes, counter saturation, model "
           "read-back, restore, reset and re-seeding.\n\n**The self-test erases the model stored in the FPGA.**\n\n"
           "Without a board the same cells run on the software emulator (clearly marked)."),
    ("code", SETUP),
    ("code", 'print("status:", hdc.status())\nprint("stats :", hdc.stats())'),
    ("code", 'report = hdc.self_test(n_win=8)\nassert report["passed"], report'),
    ("code", 'print(json.dumps(report["scenario"], indent=1))\n'
             'print("\\nSELF-TEST PASSED on:", report["backend"])'),
]

NB["02_model_init_and_inference.ipynb"] = [
    ("md", "# 02 - Model initialisation and inference\n\n1. load the factory model into the FPGA (AXI-Lite restore path)\n"
           "2. run the PS-side pipeline on a raw EMG snippet: frames -> features -> quantised levels\n"
           "3. stream windows through the AXI DMA and read predictions\n"
           "4. cross-check every prediction against the software reference"),
    ("code", SETUP),
    ("code", METRICS),
    ("md", "## 1. Load the factory model\nThe factory model was trained on four other subjects on a PC. "
           "Only the signed accumulators are written; the FPGA thresholds the binary prototypes itself."),
    ("code", 'hdc.set_learning(False)\nhdc.load_model(factory_file)\n'
             'acc = hdc.read_accumulators(); proto = hdc.read_prototypes()\n'
             'ref = HDCModel.load(factory_file)\n'
             'assert (acc == ref.acc).all() and (proto == ref.proto).all()\n'
             'print("factory model loaded and read back correctly:", acc.shape, "accumulators,", proto.shape, "prototype bits")'),
    ("md", "## 2. PS-side pipeline: raw EMG -> features -> levels\n`raw_snippet` is a 6 s envelope recording (4 channels, 500 Hz)."),
    ("code", 'from p34hdc.features.emg_features import Quantizer, make_windows, ENVELOPE_FEATURES\n'
             'qz = Quantizer.load("../data/quantizer.json")\n'
             'ws = make_windows(demo["raw_snippet"], None, float(demo["raw_fs"]), frame_len=int(demo["frame_len"]),\n'
             '                  n_frames=int(demo["n_frames"]), hop_frames=1, kinds=ENVELOPE_FEATURES)\n'
             'levels_live = qz.transform(ws.X)\n'
             'print("windows from the raw snippet:", ws.X.shape, "-> levels", levels_live.shape, "range", levels_live.min(), "..", levels_live.max())\n'
             'pred_live, best, second = hdc.infer(levels_live)\n'
             'print("predictions:", pred_live.tolist())\nprint("margin (second-best - best):", (second - best).tolist()[:12], "...")'),
    ("md", "## 3. Inference on the held-out test windows"),
    ("code", 'L_test, y_test = demo["test_levels"].astype(int), demo["test_labels"].astype(int)\n'
             't0 = time.time(); pred, best, second = hdc.infer(L_test); dt = time.time() - t0\n'
             'print(f"{len(pred)} windows in {dt*1e3:.1f} ms ({dt/len(pred)*1e6:.0f} us/window incl. Python + DMA overhead)")\n'
             'm_factory = metrics(y_test, pred); print("factory model on this user:", m_factory)'),
    ("md", "## 4. Bit-exact cross-check against the software reference"),
    ("code", 'ref_pred = ref.predict(L_test)\nassert (pred == ref_pred).all(), "hardware and software predictions differ"\n'
             'print("all", len(pred), "predictions identical to the software reference")\nprint("device stats:", hdc.stats())'),
]

NB["03_on_device_personalisation.ipynb"] = [
    ("md", "# 03 - On-device personalisation\n\nA new user supplies a few labelled windows. They are streamed with "
           "`learn=1`; **the class accumulators and prototypes are updated inside the FPGA**. The host never "
           "computes a prototype.\n\nSteps: factory model -> predictions before -> on-device learning -> predictions "
           "after -> model read-back -> save / reset / restore."),
    ("code", SETUP),
    ("code", METRICS),
    ("code", 'L_test, y_test = demo["test_levels"].astype(int), demo["test_labels"].astype(int)\n'
             'L_pool, y_pool = demo["adapt_levels"].astype(int), demo["adapt_labels"].astype(int)\n'
             'hdc.set_learning(False); hdc.load_model(factory_file); hdc.clear_stats()\n'
             'proto_before = hdc.read_prototypes(); acc_before = hdc.read_accumulators()\n'
             'pred_before, _, _ = hdc.infer(L_test)\nm_before = metrics(y_test, pred_before); print("BEFORE adaptation:", m_before)'),
    ("md", "## Pick k labelled examples per class and learn on the device\n"
           "`mode=1`: error-driven with margin (update on a wrong or low-margin prediction); step = `1 << shift`."),
    ("code", 'K, EPOCHS, SHIFT, MODE = 10, 3, 2, 1\nMARGIN = int(round(0.02 * cfg.D))\n'
             'idx0, idx1 = np.flatnonzero(y_pool == 0)[:K], np.flatnonzero(y_pool == 1)[:K]\n'
             'idx = np.ravel(np.column_stack([idx0, idx1]))          # interleave the two classes\n'
             'L_k, y_k = L_pool[idx], y_pool[idx]\n'
             'hdc.set_learning(True, mode=MODE, shift=SHIFT, margin_thr=MARGIN)\n'
             'n0 = hdc.stats()["n_updates"]\n'
             't0 = time.time(); hdc.learn(L_k, y_k, epochs=EPOCHS); dt = time.time() - t0\n'
             'hdc.set_learning(False)\n'
             'n_upd = hdc.stats()["n_updates"] - n0\n'
             'print(f"streamed {len(y_k)} labelled windows x {EPOCHS} passes in {dt*1e3:.1f} ms -> {n_upd} accumulator update passes in the PL")'),
    ("md", "## Predictions after adaptation"),
    ("code", 'pred_after, _, _ = hdc.infer(L_test)\nm_after = metrics(y_test, pred_after)\n'
             'print("BEFORE:", m_before)\nprint("AFTER :", m_after)\n'
             'print("predictions changed:", int((pred_before != pred_after).sum()), "of", len(y_test))'),
    ("md", "## Proof that the model inside the FPGA changed"),
    ("code", 'proto_after = hdc.read_prototypes(); acc_after = hdc.read_accumulators()\n'
             'print("prototype bits flipped per class :", (proto_before != proto_after).sum(axis=1).tolist())\n'
             'print("accumulators changed per class   :", (acc_before != acc_after).sum(axis=1).tolist())\n'
             'assert n_upd > 0 and (acc_before != acc_after).any()'),
    ("md", "## Cross-check: the software reference applies the same update rule to the same windows"),
    ("code", 'ref = HDCModel.load(factory_file)\n'
             'for _ in range(EPOCHS):\n    for lv, lab in zip(L_k, y_k):\n'
             '        ref.step(lv, int(lab), learn=True, mode=MODE, shift=SHIFT, margin_thr=MARGIN)\n'
             'assert (acc_after == ref.acc).all(), "FPGA model differs from the reference"\n'
             'assert (pred_after == ref.predict(L_test)).all()\n'
             'print("FPGA accumulators and predictions are bit-identical to the software reference")'),
    ("md", "## Save, reset, restore"),
    ("code", 'hdc.save_model("user_model.npz")\nhdc.reset_model()\n'
             'assert not hdc.read_accumulators().any()\npred_reset, _, _ = hdc.infer(L_test)\n'
             'print("after MODEL_RESET :", metrics(y_test, pred_reset))\n'
             'hdc.load_model("user_model.npz")\npred_restored, _, _ = hdc.infer(L_test)\n'
             'assert (pred_restored == pred_after).all()\nprint("after restore     :", metrics(y_test, pred_restored), "(identical to the adapted model)")'),
]

NB["04_benchmark.ipynb"] = [
    ("md", "# 04 - Latency / throughput benchmark\n\nMeasures, **on the board**:\n"
           "* PL latency per window from the `LAST_CYCLES` register (cycles x the real FCLK frequency)\n"
           "* end-to-end throughput including Python + AXI-DMA overhead\n"
           "* the software reference running on the Zynq Cortex-A9 (NumPy)\n\n"
           "and writes `board_measurements.json`. On a laptop it only exercises the code path and writes nothing.\n\n"
           "Power / energy needs an external meter (see `docs/BOARD_VALIDATION_TASKS.md`); enter readings by hand below."),
    ("code", SETUP),
    ("code", 'rng = np.random.default_rng(0)\nN = 512 if ON_BOARD else 64\n'
             'L = rng.integers(0, cfg.n_levels, (N, cfg.n_frames, cfg.n_feat))\n'
             'hdc.set_learning(False); hdc.reset_model(); hdc.clear_stats()\n'
             'hdc.infer(L[:8])                                   # warm-up\n'
             't0 = time.perf_counter(); hdc.infer(L); t_hw = (time.perf_counter() - t0) / N\n'
             'cycles_infer = hdc.stats()["last_cycles"]\n'
             'hdc.set_learning(True, mode=0, shift=0)\nhdc.learn(L[:4], [0, 1, 0, 1]); cycles_learn = hdc.stats()["last_cycles"]\n'
             'hdc.set_learning(False); hdc.reset_model()\n'
             'print("cycles per inference window        :", cycles_infer)\nprint("cycles per learning window (1 pass):", cycles_learn)'),
    ("code", 'if ON_BOARD:\n    from pynq import Clocks\n    fclk_mhz = float(Clocks.fclk0_mhz)\nelse:\n    fclk_mhz = None\n'
             'model = HDCModel(cfg)\nt0 = time.perf_counter()\nfor i in range(min(N, 64)):\n    model.step(L[i])\n'
             't_sw = (time.perf_counter() - t0) / min(N, 64)\n'
             'res = {"backend": hdc.bus.name, "D": cfg.D, "n_windows": N, "fclk_mhz": fclk_mhz,\n'
             '       "cycles_inference": cycles_infer, "cycles_learning_1pass": cycles_learn,\n'
             '       "pl_latency_us": None if fclk_mhz is None else cycles_infer / fclk_mhz,\n'
             '       "end_to_end_us_per_window_incl_dma_python": t_hw * 1e6,\n'
             '       "software_reference_us_per_window_on_this_cpu": t_sw * 1e6}\n'
             'print(json.dumps(res, indent=1))'),
    ("md", "## Optional: power readings (manual)\nMeasure board input power with a USB/DC power meter while idle and "
           "while the loop above runs continuously, then fill in the two numbers. Leave `None` if not measured."),
    ("code", 'P_IDLE_W, P_ACTIVE_W = None, None        # <- enter measured values in watts\n'
             'res["power_idle_w_measured"] = P_IDLE_W\nres["power_active_w_measured"] = P_ACTIVE_W\n'
             'if ON_BOARD:\n    Path("board_measurements.json").write_text(json.dumps(res, indent=1))\n'
             '    print("wrote board_measurements.json - copy it to results/board_measurements.json on the laptop")\n'
             'else:\n    print("laptop run: nothing written (no hardware measurement was made)")'),
]


def cell(kind: str, src: str) -> dict:
    lines = src.split("\n")
    source = [ln + "\n" for ln in lines[:-1]] + [lines[-1]]
    if kind == "md":
        return {"cell_type": "markdown", "metadata": {}, "source": source}
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": source}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, cells in NB.items():
        nb = {"cells": [cell(k, s) for k, s in cells],
              "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                           "language_info": {"name": "python"}},
              "nbformat": 4, "nbformat_minor": 5}
        (OUT / name).write_text(json.dumps(nb, indent=1), encoding="utf-8")
        print("wrote", (OUT / name).relative_to(OUT.parents[1]))


if __name__ == "__main__":
    main()
