"""E4 - robustness to memory bit errors: 0, 0.1, 0.5, 1, 2, 5, 10 %.

Subject-specific models (trained on the adaptation pool, tested on later
trials) so that every model starts from a comparable clean accuracy.

HDC fault models (independent bit flips, 20 trials each)
    proto   flips in the stored binary class prototypes (model memory)
    query   flips in the query hypervector (datapath / item memory faults)
    both    both at the same rate
Baselines, for scale: the same bit-error rate applied to the 8-bit-quantised
parameters of the LDA and of the MLP (all weights and biases).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common as C                                              # noqa: E402
from p34hdc.classification.models import make_lda, make_mlp     # noqa: E402
from p34hdc.evaluation import metrics as M                      # noqa: E402
from p34hdc.hdc.core import Encoder, flip_bits                  # noqa: E402
from p34hdc.learning.personalize import train_from_scratch      # noqa: E402

RATES = [0.0, 0.001, 0.005, 0.01, 0.02, 0.05, 0.10]


def flat(X):
    return X.reshape(len(X), -1)


def flip_int8(arr: np.ndarray, rate: float, rng) -> np.ndarray:
    """Quantise to int8 (per-tensor symmetric), flip stored bits, de-quantise."""
    scale = np.abs(arr).max() / 127.0 or 1.0
    q = np.clip(np.rint(arr / scale), -127, 127).astype(np.int8).view(np.uint8)
    bits = np.unpackbits(q.reshape(-1, 1), axis=1)
    bits ^= (rng.random(bits.shape) < rate).astype(np.uint8)
    return (np.packbits(bits, axis=1).view(np.int8).reshape(arr.shape) * scale).astype(arr.dtype)


def lda_predict_faulty(pipe, X, rate, rng):
    sc, lda = pipe[0], pipe[1]
    Z = sc.transform(X)
    coef, icpt = flip_int8(lda.coef_, rate, rng), flip_int8(lda.intercept_, rate, rng)
    s = Z @ coef.T + icpt
    return (s[:, 0] > 0).astype(int) if s.shape[1] == 1 else s.argmax(axis=1)


def mlp_predict_faulty(pipe, X, rate, rng):
    sc, mlp = pipe[0], pipe[1]
    h = sc.transform(X)
    n = len(mlp.coefs_)
    for i, (Wm, b) in enumerate(zip(mlp.coefs_, mlp.intercepts_)):
        h = h @ flip_int8(Wm, rate, rng) + flip_int8(b, rate, rng)
        if i < n - 1:
            h = np.maximum(h, 0)
    return (h[:, 0] > 0).astype(int) if h.shape[1] == 1 else h.argmax(axis=1)


def run(tasks, dims, n_trials):
    out = {"experiment": "E4 bit-flip robustness", "rates": RATES, "n_trials": n_trials, "dims": dims, "tasks": {}}
    for task in tasks:
        folds = C.loso_folds(task)
        tres = {}
        for D in dims:
            cfg = C.hdc_config(D, task)
            enc = Encoder(cfg)
            acc = {m: {r: [] for r in RATES} for m in ("proto", "query", "both")}
            for fi, f in enumerate(folds):
                Qte = C.encode_chunked(enc, f.Lte)
                test, pool = ~f.is_adapt, np.flatnonzero(f.is_adapt)
                model = train_from_scratch(cfg, Qte[pool], f.yte[pool])
                P, Qt, yt = model.proto, Qte[test], f.yte[test]
                for r in RATES:
                    rng = np.random.default_rng(fi * 1000 + int(r * 1e4))
                    s = {m: [] for m in acc}
                    for _ in range(1 if r == 0 else n_trials):
                        Pf, Qf = flip_bits(P, r, rng), flip_bits(Qt, r, rng)
                        s["proto"].append(C.score(task, yt, model.decide(model.distances(Qt, Pf))[0]))
                        s["query"].append(C.score(task, yt, model.decide(model.distances(Qf, P))[0]))
                        s["both"].append(C.score(task, yt, model.decide(model.distances(Qf, Pf))[0]))
                    for m in acc:
                        acc[m][r].append(float(np.mean(s[m])))
            tres[f"hdc_D{D}"] = {m: {str(r): M.mean_ci(v) for r, v in d.items()} for m, d in acc.items()}
            print(f"{task} HDC D={D}: " + " ".join(f"{r:g}:{np.mean(acc['both'][r]):.3f}" for r in RATES), flush=True)
        for name, maker, pred in (("lda_int8", make_lda, lda_predict_faulty),
                                  ("mlp_int8", lambda: make_mlp(0, early_stopping=False), mlp_predict_faulty)):
            acc = {r: [] for r in RATES}
            for fi, f in enumerate(folds):
                test, pool = ~f.is_adapt, f.is_adapt
                pipe = maker().fit(flat(f.Xte[pool]), f.yte[pool])
                for r in RATES:
                    rng = np.random.default_rng(fi * 1000 + int(r * 1e4) + 5)
                    acc[r].append(float(np.mean([C.score(task, f.yte[test], pred(pipe, flat(f.Xte[test]), r, rng))
                                                 for _ in range(n_trials)])))
            tres[name] = {"params": {str(r): M.mean_ci(v) for r, v in acc.items()}}
            print(f"{task} {name}: " + " ".join(f"{r:g}:{np.mean(acc[r]):.3f}" for r in RATES), flush=True)
        out["tasks"][task] = tres
    return out


def plot(out):
    rates = out["rates"]
    x = np.arange(len(rates))
    for task, t in out["tasks"].items():
        plt, fig, ax = C.new_figure((6.8, 4.3))
        cols = plt.cm.viridis(np.linspace(0.1, 0.85, len(out["dims"])))
        for D, col in zip(out["dims"], cols):
            ax.plot(x, [t[f"hdc_D{D}"]["both"][str(r)]["mean"] for r in rates], "o-", color=col,
                    label=f"HDC D={D} (prototype + query flips)")
        for name, col, lab in (("lda_int8", "#8e6bb0", "LDA, int8 parameters"), ("mlp_int8", "#c98b2b", "MLP, int8 parameters")):
            ax.plot(x, [t[name]["params"][str(r)]["mean"] for r in rates], "s--", color=col, label=lab)
        ax.set_xticks(x)
        ax.set_xticklabels([f"{100 * r:g}%" for r in rates])
        ax.set_xlabel("bit-error rate")
        ax.set_ylabel("balanced accuracy (mean over 5 subjects)")
        ax.set_title(f"E4 bit-flip robustness - task '{task}' (proxy data: HDC-EMG)")
        ax.legend(fontsize=7, loc="lower left")
        C.save_fig(fig, f"E4_bitflip_robustness_{task}.png")
        plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    res = run(["target"] if a.quick else ["target", "gesture"], [1000, 2000] if a.quick else C.DIMS,
              3 if a.quick else 20)
    C.save_json("E4_bitflip_robustness" + ("_quick" if a.quick else "") + ".json", res)
    if not a.quick:
        plot(res)
