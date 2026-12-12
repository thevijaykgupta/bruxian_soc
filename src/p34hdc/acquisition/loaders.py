"""Dataset readers.  Raw files are never modified.

load_hdc_emg      Rahimi et al. forearm-EMG gesture dataset (upstream/HDC-EMG/dataset.mat, GPLv3)
read_edf_channels EDF reader (MNE) with explicit channel validation
parse_cap_txt     CAP Sleep Database scoring file -> sleep-stage / CAP-phase table
find_bruxsense    locate the private BruxSense laboratory dataset (never fabricated)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
HDC_EMG_MAT = PROJECT_ROOT / "upstream" / "HDC-EMG" / "dataset.mat"
CAP_DIR = PROJECT_ROOT / "datasets" / "raw" / "capslpdb"
BRUXSENSE_DIR = PROJECT_ROOT / "datasets" / "raw" / "bruxsense"

HDC_EMG_FS = 500.0          # Hz, as stated by Rahimi et al. (ICRC 2016); not stored in the .mat file
HDC_EMG_REST_LABEL = 1      # verified empirically: lowest mean amplitude in every subject


@dataclass
class Recording:
    subject: str
    data: np.ndarray        # (n_samples, n_channels) float64
    labels: np.ndarray | None   # (n_samples,) int, or None when no sample labels exist
    fs: float
    ch_names: list[str]
    units: str = "a.u."


def load_hdc_emg(path: Path | str = HDC_EMG_MAT) -> list[Recording]:
    """Five subjects, 4 forearm channels, labels 1..5 (1 = rest).

    NOTE: the published signals are already rectified + smoothed envelopes
    (non-negative, >95 % of power below 1 Hz), so raw-EMG features such as
    zero crossings are not applicable to this dataset.
    """
    import scipy.io as sio

    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Run: git clone https://github.com/abbas-rahimi/HDC-EMG upstream/HDC-EMG")
    m = sio.loadmat(path)
    recs = []
    for s in range(1, 6):
        recs.append(Recording(f"S{s}", np.asarray(m[f"COMPLETE_{s}"], dtype=np.float64),
                              np.asarray(m[f"LABEL_{s}"]).ravel().astype(np.int64),
                              HDC_EMG_FS, [f"ch{i + 1}" for i in range(4)]))
    return recs


def edf_info(path: Path | str) -> dict:
    """Header-only inspection of an EDF file."""
    import mne

    raw = mne.io.read_raw_edf(str(path), preload=False, verbose="ERROR")
    return {
        "file": Path(path).name,
        "n_channels": len(raw.ch_names),
        "ch_names": list(raw.ch_names),
        "sfreq_hz": float(raw.info["sfreq"]),
        "duration_s": float(raw.n_times / raw.info["sfreq"]),
        "duration_h": round(float(raw.n_times / raw.info["sfreq"]) / 3600, 3),
        "meas_date": str(raw.info["meas_date"]),
        "highpass_hz": float(raw.info["highpass"]),
        "lowpass_hz": float(raw.info["lowpass"]),
    }


def edf_header_audit(path: Path | str) -> dict:
    """Read the EDF header directly (no third-party parser) and audit it.

    Reports the NATIVE per-channel sampling rate and acquisition pre-filter, and
    compares the record count declared in the header with what the file size
    actually holds (some CAP Sleep files are shorter than their header claims).
    """
    import os

    path = Path(path)
    with path.open("rb") as f:
        h = f.read(256)
        ns, nrec, dur, hdr = int(h[252:256]), int(h[236:244]), float(h[244:252]), int(h[184:192])

        def field(w):
            b = f.read(w * ns)
            return [b[i * w:(i + 1) * w].decode("latin-1").strip() for i in range(ns)]

        labels, trans, dim = field(16), field(80), field(8)
        for _ in range(4):
            field(8)
        pref, nsamp = field(80), [int(v) for v in field(8)]
    actual = (os.path.getsize(path) - hdr) / (2 * sum(nsamp))
    return {
        "start_date": h[168:176].decode("latin-1"), "start_time": h[176:184].decode("latin-1"),
        "record_duration_s": dur, "records_declared_in_header": nrec, "records_present_in_file": round(actual, 2),
        "hours_declared": round(nrec * dur / 3600, 3), "hours_present": round(actual * dur / 3600, 3),
        "truncated": actual < nrec - 1,
        "channels": [{"label": lb, "native_fs_hz": n / dur, "unit": d, "prefilter": pf, "transducer": t}
                     for lb, n, d, pf, t in zip(labels, nsamp, dim, pref, trans)],
    }


def clock_to_offset_s(clock: str, start_time: str) -> float:
    """Seconds from EDF start ('hh.mm.ss') to an annotation clock time, across midnight."""
    def sec(t):
        hh, mm, ss = (int(v) for v in t.replace(":", ".").split("."))
        return hh * 3600 + mm * 60 + ss
    return float((sec(clock) - sec(start_time)) % 86400)


def find_emg_channels(ch_names: list[str]) -> list[str]:
    """Channels whose label denotes an EMG derivation (case-insensitive)."""
    pat = re.compile(r"emg|chin|ment|masseter|mass|tib", re.I)
    return [c for c in ch_names if pat.search(c)]


def read_edf_channels(path: Path | str, channels: list[str], tmin: float = 0.0,
                      tmax: float | None = None) -> Recording:
    """Read named channels at their NATIVE sampling rate, in physical units.

    A minimal EDF reader (16-bit records) is used on purpose: generic readers
    resample mixed-rate files to the highest rate, which would misreport the EMG
    sampling frequency.  Truncated files are read up to the last complete record.
    All requested channels must share one sampling rate.
    """
    import os

    path = Path(path)
    with path.open("rb") as f:
        h = f.read(256)
        ns, dur, hdr = int(h[252:256]), float(h[244:252]), int(h[184:192])

        def field(w, conv=str):
            raw = f.read(w * ns)
            return [conv(raw[i * w:(i + 1) * w].decode("latin-1").strip()) for i in range(ns)]

        labels, _, dim = field(16), field(80), field(8)
        pmin, pmax, dmin, dmax = field(8, float), field(8, float), field(8, float), field(8, float)
        field(80)
        nsamp = field(8, int)
    missing = [c for c in channels if c not in labels]
    if missing:
        raise KeyError(f"{path.name}: channel(s) {missing} not present; have {labels}")
    idx = [labels.index(c) for c in channels]
    if len({nsamp[i] for i in idx}) != 1:
        raise ValueError("requested channels have different sampling rates")
    rec_len = sum(nsamp)
    n_rec = (os.path.getsize(path) - hdr) // (2 * rec_len)
    fs = nsamp[idx[0]] / dur
    r0 = int(tmin // dur)
    r1 = n_rec if tmax is None else min(n_rec, int(np.ceil(tmax / dur)))
    mm = np.memmap(path, dtype="<i2", mode="r", offset=hdr, shape=(n_rec, rec_len))
    offs = np.cumsum([0] + nsamp)
    cols = []
    for i in idx:
        dig = np.asarray(mm[r0:r1, offs[i]:offs[i + 1]], dtype=np.float64).reshape(-1)
        gain = (pmax[i] - pmin[i]) / (dmax[i] - dmin[i])
        phys = (dig - dmin[i]) * gain + pmin[i]
        if dim[i].lower() == "mv":
            phys *= 1e3
        cols.append(phys)
    del mm
    return Recording(path.stem, np.stack(cols, axis=1), None, float(fs), list(channels), "uV")


def parse_cap_txt(path: Path | str) -> list[dict]:
    """Parse a CAP Sleep Database scoring file.

    Returns rows {stage, time, event, duration_s, location}.  These are
    SLEEP-STAGE and CAP A-PHASE annotations.  They are NOT bruxism labels and
    must never be used as such.
    """
    rows, header = [], None
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        cols = [c.strip() for c in line.split("\t")]
        if header is None:
            if cols and cols[0].lower().startswith("sleep stage"):
                header = [c.lower() for c in cols]
            continue
        if len(cols) < 4:
            continue
        row = dict(zip(header, cols))
        try:
            dur = float(row.get("duration[s]", "nan"))
        except ValueError:
            dur = float("nan")
        rows.append({"stage": row.get("sleep stage", ""), "time": row.get("time [hh:mm:ss]", ""),
                     "event": row.get("event", ""), "duration_s": dur, "location": row.get("location", "")})
    return rows


def find_bruxsense(root: Path | str = BRUXSENSE_DIR) -> dict:
    """Report whether the private BruxSense laboratory dataset is present.

    The dataset is NOT public and is never simulated.  Place the files under
    datasets/raw/bruxsense/ (see datasets/README.md for the required contents).
    """
    root = Path(root)
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.name.lower() != "readme.md") if root.exists() else []
    return {"available": bool(files), "root": str(root), "n_files": len(files),
            "files": [str(p.relative_to(root)) for p in files[:50]]}
