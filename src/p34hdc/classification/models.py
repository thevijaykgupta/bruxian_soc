"""Classifiers: PC-side generic HDC training, device-model export, LDA / MLP baselines."""
from __future__ import annotations

import numpy as np

from ..hdc.core import HDCConfig, HDCModel


def train_generic_wide(queries: np.ndarray, labels: np.ndarray, n_class: int,
                       retrain_epochs: int = 0, seed: int = 0, balance: bool = True) -> np.ndarray:
    """PC-side generic (population) training in wide integers.

    One accumulate pass, then optional error-driven retraining epochs.  Returns
    signed class accumulators (C, D) int64 (prototype = sign).  With
    `balance`, each class accumulator is normalised by its sample count before
    retraining so that a majority class does not dominate.
    This is the ONLY training step that runs on the PC; it produces the factory
    model.  Per-user adaptation afterwards runs on the FPGA.
    """
    D = queries.shape[1]
    bip = 2 * queries.astype(np.int64) - 1
    acc = np.zeros((n_class, D), dtype=np.float64)
    for c in range(n_class):
        m = labels == c
        if m.any():
            acc[c] = bip[m].sum(axis=0) / (m.sum() if balance else 1)
    if retrain_epochs:
        rng = np.random.default_rng(seed)
        tie = (np.arange(D) & 1).astype(np.uint8)
        lr = 1.0 / max(1, len(labels) // n_class) if balance else 1.0
        for _ in range(retrain_epochs):
            for i in rng.permutation(len(labels)):
                proto = np.where(acc == 0, tie[None, :], acc > 0)
                pred = int((queries[i][None, :] != proto).sum(axis=1).argmin())
                y = int(labels[i])
                if pred != y:
                    acc[y] += lr * bip[i]
                    acc[pred] -= lr * bip[i]
    return acc


def to_device_model(cfg: HDCConfig, acc_wide: np.ndarray, init_mag: int = 16) -> HDCModel:
    """Quantise wide accumulators to the FPGA's ACC_W-bit signed counters.

    Each class is scaled so that its largest magnitude maps to `init_mag`.
    `init_mag` sets how strongly the factory model resists on-device updates:
    one labelled example moves a counter by (1 << learn_shift).
    """
    model = HDCModel(cfg)
    m = cfg.acc_max
    init_mag = min(int(init_mag), m)
    for c in range(cfg.n_class):
        peak = np.abs(acc_wide[c]).max()
        if peak > 0:
            model.acc[c] = np.clip(np.rint(acc_wide[c] * (init_mag / peak)), -m, m).astype(np.int32)
    return model


def make_lda():
    from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(StandardScaler(), LinearDiscriminantAnalysis(solver="lsqr", shrinkage="auto"))


def make_mlp(seed: int = 0, hidden=(32,), early_stopping: bool = True):
    """Small MLP baseline: one hidden layer of 32 ReLU units."""
    from sklearn.neural_network import MLPClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(StandardScaler(),
                         MLPClassifier(hidden_layer_sizes=hidden, max_iter=300, early_stopping=early_stopping,
                                       random_state=seed))


def mlp_param_count(n_in: int, hidden, n_out: int) -> int:
    sizes = [n_in, *hidden, n_out]
    return sum(a * b + b for a, b in zip(sizes[:-1], sizes[1:]))
