"""Experimental protocol on the HDC-EMG dataset (a PROXY for labelled masseter EMG).

No labelled masseter sleep-bruxism dataset is available to this project (see
datasets/DATASET_INVENTORY.md), so every supervised experiment uses the Rahimi
forearm-gesture dataset, whose structure (bursts of muscle activity separated
by rest, several subjects) lets the algorithms be verified.  Results on it say
nothing about clinical bruxism-detection performance.

Tasks
    target   binary: gesture label 2 ("event") vs rest + the other gestures
             ("non-event").  Mimics detecting one stereotyped activity among
             rest and confounding activity.  Deployment configuration (C = 2).
    rest     binary: any contraction vs rest.
    gesture  5-class gesture recognition (comparison with the HDC-EMG literature).

Splits
    * leave-one-subject-out (LOSO): factory model from 4 subjects, tested on the 5th;
    * within the held-out subject, trials (contiguous label segments) are split
      chronologically per class: first half = adaptation pool, second half =
      test.  Windows never span two trials, so adaptation and test windows
      share no samples.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..acquisition.loaders import HDC_EMG_REST_LABEL, PROJECT_ROOT, load_hdc_emg
from ..features.emg_features import ENVELOPE_FEATURES, WindowSet, make_windows

FRAME_LEN = 50        # samples = 100 ms at 500 Hz
N_FRAMES = 4          # window = 400 ms
HOP_FRAMES = 1        # 100 ms hop
TASKS = {"target": 2, "rest": 2, "gesture": 5}


@dataclass
class SubjectData:
    subject: str
    X: np.ndarray           # (n, T, F) float features
    y_raw: np.ndarray       # original labels 1..5
    segment: np.ndarray
    t_start: np.ndarray
    is_adapt: np.ndarray    # bool: window belongs to the adaptation pool (else test)
    window_s: float
    hop_s: float


def task_labels(y_raw: np.ndarray, task: str) -> np.ndarray:
    if task == "target":
        return (y_raw == 2).astype(np.int64)
    if task == "rest":
        return (y_raw != HDC_EMG_REST_LABEL).astype(np.int64)
    if task == "gesture":
        return (y_raw - 1).astype(np.int64)
    raise ValueError(task)


def chronological_trial_split(y_raw: np.ndarray, segment: np.ndarray, adapt_frac: float = 0.5) -> np.ndarray:
    """Per class, the earliest `adapt_frac` of trials -> adaptation pool."""
    is_adapt = np.zeros(len(y_raw), dtype=bool)
    for c in np.unique(y_raw):
        segs = np.unique(segment[y_raw == c])          # segment ids increase with time
        n_adapt = max(1, int(np.floor(len(segs) * adapt_frac)))
        is_adapt |= np.isin(segment, segs[:n_adapt])
    return is_adapt


def build_subjects(kinds=ENVELOPE_FEATURES, frame_len=FRAME_LEN, n_frames=N_FRAMES,
                   hop_frames=HOP_FRAMES) -> list[SubjectData]:
    out = []
    for rec in load_hdc_emg():
        ws: WindowSet = make_windows(rec.data, rec.labels, rec.fs, frame_len=frame_len, n_frames=n_frames,
                                     hop_frames=hop_frames, kinds=kinds, ch_names=rec.ch_names)
        out.append(SubjectData(rec.subject, ws.X, ws.y, ws.segment, ws.t_start,
                               chronological_trial_split(ws.y, ws.segment),
                               frame_len * n_frames / rec.fs, frame_len * hop_frames / rec.fs))
    return out


def write_split_manifest(subjects: list[SubjectData], path: Path | None = None) -> Path:
    """Persist the exact split (segment ids) for provenance / leakage audit."""
    path = path or PROJECT_ROOT / "datasets" / "splits" / "hdc_emg_loso_trial_split.json"
    man = {"dataset": "HDC-EMG (Rahimi et al. 2016)", "protocol": "LOSO + chronological per-class trial split",
           "frame_len_samples": FRAME_LEN, "n_frames": N_FRAMES, "hop_frames": HOP_FRAMES, "subjects": {}}
    for s in subjects:
        a_seg = sorted(set(s.segment[s.is_adapt].tolist()))
        t_seg = sorted(set(s.segment[~s.is_adapt].tolist()))
        assert not set(a_seg) & set(t_seg), "segment leakage between adaptation and test"
        man["subjects"][s.subject] = {
            "n_windows": int(len(s.y_raw)), "n_adapt": int(s.is_adapt.sum()), "n_test": int((~s.is_adapt).sum()),
            "adapt_segments": a_seg, "test_segments": t_seg,
            "windows_per_label": {int(c): int((s.y_raw == c).sum()) for c in np.unique(s.y_raw)},
            "segment_overlap": 0}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(man, indent=1), encoding="utf-8")
    return path
