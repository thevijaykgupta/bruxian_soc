"""EMG conditioning: filtering, rectification, envelope, burst / episode detection.

All parameters are explicit and configurable; nothing here assumes that one
setting suits every dataset (see PreprocConfig presets at the bottom).

The burst / episode logic is an independent, compact re-implementation of the
ideas in Tinnitus-n-Sleep (MIT licence, (c) 2020 SIOPI SAS; tinnsleep.pipeline /
tinnsleep.events): adaptive amplitude thresholding of epoch RMS against a
running baseline, then merging bursts into phasic / tonic / mixed episodes
following the research diagnostic criteria of Lavigne et al. (1996).
Its output is a set of rule-based EMG-burst CANDIDATES, not clinical bruxism
ground truth.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import signal


@dataclass(frozen=True)
class PreprocConfig:
    band_hz: tuple[float, float] | None = (20.0, 95.0)   # None = no band-pass
    band_order: int = 4
    notch_hz: float | None = 50.0                         # None = no notch
    notch_q: float = 30.0
    envelope_lp_hz: float = 5.0
    zero_phase: bool = True


def bandpass(x: np.ndarray, fs: float, band, order: int = 4, zero_phase: bool = True) -> np.ndarray:
    lo, hi = band
    hi = min(hi, 0.49 * fs)
    if not 0 < lo < hi:
        raise ValueError(f"invalid band {band} for fs={fs}")
    sos = signal.butter(order, [lo, hi], btype="bandpass", fs=fs, output="sos")
    return signal.sosfiltfilt(sos, x, axis=0) if zero_phase else signal.sosfilt(sos, x, axis=0)


def notch(x: np.ndarray, fs: float, f0: float, q: float = 30.0, zero_phase: bool = True) -> np.ndarray:
    if f0 >= 0.5 * fs:
        return x                                   # mains frequency above Nyquist: nothing to remove
    b, a = signal.iirnotch(f0, q, fs=fs)
    return signal.filtfilt(b, a, x, axis=0) if zero_phase else signal.lfilter(b, a, x, axis=0)


def rectify(x: np.ndarray) -> np.ndarray:
    return np.abs(x)


def envelope(x_rect: np.ndarray, fs: float, lp_hz: float = 5.0, zero_phase: bool = True) -> np.ndarray:
    sos = signal.butter(2, lp_hz, btype="lowpass", fs=fs, output="sos")
    y = signal.sosfiltfilt(sos, x_rect, axis=0) if zero_phase else signal.sosfilt(sos, x_rect, axis=0)
    return np.maximum(y, 0.0)


def condition(x: np.ndarray, fs: float, cfg: PreprocConfig) -> dict:
    """raw -> {'filtered', 'rectified', 'envelope'} (each (n, ch))."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    y = x - np.median(x, axis=0, keepdims=True)
    if cfg.band_hz is not None:
        y = bandpass(y, fs, cfg.band_hz, cfg.band_order, cfg.zero_phase)
    if cfg.notch_hz is not None:
        y = notch(y, fs, cfg.notch_hz, cfg.notch_q, cfg.zero_phase)
    r = rectify(y)
    return {"filtered": y, "rectified": r, "envelope": envelope(r, fs, cfg.envelope_lp_hz, cfg.zero_phase)}


def mains_peak_ratio(x: np.ndarray, fs: float, f0: float = 50.0) -> float:
    """PSD at the mains frequency relative to its neighbourhood (justifies the notch)."""
    if f0 >= 0.5 * fs:
        return float("nan")
    f, p = signal.welch(x, fs=fs, nperseg=int(min(len(x), 4 * fs)), axis=0)
    p = p.mean(axis=1) if p.ndim > 1 else p
    at = p[(f > f0 - 1) & (f < f0 + 1)].max()
    near = np.median(p[((f > f0 - 8) & (f < f0 - 3)) | ((f > f0 + 3) & (f < f0 + 8))])
    return float(at / near)


