"""E2 - software HDC versus the FPGA design (RTL simulation) on real EMG-derived windows.

The complete personalisation flow is executed by the RTL in simulation:
    1. restore the factory model through the AXI-Lite ACC_WRITE path
    2. infer test windows of a held-out subject          (before adaptation)
    3. enable learning; stream k labelled windows/class, 3 passes  -> updates happen in the RTL
    4. disable learning; infer the same test windows      (after adaptation)
    5. read the complete model (accumulators + prototypes) back
and compared with (a) the register-level emulator and (b) the plain HDCModel
reference used by every software experiment.

IMPORTANT: this is RTL *simulation* (Icarus Verilog).  No bitstream was built
and nothing here is a measurement on a PYNQ-Z2.  Latency numbers are cycle
counts from simulation multiplied by an ASSUMED clock period.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common as C                                              # noqa: E402
from p34hdc.classification.models import to_device_model, train_generic_wide  # noqa: E402
from p34hdc.hdc import regmodel as rm                           # noqa: E402
from p34hdc.hdc import rtl_sim, scenarios                       # noqa: E402
from p34hdc.hdc.core import Encoder                             # noqa: E402
from p34hdc.learning.personalize import AdaptConfig, adapt, pick_k_per_class  # noqa: E402

ADAPT = AdaptConfig()
K = 10


def build_case(D: int, subject_idx: int, n_test: int):
    task = "target"
    cfg = C.hdc_config(D, task)
    enc = Encoder(cfg)
    f = C.loso_folds(task)[subject_idx]
    Qtr = C.encode_chunked(enc, f.Ltr)
    factory = to_device_model(cfg, train_generic_wide(Qtr, f.ytr, 2), C.INIT_MAG)
    rng = np.random.default_rng(D + subject_idx)
    pool, test = np.flatnonzero(f.is_adapt), np.flatnonzero(~f.is_adapt)
    idx = pool[pick_k_per_class(f.yte[pool], K, rng)]
    # class-balanced test subset so both classes are exercised
    tsel = np.concatenate([rng.permutation(test[f.yte[test] == c])[: n_test // 2] for c in (0, 1)])
    tsel = rng.permutation(tsel)
    return cfg, enc, f, factory, idx, tsel


def build_ops(cfg, f, factory, idx, tsel):
    ops = [("Q",)]
    for c in range(cfg.n_class):                                   # 1. restore factory model
        for w in range(cfg.n_words):
            ops += scenarios.ops_write_acc_word(cfg, c, w, factory.acc[c, w * cfg.W:(w + 1) * cfg.W])
    done = 0

    def send(levels, labels=None, learn=False):
        nonlocal done
        ops.extend(scenarios.ops_send_windows(cfg, levels, labels, None if labels is None else [learn] * len(levels)))
        done += len(levels)
        ops.extend([("N", done), ("Q",)])

    send(f.Lte[tsel])                                              # 2. before
    ops.append(("R", rm.REG_LAST_CYCLES))
    ops.append(("W", rm.REG_MARGIN, ADAPT.margin_thr(cfg.D)))      # 3. adapt in the PL
    ops.append(("W", rm.REG_CTRL, rm.ctrl_word(True, ADAPT.mode, ADAPT.shift)))
    for _ in range(ADAPT.epochs):
        send(f.Lte[idx], f.yte[idx], True)
    ops += [("R", rm.REG_N_UPDATES), ("R", rm.REG_LAST_CYCLES)]
    ops.append(("W", rm.REG_CTRL, 0))
    send(f.Lte[tsel])                                              # 4. after
    ops.append(("R", rm.REG_N_WINDOWS))
    ops += scenarios.ops_read_model(cfg)                           # 5. full model read-back
    return ops


def run_case(D, subject_idx, n_test):
    cfg, enc, f, factory, idx, tsel = build_case(D, subject_idx, n_test)
    ops = build_ops(cfg, f, factory, idx, tsel)
    emu = rtl_sim.run_emulator(cfg, ops)
    t0 = time.time()
    rtl = rtl_sim.run_rtl(cfg, ops, rtl_sim.PROJECT_ROOT / "build" / "rtl_sim", f"e2_D{D}")
    sim_s = time.time() - t0

    n_t, n_a = len(tsel), len(idx) * ADAPT.epochs
    rtl_res = np.array([o[0] for o in rtl["outs"]], dtype=np.uint32)
    pred_rtl = (rtl_res >> 28).astype(int)
    before_rtl, after_rtl = pred_rtl[:n_t], pred_rtl[n_t + n_a:]

    # independent reference path used by the software experiments
    Qte = C.encode_chunked(enc, f.Lte)
    before_ref = factory.predict_hv(Qte[tsel])
    adapted = adapt(factory, Qte[idx], f.yte[idx], ADAPT)
    after_ref = adapted.predict_hv(Qte[tsel])
    acc_emu = emu["emulator"].model.acc

    reads_equal = rtl["reads"] == emu["reads"]
    outs_equal = [o[0] for o in rtl["outs"]] == [o[0] for o in emu["outs"]]
    yt = f.yte[tsel]
    cyc = dict(rtl["reads"][:1] + [rtl["reads"][2]])               # LAST_CYCLES infer / learn
    infer_cycles = rtl["reads"][0][1]
    res = {
        "D": D, "subject": f.subject, "n_test_windows": int(n_t), "n_learning_windows": int(n_a),
        "k_per_class": K, "adapt_config": ADAPT.__dict__,
        "rtl_result_beats": len(rtl["outs"]), "rtl_register_reads": len(rtl["reads"]),
        "result_beats_identical_rtl_vs_emulator": bool(outs_equal),
        "register_reads_identical_rtl_vs_emulator": bool(reads_equal),
        "predictions_identical_rtl_vs_reference_before": bool((before_rtl == before_ref).all()),
        "predictions_identical_rtl_vs_reference_after": bool((after_rtl == after_ref).all()),
        "model_identical_rtl_vs_reference_after_adaptation": bool(reads_equal and (acc_emu == adapted.acc).all()),
        "prediction_mismatches": int((before_rtl != before_ref).sum() + (after_rtl != after_ref).sum()),
        "accumulator_bits_changed_by_fpga_learning": int((adapted.acc != factory.acc).sum()),
        "prototype_bits_changed_by_fpga_learning": int((adapted.proto != factory.proto).sum()),
        "n_update_passes_rtl": int(rtl["reads"][1][1]),
        "balanced_accuracy_before_rtl": C.score("target", yt, before_rtl),
        "balanced_accuracy_after_rtl": C.score("target", yt, after_rtl),
        "predictions_changed_by_adaptation": int((before_rtl != after_rtl).sum()),
        "cycles_per_inference_window_rtl": int(infer_cycles),
        "cycles_formula": rm.window_cycles(cfg, 0),
        "simulation_wall_time_s": round(sim_s, 1),
    }
    del cyc
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    if rtl_sim.find_simulator() is None:
        print("SKIPPED: " + rtl_sim.simulator_description())
        C.save_json("E2_sw_vs_rtl.json", {"experiment": "E2", "status": "SKIPPED - no Verilog simulator",
                                          "simulator": rtl_sim.simulator_description()})
        sys.exit(0)
    cases = [(2000, 2, 40)] if a.quick else [(2000, 0, 200), (2000, 2, 200), (1000, 3, 100), (10000, 2, 60)]
    out = {"experiment": "E2 software vs FPGA (RTL simulation)", "simulator": rtl_sim.simulator_description(),
           "disclaimer": "RTL simulation only. No bitstream, no board measurement.", "cases": []}
    for D, si, n in cases:
        r = run_case(D, si, n)
        out["cases"].append(r)
        print(f"D={D} {r['subject']}: beats identical={r['result_beats_identical_rtl_vs_emulator']} "
              f"regs identical={r['register_reads_identical_rtl_vs_emulator']} "
              f"model identical={r['model_identical_rtl_vs_reference_after_adaptation']} "
              f"bal.acc {r['balanced_accuracy_before_rtl']:.3f} -> {r['balanced_accuracy_after_rtl']:.3f} "
              f"({r['cycles_per_inference_window_rtl']} cycles/window, sim {r['simulation_wall_time_s']} s)", flush=True)
    out["all_bit_exact"] = all(c["result_beats_identical_rtl_vs_emulator"] and c["register_reads_identical_rtl_vs_emulator"]
                               and c["model_identical_rtl_vs_reference_after_adaptation"]
                               and c["prediction_mismatches"] == 0 for c in out["cases"])
    C.save_json("E2_sw_vs_rtl" + ("_quick" if a.quick else "") + ".json", out)
    print("ALL BIT-EXACT:", out["all_bit_exact"])
