"""On-device personalisation, simulated with the bit-exact FPGA update rule.

Every function here drives `HDCModel.step_hv`, i.e. exactly the per-window
operation sequence of the RTL engine (predict, then update in the class
accumulators).  Nothing is "retrained on the PC": the host only chooses which
labelled windows to send and how many times.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..hdc.core import MODE_ACCUMULATE, MODE_ERROR_DRIVEN, HDCModel


@dataclass(frozen=True)
class AdaptConfig:
    mode: int = MODE_ERROR_DRIVEN   # CTRL.learn_mode
    shift: int = 2                  # CTRL.learn_shift (step = 1 << shift)
    margin_frac: float = 0.02       # MARGIN_THR = margin_frac * D
    epochs: int = 3                 # how many times the host replays the labelled examples

    def margin_thr(self, D: int) -> int:
        return int(round(self.margin_frac * D))


def adapt(model: HDCModel, queries: np.ndarray, labels: np.ndarray, cfg: AdaptConfig) -> HDCModel:
    """Return an adapted COPY of `model` after streaming the labelled examples."""
    m = model.copy()
    thr = cfg.margin_thr(m.cfg.D)
    for _ in range(cfg.epochs):
        for q, y in zip(queries, labels):
            m.step_hv(q, int(y), learn=True, mode=cfg.mode, shift=cfg.shift, margin_thr=thr)
    return m


def train_from_scratch(model_cfg, queries: np.ndarray, labels: np.ndarray, epochs: int = 1) -> HDCModel:
    """MODEL_RESET then on-device accumulate (+ optional error-driven epochs): no factory model."""
    m = HDCModel(model_cfg)
    for q, y in zip(queries, labels):
        m.step_hv(q, int(y), learn=True, mode=MODE_ACCUMULATE, shift=0)
    for _ in range(max(0, epochs - 1)):
        for q, y in zip(queries, labels):
            m.step_hv(q, int(y), learn=True, mode=MODE_ERROR_DRIVEN, shift=0, margin_thr=0)
    return m


def pick_k_per_class(labels: np.ndarray, k: int, rng: np.random.Generator, segments=None) -> np.ndarray:
    """Indices of up to k examples per class (random, class-interleaved order).

    Interleaving matters: the FPGA processes examples sequentially, and a long
    run of one class would bias an error-driven update.
    """
    per_class = []
    for c in np.unique(labels):
        idx = np.flatnonzero(labels == c)
        per_class.append(rng.permutation(idx)[:k])
    order = []
    for j in range(max(len(p) for p in per_class)):
        order.extend(int(p[j]) for p in per_class if j < len(p))
    return np.array(order, dtype=np.int64)
