"""E3 - personalisation with 5 / 10 / 20 / 50 labelled examples per class.

LOSO: factory model from 4 subjects; the held-out subject supplies k labelled
windows per class from the adaptation pool (early trials); evaluation on the
later, disjoint trials.  All HDC updates use the bit-exact FPGA rule.

Methods
    generic            factory model, no adaptation
    adapt_error        on-device, error-driven + margin  (CTRL.mode = 1)   [proposed]
    adapt_accumulate   on-device, accumulate             (CTRL.mode = 0)
    scratch            on-device training from an empty model with only the k examples
    lda_k / mlp_k      PC baselines trained on the k examples only (subject-specific)
    lda_pooled         PC baseline retrained on 4 training subjects + k examples
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common as C                                              # noqa: E402
from p34hdc.classification.models import make_lda, make_mlp, to_device_model, train_generic_wide  # noqa: E402
from p34hdc.evaluation import metrics as M                      # noqa: E402
from p34hdc.hdc.core import MODE_ACCUMULATE, Encoder            # noqa: E402
from p34hdc.learning.personalize import AdaptConfig, adapt, pick_k_per_class, train_from_scratch  # noqa: E402

KS = [5, 10, 20, 50]
METHODS = ["generic", "adapt_error", "adapt_accumulate", "scratch", "lda_k", "mlp_k", "lda_pooled"]
ACC_CFG = AdaptConfig(mode=MODE_ACCUMULATE, shift=2, epochs=1)


def flat(X):
    return X.reshape(len(X), -1)


def run(tasks, D, n_draws):
    out = {"experiment": "E3 personalisation", "D": D, "ks": KS, "n_draws": n_draws, "init_mag": C.INIT_MAG,
           "adapt_error_config": AdaptConfig().__dict__, "adapt_accumulate_config": ACC_CFG.__dict__, "tasks": {}}
    for task in tasks:
        cfg = C.hdc_config(D, task)
        enc = Encoder(cfg)
        res = {m: {k: {} for k in KS} for m in METHODS}
        k_eff = {k: {} for k in KS}
        for fi, f in enumerate(C.loso_folds(task)):
            Qtr, Qte = C.encode_chunked(enc, f.Ltr), C.encode_chunked(enc, f.Lte)
            test, pool = ~f.is_adapt, np.flatnonzero(f.is_adapt)
            yt = f.yte[test]
            model = to_device_model(cfg, train_generic_wide(Qtr, f.ytr, cfg.n_class), C.INIT_MAG)
            g = C.score(task, yt, model.predict_hv(Qte[test]))
            sub = np.random.default_rng(fi).choice(len(f.Xtr), size=min(len(f.Xtr), 4000), replace=False)
            for k in KS:
                acc = {m: [] for m in METHODS}
                for d in range(n_draws):
                    rng = np.random.default_rng(10_000 * fi + 100 * k + d)
                    idx = pool[pick_k_per_class(f.yte[pool], k, rng)]
                    qa, ya = Qte[idx], f.yte[idx]
                    acc["generic"].append(g)
                    acc["adapt_error"].append(C.score(task, yt, adapt(model, qa, ya, AdaptConfig()).predict_hv(Qte[test])))
                    acc["adapt_accumulate"].append(C.score(task, yt, adapt(model, qa, ya, ACC_CFG).predict_hv(Qte[test])))
                    acc["scratch"].append(C.score(task, yt, train_from_scratch(cfg, qa, ya, epochs=3).predict_hv(Qte[test])))
                    Xa = flat(f.Xte[idx])
                    acc["lda_k"].append(C.score(task, yt, make_lda().fit(Xa, ya).predict(flat(f.Xte[test]))))
                    if d < 3:       # MLP / pooled LDA are slow: 3 draws
                        acc["mlp_k"].append(C.score(task, yt, make_mlp(d, early_stopping=False).fit(Xa, ya).predict(flat(f.Xte[test]))))
                        Xp = np.concatenate([flat(f.Xtr[sub]), np.repeat(Xa, 10, axis=0)])
                        yp = np.concatenate([f.ytr[sub], np.repeat(ya, 10)])
                        acc["lda_pooled"].append(C.score(task, yt, make_lda().fit(Xp, yp).predict(flat(f.Xte[test]))))
                for m in METHODS:
                    res[m][k][f.subject] = float(np.mean(acc[m]))
                k_eff[k][f.subject] = int(min(np.bincount(f.yte[pool]).min(), k))
                print(f"  {task} {f.subject} k={k}: " + " ".join(f"{m}={res[m][k][f.subject]:.3f}" for m in METHODS),
                      flush=True)
        summary = {}
        for m in METHODS:
            summary[m] = {}
            for k in KS:
                v = list(res[m][k].values())
                summary[m][k] = {**M.mean_ci(v), "per_subject": res[m][k]}
        tests = {k: M.paired_test(list(res["adapt_error"][k].values()), list(res["generic"][k].values())) for k in KS}
        improvement = {k: M.mean_ci([res["adapt_error"][k][s] - res["generic"][k][s] for s in res["generic"][k]])
                       for k in KS}
        out["tasks"][task] = {"summary": summary, "adaptation_improvement": improvement,
                              "paired_test_adapt_error_vs_generic": tests, "effective_k_min_class": k_eff}
    return out


def plot(out):
    style = {"generic": ("factory model (no adaptation)", "#b0413e", "--"),
             "adapt_error": ("on-device adapt: error-driven [proposed]", "#2a6f97", "-"),
             "adapt_accumulate": ("on-device adapt: accumulate", "#6aa9c9", "-"),
             "scratch": ("on-device from scratch (k only)", "#5a8f3d", "-"),
             "lda_k": ("LDA on k examples (PC)", "#8e6bb0", ":"),
             "mlp_k": ("MLP on k examples (PC)", "#c98b2b", ":"),
             "lda_pooled": ("LDA pooled retrain (PC)", "#777777", ":")}
    for task, t in out["tasks"].items():
        plt, fig, ax = C.new_figure((6.8, 4.4))
        x = np.arange(len(out["ks"]))
        for m, (lab, col, ls) in style.items():
            sm = {int(k): v for k, v in t["summary"][m].items()}
            mean = [sm[k]["mean"] for k in out["ks"]]
            lo = [sm[k]["ci_lo"] for k in out["ks"]]
            hi = [min(1.0, sm[k]["ci_hi"]) for k in out["ks"]]
            ax.plot(x, mean, "o" + ls, color=col, label=lab)
            if m in ("generic", "adapt_error"):
                ax.fill_between(x, lo, hi, color=col, alpha=0.12)
        ax.set_xticks(x)
        ax.set_xticklabels([str(k) for k in out["ks"]])
        ax.set_xlabel("labelled examples per class from the new user (k)")
        ax.set_ylabel("balanced accuracy on later trials (LOSO mean)")
        ax.set_title(f"E3 personalisation - task '{task}', D={out['D']} (proxy data: HDC-EMG)")
        ax.legend(fontsize=7, loc="lower right")
        C.save_fig(fig, f"E3_personalisation_{task}.png")
        plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--D", type=int, default=C.DEPLOY_D)
    a = ap.parse_args()
    res = run(["target"] if a.quick else ["target", "gesture"], a.D, 2 if a.quick else 10)
    C.save_json("E3_personalisation" + ("_quick" if a.quick else "") + ".json", res)
    if not a.quick:
        plot(res)
