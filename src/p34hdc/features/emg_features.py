"""Frame-level EMG features, window assembly and feature quantisation.

Time-domain set (Hudgins): RMS, MAV, WL, ZC, SSC.  Spectral: mean frequency (MNF).
Envelope set (for datasets distributed as envelopes, e.g. HDC-EMG): MAV, WL.

A *window* handed to the HDC encoder is T consecutive frames x F features
(F = n_channels * n_feature_kinds), quantised to Q integer levels.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

RAW_FEATURES = ("rms", "mav", "wl", "zc", "ssc", "mnf")
ENVELOPE_FEATURES = ("mav", "wl")


def frame_signal(x: np.ndarray, frame_len: int, hop: int | None = None) -> np.ndarray:
    """(n, ch) -> (n_frames, frame_len, ch) using a strided view (no copy)."""
    hop = hop or frame_len
    x = np.asarray(x)
    if x.ndim == 1:
        x = x[:, None]
    n = 1 + (len(x) - frame_len) // hop if len(x) >= frame_len else 0
    idx = np.arange(frame_len)[None, :] + hop * np.arange(n)[:, None]
    return x[idx]


def frame_features(frames: np.ndarray, fs: float, kinds=RAW_FEATURES, deadband: float = 0.0) -> np.ndarray:
    """frames (n, L, ch) -> features (n, ch * len(kinds)); column order = channel-major."""
    d1 = np.diff(frames, axis=1)
    out = []
    for k in kinds:
        if k == "rms":
            v = np.sqrt((frames ** 2).mean(axis=1))
        elif k == "mav":
            v = np.abs(frames).mean(axis=1)
        elif k == "wl":
            v = np.abs(d1).sum(axis=1)
        elif k == "zc":
            s = frames[:, :-1] * frames[:, 1:] < 0
            v = (s & (np.abs(d1) > deadband)).sum(axis=1).astype(float)
        elif k == "ssc":
            s = d1[:, :-1] * d1[:, 1:] < 0
            big = (np.abs(d1[:, :-1]) > deadband) | (np.abs(d1[:, 1:]) > deadband)
            v = (s & big).sum(axis=1).astype(float)
        elif k == "mnf":
            spec = np.abs(np.fft.rfft(frames * np.hanning(frames.shape[1])[None, :, None], axis=1)) ** 2
            f = np.fft.rfftfreq(frames.shape[1], 1.0 / fs)[None, :, None]
            v = (spec * f).sum(axis=1) / np.maximum(spec.sum(axis=1), 1e-30)
        else:
            raise ValueError(f"unknown feature '{k}'")
        out.append(v)
    feats = np.stack(out, axis=2)                      # (n, ch, kinds)
    return feats.reshape(feats.shape[0], -1)


def feature_names(ch_names, kinds) -> list[str]:
    return [f"{c}:{k}" for c in ch_names for k in kinds]


@dataclass
class WindowSet:
    X: np.ndarray               # (n_windows, T, F) float features
    y: np.ndarray               # (n_windows,) int labels (-1 = unlabelled)
    segment: np.ndarray         # (n_windows,) id of the contiguous label segment (trial)
    t_start: np.ndarray         # (n_windows,) window start time in seconds
    names: list[str] = field(default_factory=list)


def make_windows(data: np.ndarray, labels: np.ndarray | None, fs: float, *, frame_len: int,
                 n_frames: int, hop_frames: int = 1, kinds=RAW_FEATURES, ch_names=None,
                 deadband: float = 0.0) -> WindowSet:
    """Non-overlapping frames -> sliding windows of n_frames frames.

    With sample labels, only label-pure windows that lie inside ONE contiguous
    label segment are kept, so windows of different trials never share samples.
    """
    frames = frame_signal(data, frame_len)
    feats = frame_features(frames, fs, kinds, deadband)
    nfr = len(feats)
    starts = np.arange(0, nfr - n_frames + 1, hop_frames)
    X = np.stack([feats[s:s + n_frames] for s in starts]) if len(starts) else np.zeros((0, n_frames, feats.shape[1]))
    t0 = starts * frame_len / fs
    names = feature_names(ch_names or [f"ch{i}" for i in range(frames.shape[2])], kinds)
    if labels is None:
        return WindowSet(X, -np.ones(len(starts), dtype=np.int64), np.zeros(len(starts), dtype=np.int64), t0, names)
    labels = np.asarray(labels)
    seg_id = np.cumsum(np.r_[0, np.diff(labels) != 0])
    lab_fr = frame_signal(labels, frame_len)[..., 0]
    seg_fr = frame_signal(seg_id, frame_len)[..., 0]
    pure_fr = (seg_fr.min(axis=1) == seg_fr.max(axis=1))
    keep, y, seg = [], [], []
    for i, s in enumerate(starts):
        sl = slice(s, s + n_frames)
        if pure_fr[sl].all() and seg_fr[s, 0] == seg_fr[s + n_frames - 1, 0]:
            keep.append(i)
            y.append(lab_fr[s, 0])
            seg.append(seg_fr[s, 0])
    keep = np.array(keep, dtype=np.int64)
    return WindowSet(X[keep], np.array(y, dtype=np.int64), np.array(seg, dtype=np.int64), t0[keep], names)


class Quantizer:
    """Per-feature linear quantiser to Q levels between robust percentiles.

    Fitted on TRAINING data only.  `log=True` applies log1p first (amplitude
    features are heavy-tailed).  The identical integer levels are what the PS
    sends to the FPGA, so this class is part of the SW/HW contract.
    """

    def __init__(self, n_levels: int = 16, lo_pct: float = 1.0, hi_pct: float = 99.0, log: bool = True):
        self.n_levels, self.lo_pct, self.hi_pct, self.log = n_levels, lo_pct, hi_pct, log
        self.lo = self.hi = None

    def _t(self, X):
        X = np.asarray(X, dtype=np.float64)
        return np.log1p(np.maximum(X, 0.0)) if self.log else X

    def fit(self, X: np.ndarray) -> "Quantizer":
        Z = self._t(X).reshape(-1, X.shape[-1])
        self.lo = np.percentile(Z, self.lo_pct, axis=0)
        self.hi = np.percentile(Z, self.hi_pct, axis=0)
        self.hi = np.where(self.hi - self.lo < 1e-12, self.lo + 1.0, self.hi)
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        if self.lo is None:
            raise RuntimeError("Quantizer is not fitted")
        Z = (self._t(X) - self.lo) / (self.hi - self.lo)
        return np.clip(np.floor(Z * self.n_levels), 0, self.n_levels - 1).astype(np.int64)

    def to_dict(self) -> dict:
        return {"n_levels": self.n_levels, "lo_pct": self.lo_pct, "hi_pct": self.hi_pct, "log": self.log,
                "lo": self.lo.tolist(), "hi": self.hi.tolist()}

    @classmethod
    def from_dict(cls, d: dict) -> "Quantizer":
        q = cls(d["n_levels"], d["lo_pct"], d["hi_pct"], d["log"])
        q.lo, q.hi = np.array(d["lo"]), np.array(d["hi"])
        return q

    def save(self, path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path) -> "Quantizer":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
