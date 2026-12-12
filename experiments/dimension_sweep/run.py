"""E1 - accuracy versus hypervector dimension (1K ... 10K), LOSO, three item-memory seeds.

For each D: factory model (cross-subject), and the same model after on-device
adaptation with k = 20 labelled examples per class (bit-exact FPGA rule).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common as C                                              # noqa: E402
from p34hdc.classification.models import to_device_model, train_generic_wide  # noqa: E402
from p34hdc.evaluation import metrics as M                      # noqa: E402
from p34hdc.hdc.core import Encoder                             # noqa: E402
from p34hdc.learning.personalize import AdaptConfig, adapt, pick_k_per_class, train_from_scratch  # noqa: E402

SEEDS = [0x1D872B41, 0x2F6E2B13, 0x7A3C55E9]
K_ADAPT = 20


def run(dims, tasks, seeds):
    out = {"experiment": "E1 dimension sweep", "dims": dims, "k_adapt": K_ADAPT, "seeds": [hex(s) for s in seeds],
           "adapt_config": AdaptConfig().__dict__, "init_mag": C.INIT_MAG, "tasks": {}}
    for task in tasks:
        folds = C.loso_folds(task)
        rows = []
        for D in dims:
            per_subj = {k: {f.subject: [] for f in folds} for k in ("generic", "adapted", "subject_specific")}
            for seed in seeds:
                cfg = C.hdc_config(D, task, seed)
                enc = Encoder(cfg)
                for fi, f in enumerate(folds):
                    Qtr, Qte = C.encode_chunked(enc, f.Ltr), C.encode_chunked(enc, f.Lte)
                    test, pool = ~f.is_adapt, np.flatnonzero(f.is_adapt)
                    model = to_device_model(cfg, train_generic_wide(Qtr, f.ytr, cfg.n_class), C.INIT_MAG)
                    per_subj["generic"][f.subject].append(C.score(task, f.yte[test], model.predict_hv(Qte[test])))
                    rng = np.random.default_rng(1000 * fi + 7)
                    idx = pool[pick_k_per_class(f.yte[pool], K_ADAPT, rng)]
                    ma = adapt(model, Qte[idx], f.yte[idx], AdaptConfig())
                    per_subj["adapted"][f.subject].append(C.score(task, f.yte[test], ma.predict_hv(Qte[test])))
                    ms = train_from_scratch(cfg, Qte[pool], f.yte[pool])
                    per_subj["subject_specific"][f.subject].append(
                        C.score(task, f.yte[test], ms.predict_hv(Qte[test])))
                print(f"  {task} D={D} seed={seed:#x} done", flush=True)
            row = {"D": D}
            for k, d in per_subj.items():
                subj_means = [float(np.mean(v)) for v in d.values()]
                row[k] = {**M.mean_ci(subj_means), "per_subject": dict(zip(d.keys(), subj_means)),
                          "seed_sd": float(np.mean([np.std(v) for v in d.values()]))}
            rows.append(row)
            print(f"{task} D={D}: generic={row['generic']['mean']:.3f} adapted={row['adapted']['mean']:.3f} "
                  f"subject-specific={row['subject_specific']['mean']:.3f}", flush=True)
        out["tasks"][task] = rows
    return out


def plot(out):
    for task, rows in out["tasks"].items():
        plt, fig, ax = C.new_figure()
        D = [r["D"] for r in rows]
        for key, lab, col in (("generic", "factory model (cross-subject)", "#b0413e"),
                              ("adapted", f"+ on-device adaptation (k={out['k_adapt']}/class)", "#2a6f97"),
                              ("subject_specific", "on-device training from scratch (adaptation pool)", "#5a8f3d")):
            m = np.array([r[key]["mean"] for r in rows])
            lo = np.array([r[key]["ci_lo"] for r in rows])
            hi = np.array([r[key]["ci_hi"] for r in rows])
            ax.plot(D, m, "o-", color=col, label=lab)
            ax.fill_between(D, lo, np.minimum(hi, 1.0), color=col, alpha=0.15)
        ax.set_xlabel("hypervector dimension D (bits)")
        ax.set_ylabel("balanced accuracy (LOSO mean, 95% CI over 5 subjects)")
        ax.set_title(f"E1 dimension sweep - task '{task}' (proxy data: HDC-EMG)")
        ax.set_xticks(D)
        ax.legend(loc="lower right", fontsize=8)
        C.save_fig(fig, f"E1_dimension_sweep_{task}.png")
        plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="2 dims, 1 seed (smoke test)")
    a = ap.parse_args()
    res = run([1000, 2000] if a.quick else C.DIMS, ["target"] if a.quick else ["target", "gesture"],
              SEEDS[:1] if a.quick else SEEDS)
    C.save_json("E1_dimension_sweep" + ("_quick" if a.quick else "") + ".json", res)
    if not a.quick:
        plot(res)
