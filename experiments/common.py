"""Shared helpers for the experiment scripts (fold preparation, I/O, plotting defaults)."""
from __future__ import annotations

import json
import platform
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from p34hdc.evaluation import metrics as M                      # noqa: E402
from p34hdc.evaluation.protocol import TASKS, SubjectData, build_subjects, task_labels  # noqa: E402
from p34hdc.features.emg_features import Quantizer                 # noqa: E402
from p34hdc.hdc.core import Encoder, HDCConfig                     # noqa: E402

RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
DIMS = [1000, 2000, 4000, 6000, 8000, 10000]
DEPLOY_D = 2000
N_FEAT, N_FRAMES, N_LEVELS = 8, 4, 16
# Frozen hyper-parameters (chosen in a development run on this same 5-subject
# dataset and then fixed; see docs/EXPERIMENT_METHODOLOGY.md, "Limitations").
INIT_MAG = 16
DATASET_NOTE = ("PROXY DATA: HDC-EMG forearm gesture dataset (Rahimi et al. 2016), 5 subjects. "
                "Not masseter EMG, not sleep bruxism. Verifies algorithms only; no clinical claim.")


def hdc_config(D: int, task: str, seed: int | None = None, acc_w: int = 8) -> HDCConfig:
    kw = dict(D=D, n_feat=N_FEAT, n_frames=N_FRAMES, n_levels=N_LEVELS, n_class=TASKS[task], acc_w=acc_w)
    if seed is not None:
        kw["seed"] = seed
    return HDCConfig(**kw)


def encode_chunked(enc: Encoder, levels: np.ndarray, chunk: int = 1000) -> np.ndarray:
    out = np.empty((len(levels), enc.cfg.D), dtype=np.uint8)
    for i in range(0, len(levels), chunk):
        out[i:i + chunk] = enc.encode(levels[i:i + chunk])
    return out


@dataclass
class Fold:
    subject: str
    Xtr: np.ndarray       # float features of the 4 training subjects (n, T, F)
    ytr: np.ndarray
    Xte: np.ndarray       # float features of the held-out subject
    yte: np.ndarray
    is_adapt: np.ndarray  # held-out subject: adaptation pool mask (else test)
    segment: np.ndarray
    quantizer: Quantizer
    Ltr: np.ndarray       # quantised levels
    Lte: np.ndarray
    hop_s: float
    window_s: float


_SUBJECTS: list[SubjectData] | None = None


def subjects() -> list[SubjectData]:
    global _SUBJECTS
    if _SUBJECTS is None:
        _SUBJECTS = build_subjects()
    return _SUBJECTS


def loso_folds(task: str) -> list[Fold]:
    subs = subjects()
    folds = []
    for i, te in enumerate(subs):
        tr = [s for j, s in enumerate(subs) if j != i]
        Xtr = np.concatenate([s.X for s in tr])
        ytr = np.concatenate([task_labels(s.y_raw, task) for s in tr])
        qz = Quantizer(N_LEVELS).fit(Xtr)                      # training subjects only
        folds.append(Fold(te.subject, Xtr, ytr, te.X, task_labels(te.y_raw, task), te.is_adapt, te.segment,
                          qz, qz.transform(Xtr), qz.transform(te.X), te.hop_s, te.window_s))
    return folds


def score(task: str, y_true, y_pred) -> float:
    """Headline scalar: balanced accuracy (robust to the class imbalance of both tasks)."""
    if TASKS[task] == 2:
        return M.binary_metrics(y_true, y_pred)["balanced_accuracy"]
    return M.multiclass_metrics(y_true, y_pred, TASKS[task])["balanced_accuracy"]


def false_alarm_events(y_true, y_pred, segment) -> int:
    """Event-level false alarms: runs of consecutive positive predictions inside a
    true-negative segment count once."""
    y_true, y_pred, segment = map(np.asarray, (y_true, y_pred, segment))
    fp = (y_true == 0) & (y_pred == 1)
    n = 0
    for s in np.unique(segment[fp]):
        m = fp[segment == s].astype(np.int8)
        n += int((np.diff(np.r_[0, m]) == 1).sum())
    return n


def env_info() -> dict:
    import scipy
    import sklearn

    return {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__,
            "sklearn": sklearn.__version__, "platform": platform.platform(), "processor": platform.processor(),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")}


def save_json(name: str, obj: dict) -> Path:
    RESULTS.mkdir(exist_ok=True)
    obj = {"dataset_note": DATASET_NOTE, "environment": env_info(), **obj}
    path = RESULTS / name
    path.write_text(json.dumps(obj, indent=1, default=_np_default), encoding="utf-8")
    print(f"[saved] {path.relative_to(ROOT)}")
    return path


def _np_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def new_figure(figsize=(6.4, 4.2)):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"figure.dpi": 130, "axes.grid": True, "grid.alpha": 0.3, "font.size": 9,
                         "axes.spines.top": False, "axes.spines.right": False})
    fig, ax = plt.subplots(figsize=figsize)
    return plt, fig, ax


def save_fig(fig, name: str) -> Path:
    FIGURES.mkdir(exist_ok=True)
    path = FIGURES / name
    fig.tight_layout()
    fig.savefig(path)
    print(f"[figure] {path.relative_to(ROOT)}")
    return path
