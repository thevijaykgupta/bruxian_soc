#!/usr/bin/env python3
"""Inspect every locally available dataset and write datasets/metadata/*.json.

Reports facts read from the files themselves (channels, sampling rates,
durations, annotation vocabulary).  Nothing is assumed; missing datasets are
reported as missing.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from p34hdc.acquisition import loaders as L                    # noqa: E402

META = ROOT / "datasets" / "metadata"


def inspect_cap() -> dict:
    out = {"dataset": "CAP Sleep Database v1.0.0", "dir": str(L.CAP_DIR.relative_to(ROOT)), "records": {}}
    for edf in sorted(L.CAP_DIR.glob("*.edf")):
        try:
            info = L.edf_info(edf)
        except Exception as e:                                # noqa: BLE001
            out["records"][edf.stem] = {"error": f"{type(e).__name__}: {e}"}
            continue
        emg = L.find_emg_channels(info["ch_names"])
        audit = L.edf_header_audit(edf)
        native = {c["label"]: c for c in audit["channels"]}
        rec = {**info, "emg_like_channels": emg, "header_audit": audit,
               "emg_native_fs_hz": {c: native[c]["native_fs_hz"] for c in emg if c in native},
               "emg_acquisition_prefilter": {c: native[c]["prefilter"] for c in emg if c in native},
               "has_masseter_channel": any("mass" in c.lower() for c in info["ch_names"])}
        txt = edf.with_suffix(".txt")
        if txt.exists():
            rows = L.parse_cap_txt(txt)
            ev = Counter(r["event"] for r in rows)
            rec["annotation_rows"] = len(rows)
            if rows:
                rec["annotation_first_clock"], rec["annotation_last_clock"] = rows[0]["time"], rows[-1]["time"]
                rec["annotation_start_offset_s"] = L.clock_to_offset_s(rows[0]["time"], audit["start_time"])
            rec["annotation_event_types"] = dict(ev.most_common())
            rec["sleep_stage_counts"] = dict(Counter(r["stage"] for r in rows if r["event"].startswith("SLEEP")))
            rec["contains_bruxism_event_labels"] = any("brux" in k.lower() or "rmma" in k.lower() for k in ev)
        out["records"][edf.stem] = rec
        print(f"  {edf.name}: {info['n_channels']} ch, {audit['hours_present']} h present "
              f"({audit['hours_declared']} h declared{', TRUNCATED' if audit['truncated'] else ''}), "
              f"EMG={rec['emg_native_fs_hz']} prefilter={list(rec['emg_acquisition_prefilter'].values())}, "
              f"annotations={rec.get('annotation_rows')}")
    out["n_records"] = len(out["records"])
    out["scientific_note"] = ("Chin/submental EMG only (no masseter channel). Annotations are sleep stages and CAP "
                              "A-phases; there are NO bruxism event labels. Valid uses: signal-processing "
                              "demonstration and unsupervised EMG-burst statistics. Invalid: supervised bruxism "
                              "detection metrics, event labels derived from sleep stages, generalisation claims "
                              "from two bruxism patients.")
    return out


def inspect_hdc_emg() -> dict:
    if not L.HDC_EMG_MAT.exists():
        return {"dataset": "HDC-EMG", "available": False}
    out = {"dataset": "HDC-EMG (Rahimi et al., ICRC 2016)", "available": True, "license": "GPLv3",
           "fs_hz_from_publication": L.HDC_EMG_FS, "subjects": {}}
    for r in L.load_hdc_emg():
        seg = np.cumsum(np.r_[0, np.diff(r.labels) != 0])
        out["subjects"][r.subject] = {
            "n_samples": int(len(r.labels)), "n_channels": int(r.data.shape[1]),
            "duration_s_at_500hz": round(len(r.labels) / r.fs, 1),
            "label_counts": {int(c): int((r.labels == c).sum()) for c in np.unique(r.labels)},
            "n_segments": int(seg.max() + 1), "min_value": float(r.data.min()), "max_value": float(r.data.max()),
            "nan_count": int(np.isnan(r.data).sum()),
            "mean_amplitude_per_label": {int(c): round(float(r.data[r.labels == c].mean()), 4)
                                         for c in np.unique(r.labels)}}
    out["note"] = ("Forearm EMG, 4 channels, 5 labels (1 = rest: lowest mean amplitude in every subject). Signals are "
                   "already rectified/smoothed envelopes (non-negative). Used ONLY as a proxy for algorithm "
                   "verification; it is not sleep-bruxism data.")
    return out


def main() -> int:
    META.mkdir(parents=True, exist_ok=True)
    print("CAP Sleep Database:")
    cap = inspect_cap()
    (META / "capslpdb_inspection.json").write_text(json.dumps(cap, indent=1), encoding="utf-8")
    print("HDC-EMG:")
    emg = inspect_hdc_emg()
    (META / "hdc_emg_inspection.json").write_text(json.dumps(emg, indent=1), encoding="utf-8")
    for s, d in emg.get("subjects", {}).items():
        print(f"  {s}: {d['n_samples']} samples, {d['n_segments']} segments, labels {d['label_counts']}")
    brux = L.find_bruxsense()
    (META / "bruxsense_status.json").write_text(json.dumps(brux, indent=1), encoding="utf-8")
    print(f"BruxSense: {'FOUND ' + str(brux['n_files']) + ' files' if brux['available'] else 'NOT AVAILABLE'} "
          f"({brux['root']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
