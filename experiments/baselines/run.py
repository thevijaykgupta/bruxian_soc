"""E5 - baseline comparison: LDA, small MLP, software HDC, FPGA HDC.

Binary task 'target' (deployment configuration, C = 2), three training regimes:
    generic            trained on 4 other subjects (LOSO), no user data
    personalised       factory model + k = 20 labelled examples per class of the user
                       (HDC: on-device update; LDA/MLP: PC retraining on pooled data)
    subject_specific   trained only on the user's adaptation pool

"FPGA HDC" is the RTL implementation.  Its predictions are bit-identical to
software HDC (proved by tests/test_rtl_equivalence.py and by experiment E2 on
real windows), so its accuracy row equals the software-HDC row by construction.
It is listed separately only for latency / resources (experiment E6).

False alarms per hour are EVENT-level (consecutive false-positive windows inside
a non-event segment count once) per hour of non-event test signal.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common as C                                              # noqa: E402
from p34hdc.classification.models import (make_lda, make_mlp, mlp_param_count, to_device_model,  # noqa: E402
                                          train_generic_wide)
from p34hdc.evaluation import metrics as M                      # noqa: E402
from p34hdc.hdc.core import Encoder                             # noqa: E402
from p34hdc.learning.personalize import AdaptConfig, adapt, pick_k_per_class, train_from_scratch  # noqa: E402

K = 20
KEYS = ["sensitivity", "specificity", "accuracy", "precision", "recall", "f1", "balanced_accuracy",
        "false_alarms_per_hour"]


def flat(X):
    return X.reshape(len(X), -1)


def evaluate(f, yt, pred, test):
    neg_hours = float((yt == 0).sum() * f.hop_s / 3600.0)
    m = M.binary_metrics(yt, pred)
    m["false_alarms_per_hour"] = C.false_alarm_events(yt, pred, f.segment[test]) / neg_hours
    m["negative_hours_scored"] = neg_hours
    return m


def run(D):
    task = "target"
    cfg = C.hdc_config(D, task)
    enc = Encoder(cfg)
    rows: dict[str, dict[str, list]] = {}
    timing = {"hdc_encode_plus_classify_us_per_window": [], "lda_us_per_window": [], "mlp_us_per_window": []}

    def add(name, f, yt, pred, test):
        rows.setdefault(name, {})[f.subject] = evaluate(f, yt, pred, test)

    for fi, f in enumerate(C.loso_folds(task)):
        Qtr, Qte = C.encode_chunked(enc, f.Ltr), C.encode_chunked(enc, f.Lte)
        test, pool = ~f.is_adapt, np.flatnonzero(f.is_adapt)
        yt, Xt = f.yte[test], flat(f.Xte[test])
        rng = np.random.default_rng(fi)
        idx = pool[pick_k_per_class(f.yte[pool], K, rng)]
        sub = rng.choice(len(f.Xtr), size=min(len(f.Xtr), 4000), replace=False)

        # ---- HDC ----
        gen = to_device_model(cfg, train_generic_wide(Qtr, f.ytr, 2), C.INIT_MAG)
        add("HDC generic", f, yt, gen.predict_hv(Qte[test]), test)
        add("HDC personalised (on-device, k=20)", f, yt, adapt(gen, Qte[idx], f.yte[idx], AdaptConfig()).predict_hv(Qte[test]), test)
        spec = train_from_scratch(cfg, Qte[pool], f.yte[pool])
        add("HDC subject-specific (on-device)", f, yt, spec.predict_hv(Qte[test]), test)
        t0 = time.perf_counter()
        spec.predict_hv(enc.encode(f.Lte[test]))
        timing["hdc_encode_plus_classify_us_per_window"].append(1e6 * (time.perf_counter() - t0) / test.sum())

        # ---- LDA / MLP ----
        for name, maker in (("LDA", make_lda), ("MLP", lambda: make_mlp(fi))):
            g = maker().fit(flat(f.Xtr), f.ytr)
            add(f"{name} generic", f, yt, g.predict(Xt), test)
            Xp = np.concatenate([flat(f.Xtr[sub]), np.repeat(flat(f.Xte[idx]), 10, axis=0)])
            yp = np.concatenate([f.ytr[sub], np.repeat(f.yte[idx], 10)])
            add(f"{name} personalised (PC retrain, k=20)", f, yt, maker().fit(Xp, yp).predict(Xt), test)
            s = maker().fit(flat(f.Xte[pool]), f.yte[pool])
            add(f"{name} subject-specific", f, yt, s.predict(Xt), test)
            t0 = time.perf_counter()
            s.predict(Xt)
            timing[f"{name.lower()}_us_per_window"].append(1e6 * (time.perf_counter() - t0) / test.sum())
        print(f"  {f.subject} done", flush=True)

    for reg in ("generic", "personalised (on-device, k=20)", "subject-specific (on-device)"):
        rows[f"FPGA HDC {reg} [= software HDC, bit-exact RTL]"] = rows[f"HDC {reg}"]

    table = {}
    for name, per in rows.items():
        table[name] = {k: M.mean_ci([per[s][k] for s in per]) for k in KEYS}
        table[name]["per_subject"] = per
    n_in = C.N_FEAT * C.N_FRAMES
    return {"experiment": "E5 baseline comparison", "task": task, "D": D, "k": K, "table": table,
            "model_size": {"hdc_prototype_bits": 2 * D, "hdc_accumulator_bits": 2 * D * cfg.acc_w,
                           "lda_parameters": n_in + 1, "mlp_parameters": mlp_param_count(n_in, (32,), 1)},
            "software_timing_laptop_cpu": {k: float(np.mean(v)) for k, v in timing.items()},
            "timing_note": "Laptop CPU, NumPy/scikit-learn, batched. NOT the Zynq ARM core and NOT FPGA latency."}


def plot(out):
    plt, fig, ax = C.new_figure((7.6, 4.4))
    names = [n for n in out["table"] if not n.startswith("FPGA")]
    order = sorted(names, key=lambda n: (("generic" not in n) + ("subject-specific" in n), n))
    vals = [out["table"][n]["balanced_accuracy"] for n in order]
    cols = ["#2a6f97" if n.startswith("HDC") else "#8e6bb0" if n.startswith("LDA") else "#c98b2b" for n in order]
    y = np.arange(len(order))
    ax.barh(y, [v["mean"] for v in vals], color=cols,
            xerr=[[v["mean"] - v["ci_lo"] for v in vals], [min(1, v["ci_hi"]) - v["mean"] for v in vals]],
            error_kw={"lw": 0.8, "capsize": 2})
    ax.set_yticks(y)
    ax.set_yticklabels(order, fontsize=7)
    ax.invert_yaxis()
    ax.set_xlim(0.3, 1.02)
    ax.set_xlabel("balanced accuracy (LOSO mean, 95% CI over 5 subjects)")
    ax.set_title(f"E5 baselines - task 'target', D={out['D']} (proxy data: HDC-EMG)")
    C.save_fig(fig, "E5_baseline_comparison.png")
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--D", type=int, default=C.DEPLOY_D)
    a = ap.parse_args()
    res = run(a.D)
    C.save_json("E5_baseline_comparison.json", res)
    plot(res)