# --------------------------------------------------------------------------
# Rule-based burst / episode detection (EMG-burst candidates)
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class BurstConfig:
    epoch_s: float = 0.25            # RMS epoch length
    baseline_s: float = 60.0         # running-baseline horizon
    baseline_pct: float = 50.0       # baseline = this percentile (median) of epoch RMS in the horizon
    k_threshold: float = 3.0         # burst if RMS > k * baseline
    min_burst_s: float = 0.25
    max_gap_s: float = 3.0           # bursts closer than this belong to one episode
    tonic_s: float = 2.0             # a burst longer than this is tonic


def epoch_rms(x: np.ndarray, fs: float, epoch_s: float) -> np.ndarray:
    n = int(round(epoch_s * fs))
    m = len(x) // n
    return np.sqrt((x[: m * n].reshape(m, n) ** 2).mean(axis=1))


def detect_bursts(x_filtered: np.ndarray, fs: float, cfg: BurstConfig = BurstConfig()) -> dict:
    """Adaptive amplitude thresholding on one channel.  Returns epoch-level results."""
    from scipy.ndimage import percentile_filter

    rms = epoch_rms(np.asarray(x_filtered).ravel(), fs, cfg.epoch_s)
    size = max(3, int(round(cfg.baseline_s / cfg.epoch_s)) | 1)
    base = percentile_filter(rms, cfg.baseline_pct, size=size, mode="nearest")
    base = np.maximum(base, 1e-12)
    active = rms > cfg.k_threshold * base
    bursts = _runs(active)
    min_ep = max(1, int(round(cfg.min_burst_s / cfg.epoch_s)))
    bursts = [(a, b) for a, b in bursts if b - a >= min_ep]
    return {"rms": rms, "baseline": base, "active": active, "epoch_s": cfg.epoch_s,
            "bursts_s": [(a * cfg.epoch_s, b * cfg.epoch_s) for a, b in bursts]}


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    d = np.diff(np.r_[0, mask.astype(np.int8), 0])
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def score_episodes(bursts_s: list[tuple[float, float]], cfg: BurstConfig = BurstConfig()) -> list[dict]:
    """Merge bursts into episodes and label them phasic / tonic / mixed.

    phasic: >= 3 bursts of 0.25-2 s ; tonic: >= 1 burst > 2 s ; mixed: both.
    """
    episodes, cur = [], []
    for b in bursts_s:
        if cur and b[0] - cur[-1][1] > cfg.max_gap_s:
            episodes.append(cur)
            cur = []
        cur.append(b)
    if cur:
        episodes.append(cur)
    out = []
    for ep in episodes:
        durs = [b - a for a, b in ep]
        n_tonic = sum(d > cfg.tonic_s for d in durs)
        n_phasic = sum(d <= cfg.tonic_s for d in durs)
        kind = ("mixed" if n_tonic and n_phasic >= 3 else "tonic" if n_tonic
                else "phasic" if n_phasic >= 3 else None)
        if kind:
            out.append({"start_s": ep[0][0], "end_s": ep[-1][1], "n_bursts": len(ep), "type": kind})
    return out


# Presets -------------------------------------------------------------------
# CAP Sleep chin EMG: sampling rate differs per recording (100-512 Hz); the pass
# band is clipped to 0.49*fs automatically.  50 Hz mains (recorded in Italy).
PRESET_CAP_CHIN = PreprocConfig(band_hz=(10.0, 100.0), notch_hz=50.0, envelope_lp_hz=5.0)
# Masseter surface EMG (intended BruxSense setting; adjust to the lab's amplifier):
PRESET_MASSETER = PreprocConfig(band_hz=(20.0, 450.0), notch_hz=50.0, envelope_lp_hz=5.0)
# HDC-EMG is distributed as envelopes: no filtering is applied.
PRESET_ENVELOPE_INPUT = PreprocConfig(band_hz=None, notch_hz=None)
