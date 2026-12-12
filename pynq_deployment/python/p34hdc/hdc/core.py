"""Bit-exact binary HDC reference model (software twin of rtl/src/hdc_bruxism_*.v).

Every operation here is defined at the bit level and is reproduced exactly by
the RTL.  The contract (also in docs/HDC_SPECIFICATION.md):

LFSR / item memory
    32-bit Galois LFSR, right shift, feedback mask 0x80200003
    (x^32 + x^22 + x^2 + x + 1, maximal length).  Output bit = state[0] BEFORE
    the shift.  A zero seed is replaced by 1.  The item memory holds F+1
    hypervectors: entries 0..F-1 are the feature IDs, entry F is the level base
    L0.  Bit i of entry e is LFSR output number  e*D + i.

Bit / word ordering
    Hypervector bit i lives in word i // W at bit position i % W (LSB first).

Level (continuous item memory)
    L_q[i] = L0[i] XOR (i < q*K),   K = D // (2*(Q-1))   (thermometer flips)

Binding + permutation (term n = t*F + f, level q = levels[t][f])
    B_{f,q}   = ID_f XOR L_q                       (binding)
    X_n[i]    = B_{f,q}[(i + t*W) mod D]           (rho^t : rotate by t words)

Bundling (N = T*F terms)
    cnt[i] = sum_n X_n[i]
    query[i] = 1 if 2*cnt > N ; 0 if 2*cnt < N ; (i & 1) on an exact tie

Classification
    dist[c] = popcount(query XOR proto[c]);  pred = argmin (lowest index wins);
    second  = min_{c != pred} dist[c]

On-device learning (signed saturating accumulators acc[c][i], ACC_W bits,
    symmetric range +-(2^(ACC_W-1) - 1), step = 1 << learn_shift)
    s[i] = +step if query[i] else -step
    mode 0 (accumulate)  : acc[y] += s
    mode 1 (error-driven): if pred != y            : acc[y] += s ; acc[pred] -= s
                           elif second-best < thr  : acc[y] += s
                           (thr = margin_thr; margin = second - best)
    proto[c][i] = 1 if acc > 0 ; 0 if acc < 0 ; (i & 1) if acc == 0
    The prediction reported for a learning window is made BEFORE the update.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

LFSR_MASK = 0x80200003
DEFAULT_SEED = 0x1D872B41
MODE_ACCUMULATE = 0
MODE_ERROR_DRIVEN = 1


@dataclass(frozen=True)
class HDCConfig:
    D: int = 2000            # hypervector dimension (bits); must be a multiple of W
    W: int = 40              # datapath / memory word width
    n_feat: int = 8          # F: features per frame
    n_frames: int = 4        # T: frames per window
    n_levels: int = 16       # Q: quantisation levels (power of two)
    n_class: int = 2         # C
    acc_w: int = 8           # signed accumulator width
    seed: int = DEFAULT_SEED

    def __post_init__(self):
        if self.D % self.W:
            raise ValueError(f"D={self.D} must be a multiple of W={self.W}")
        if self.n_levels & (self.n_levels - 1) or self.n_levels < 2:
            raise ValueError("n_levels must be a power of two >= 2")
        if self.n_frames > self.n_words:
            raise ValueError("n_frames must not exceed D/W")
        if self.D >= (1 << 14):
            raise ValueError("D must be < 16384 (14-bit distance field)")
        if not 2 <= self.acc_w <= 16:
            raise ValueError("acc_w must be in 2..16")

    @property
    def n_words(self) -> int:
        return self.D // self.W

    @property
    def n_terms(self) -> int:
        return self.n_feat * self.n_frames

    @property
    def level_w(self) -> int:
        return (self.n_levels - 1).bit_length()

    @property
    def K(self) -> int:
        return self.D // (2 * (self.n_levels - 1))

    @property
    def acc_max(self) -> int:
        return (1 << (self.acc_w - 1)) - 1


# --------------------------------------------------------------------------
# LFSR
# --------------------------------------------------------------------------
def lfsr_bits(seed: int, n: int) -> np.ndarray:
    """First n output bits of the Galois LFSR (uint8 array)."""
    state = seed & 0xFFFFFFFF or 1
    out = np.empty(n, dtype=np.uint8)
    mask = LFSR_MASK
    for i in range(n):
        b = state & 1
        out[i] = b
        state >>= 1
        if b:
            state ^= mask
    return out


@lru_cache(maxsize=32)
def _item_memory_cached(seed: int, n_entries: int, D: int) -> np.ndarray:
    im = lfsr_bits(seed, n_entries * D).reshape(n_entries, D)
    im.setflags(write=False)
    return im


def item_memory(cfg: HDCConfig) -> np.ndarray:
    """(F+1, D) uint8: rows 0..F-1 = feature IDs, row F = level base L0."""
    return _item_memory_cached(cfg.seed, cfg.n_feat + 1, cfg.D)


def tie_pattern(D: int) -> np.ndarray:
    return (np.arange(D) & 1).astype(np.uint8)


# --------------------------------------------------------------------------
# Packing helpers (bit i -> word i//W, bit i%W)
# --------------------------------------------------------------------------
def bits_to_words(bits: np.ndarray, W: int) -> list[int]:
    bits = np.asarray(bits, dtype=np.uint8).reshape(-1, W)
    weights = [1 << b for b in range(W)]
    return [int(sum(w for w, v in zip(weights, row) if v)) for row in bits]


def words_to_bits(words, W: int) -> np.ndarray:
    out = np.zeros(len(words) * W, dtype=np.uint8)
    for wi, word in enumerate(words):
        for b in range(W):
            out[wi * W + b] = (int(word) >> b) & 1
    return out


# --------------------------------------------------------------------------
# Encoder
# --------------------------------------------------------------------------
class Encoder:
    """Window encoder: levels (T, F) in [0, Q) -> D-bit query hypervector."""

    def __init__(self, cfg: HDCConfig):
        self.cfg = cfg
        im = item_memory(cfg)
        ids, l0 = im[: cfg.n_feat], im[cfg.n_feat]
        idx = np.arange(cfg.D)
        # bound[f, q] = ID_f ^ L_q
        flips = (idx[None, :] < (np.arange(cfg.n_levels) * cfg.K)[:, None]).astype(np.uint8)
        levels = l0[None, :] ^ flips                                # (Q, D)
        bound = ids[:, None, :] ^ levels[None, :, :]                # (F, Q, D)
        # table[t, f, q] = rho^t(bound[f, q]);  X[i] = B[(i + t*W) mod D]
        self.table = np.stack([np.roll(bound, -t * cfg.W, axis=-1) for t in range(cfg.n_frames)])
        self.tie = tie_pattern(cfg.D)

    def counts(self, levels: np.ndarray) -> np.ndarray:
        """levels: (B, T, F) ints -> per-bit ones counts (B, D) int32."""
        cfg = self.cfg
        levels = np.asarray(levels)
        if levels.ndim == 2:
            levels = levels[None]
        if levels.shape[1:] != (cfg.n_frames, cfg.n_feat):
            raise ValueError(f"levels shape {levels.shape} != (B,{cfg.n_frames},{cfg.n_feat})")
        if levels.min() < 0 or levels.max() >= cfg.n_levels:
            raise ValueError("level out of range")
        cnt = np.zeros((levels.shape[0], cfg.D), dtype=np.int32)
        for t in range(cfg.n_frames):
            for f in range(cfg.n_feat):
                cnt += self.table[t, f][levels[:, t, f]]
        return cnt

    def encode(self, levels: np.ndarray) -> np.ndarray:
        """levels (B, T, F) or (T, F) -> query bits (B, D) uint8."""
        cnt2 = 2 * self.counts(levels)
        n = self.cfg.n_terms
        q = (cnt2 > n).astype(np.uint8)
        ties = cnt2 == n
        if ties.any():
            q = np.where(ties, self.tie[None, :], q).astype(np.uint8)
        return q


def encode_slow(cfg: HDCConfig, levels: np.ndarray) -> np.ndarray:
    """Literal word-serial transcription of the RTL encoder (test oracle only)."""
    im = item_memory(cfg)
    NW, W, F, T = cfg.n_words, cfg.W, cfg.n_feat, cfg.n_frames
    out = np.zeros(cfg.D, dtype=np.uint8)
    for w in range(NW):
        cnt = [0] * W
        for t in range(T):
            a = (w + t) % NW
            for f in range(F):
                bq = int(levels[t][f]) * cfg.K
                for b in range(W):
                    j = a * W + b
                    cnt[b] += int(im[f][j]) ^ int(im[F][j]) ^ (1 if j < bq else 0)
        for b in range(W):
            i = w * W + b
            if 2 * cnt[b] > cfg.n_terms:
                out[i] = 1
            elif 2 * cnt[b] == cfg.n_terms:
                out[i] = i & 1
    return out


# --------------------------------------------------------------------------
# Associative memory + on-device learning
# --------------------------------------------------------------------------
class HDCModel:
    """Class accumulators + binary prototypes with the exact FPGA update rule."""

    def __init__(self, cfg: HDCConfig):
        self.cfg = cfg
        self.enc = Encoder(cfg)
        self.acc = np.zeros((cfg.n_class, cfg.D), dtype=np.int32)
        self.n_updates = 0

    # -- prototypes ---------------------------------------------------------
    @property
    def proto(self) -> np.ndarray:
        p = (self.acc > 0).astype(np.uint8)
        return np.where(self.acc == 0, self.enc.tie[None, :], p).astype(np.uint8)

    def reset(self) -> None:
        self.acc[:] = 0
        self.n_updates = 0

    # -- inference ----------------------------------------------------------
    def distances(self, query: np.ndarray, proto: np.ndarray | None = None) -> np.ndarray:
        proto = self.proto if proto is None else proto
        query = np.atleast_2d(query)
        return (query[:, None, :] != proto[None, :, :]).sum(axis=2).astype(np.int32)

    @staticmethod
    def decide(dist: np.ndarray):
        """dist (B, C) -> (pred, best, second)."""
        pred = dist.argmin(axis=1)
        rows = np.arange(dist.shape[0])
        best = dist[rows, pred]
        if dist.shape[1] > 1:
            masked = dist.copy()
            masked[rows, pred] = np.iinfo(np.int32).max
            second = masked.min(axis=1)
        else:
            second = best.copy()
        return pred, best, second

    def predict_hv(self, queries: np.ndarray) -> np.ndarray:
        return self.decide(self.distances(queries))[0]

    def predict(self, levels: np.ndarray) -> np.ndarray:
        return self.predict_hv(self.enc.encode(levels))

    # -- learning -----------------------------------------------------------
    def _add(self, c: int, q: np.ndarray, sign: int, shift: int) -> None:
        step = sign * (1 << shift)
        delta = np.where(q.astype(bool), step, -step)
        m = self.cfg.acc_max
        self.acc[c] = np.clip(self.acc[c] + delta, -m, m)
        self.n_updates += 1

    def step_hv(self, q: np.ndarray, label: int | None = None, *, learn: bool = False,
                mode: int = MODE_ACCUMULATE, shift: int = 0, margin_thr: int = 0):
        """Process ONE window exactly like the FPGA.  Returns (pred, best, second, dist)."""
        dist = self.distances(q)[0]
        pred, best, second = (int(v[0]) for v in self.decide(dist[None, :]))
        if learn and label is not None:
            label = int(label)
            if mode == MODE_ACCUMULATE:
                self._add(label, q, +1, shift)
            elif mode == MODE_ERROR_DRIVEN:
                if pred != label:
                    self._add(label, q, +1, shift)
                    self._add(pred, q, -1, shift)
                elif (second - best) < margin_thr:
                    self._add(label, q, +1, shift)
            else:
                raise ValueError(f"unknown learn mode {mode}")
        return pred, best, second, dist

    def step(self, levels: np.ndarray, label: int | None = None, **kw):
        return self.step_hv(self.enc.encode(levels)[0], label, **kw)

    def fit_stream(self, queries: np.ndarray, labels: np.ndarray, *, mode: int = MODE_ACCUMULATE,
                   shift: int = 0, margin_thr: int = 0, epochs: int = 1) -> np.ndarray:
        """Sequential (FPGA-order) training.  Returns pre-update predictions of the last epoch."""
        preds = np.zeros(len(labels), dtype=np.int64)
        for _ in range(epochs):
            for i, (q, y) in enumerate(zip(queries, labels)):
                preds[i] = self.step_hv(q, int(y), learn=True, mode=mode, shift=shift,
                                        margin_thr=margin_thr)[0]
        return preds

    def fit_accumulate_fast(self, queries: np.ndarray, labels: np.ndarray, shift: int = 0) -> None:
        """Vectorised mode-0 training.  Identical to fit_stream(mode=0) whenever no
        accumulator saturates mid-stream; otherwise falls back to the exact path."""
        m = self.cfg.acc_max
        step = 1 << shift
        for c in range(self.cfg.n_class):
            qc = queries[labels == c]
            if len(qc) == 0:
                continue
            if len(qc) * step + np.abs(self.acc[c]).max() > m:
                for q in qc:                       # exact, order within a class is irrelevant
                    self._add(c, q, +1, shift)
            else:
                ones = qc.sum(axis=0, dtype=np.int64)
                self.acc[c] += (step * (2 * ones - len(qc))).astype(np.int32)
                self.n_updates += len(qc)

    # -- persistence --------------------------------------------------------
    def save(self, path) -> None:
        np.savez_compressed(Path(path), acc=self.acc.astype(np.int16),
                            cfg=np.array(list(asdict(self.cfg).items()), dtype=object),
                            format_version=1)

    @classmethod
    def load(cls, path) -> "HDCModel":
        z = np.load(Path(path), allow_pickle=True)
        cfg = HDCConfig(**{k: int(v) for k, v in z["cfg"]})
        m = cls(cfg)
        m.acc[:] = z["acc"]
        return m

    def copy(self) -> "HDCModel":
        m = HDCModel.__new__(HDCModel)
        m.cfg, m.enc, m.acc, m.n_updates = self.cfg, self.enc, self.acc.copy(), self.n_updates
        return m


def flip_bits(bits: np.ndarray, rate: float, rng: np.random.Generator) -> np.ndarray:
    """Return a copy with each bit independently flipped with probability `rate`."""
    if rate <= 0:
        return bits.copy()
    return bits ^ (rng.random(bits.shape) < rate).astype(np.uint8)
