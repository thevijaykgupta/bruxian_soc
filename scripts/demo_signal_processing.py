#!/usr/bin/env python3
"""Signal-processing demonstrations (figures + summary JSON).

CAP Sleep (chin EMG, NO bruxism labels) -> demonstration only:
    raw / filtered / rectified + envelope / frame + window boundaries / rule-based
    burst CANDIDATES, hypnogram with candidate density, feature distributions.
    No supervised detection metric is computed from this dataset.

HDC-EMG (labelled forearm gestures) -> annotated events, window boundaries,
    quantised feature levels as sent to the FPGA.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import matplotlib                                              # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt                                # noqa: E402

from p34hdc.acquisition import loaders as L                    # noqa: E402
from p34hdc.features.emg_features import (ENVELOPE_FEATURES, RAW_FEATURES, Quantizer, frame_features,  # noqa: E402
                                          frame_signal, make_windows)
from p34hdc.preprocessing import emg as P                      # noqa: E402

FIG = ROOT / "figures"
plt.rcParams.update({"figure.dpi": 130, "font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
STAGE_ORDER = ["W", "R", "S1", "S2", "S3", "S4"]


def stage_timeline(rows, edf_start_time: str) -> tuple[np.ndarray, list[str]]:
    """30-s sleep-stage epochs, placed on the EDF time axis using the clock times."""
    ep = [r for r in rows if r["event"].startswith("SLEEP") and r["duration_s"] == 30]
    t = np.array([L.clock_to_offset_s(r["time"], edf_start_time) for r in ep])
    return t, [r["stage"] for r in ep]


def cap_demo(rec_name: str) -> dict | None:
    edf = L.CAP_DIR / f"{rec_name}.edf"
    if not edf.exists():
        print(f"  {rec_name}: not downloaded, skipped")
        return None
    ch_names = [c["label"] for c in L.edf_header_audit(edf)["channels"]]
    emg_ch = L.find_emg_channels(ch_names)
    if not emg_ch:
        print(f"  {rec_name}: no EMG channel among {ch_names}, skipped")
        return {"record": rec_name, "status": "no EMG channel", "channels": ch_names}
    ch = emg_ch[0]
    rec = L.read_edf_channels(edf, [ch])
    fs, x = rec.fs, rec.data[:, 0]
    ratio = P.mains_peak_ratio(x, fs, 50.0)
    cfg = P.PRESET_CAP_CHIN if fs > 110 else P.PreprocConfig(band_hz=(10.0, 0.45 * fs), notch_hz=None)
    use_notch = cfg.notch_hz is not None and np.isfinite(ratio) and ratio > 3.0
    cfg = P.PreprocConfig(cfg.band_hz, cfg.band_order, cfg.notch_hz if use_notch else None,
                          cfg.notch_q, cfg.envelope_lp_hz)
    sig = P.condition(x, fs, cfg)
    filt = sig["filtered"][:, 0]
    det = P.detect_bursts(filt, fs)
    episodes = P.score_episodes(det["bursts_s"])
    hours = len(x) / fs / 3600

    # ---- figure 1: processing chain around the strongest candidate episode ----
    if episodes:
        ep = max(episodes, key=lambda e: e["n_bursts"])
        t0 = max(0.0, ep["start_s"] - 8.0)
    else:
        t0 = float(np.argmax(det["rms"]) * det["epoch_s"]) - 10.0
    t0 = max(0.0, t0)
    t1 = min(len(x) / fs, t0 + 30.0)
    sl = slice(int(t0 * fs), int(t1 * fs))
    tt = np.arange(sl.start, sl.stop) / fs
    frame_s, n_frames = 0.25, 4
    fig, axs = plt.subplots(4, 1, figsize=(8.2, 7.2), sharex=True)
    axs[0].plot(tt, x[sl], lw=0.4, color="#555")
    axs[0].set_title(f"{rec_name} - channel '{ch}' (chin/submental EMG, fs={fs:g} Hz) - raw")
    axs[1].plot(tt, filt[sl], lw=0.4, color="#2a6f97")
    axs[1].set_title(f"band-pass {cfg.band_hz[0]:g}-{min(cfg.band_hz[1], 0.49 * fs):g} Hz"
                     + (f" + 50 Hz notch (mains peak ratio {ratio:.1f})" if use_notch else
                        f" (no notch: mains peak ratio {ratio:.1f} <= 3)"))
    axs[2].plot(tt, sig["rectified"][sl, 0], lw=0.3, color="#bbb", label="rectified")
    axs[2].plot(tt, sig["envelope"][sl, 0], lw=1.0, color="#b0413e", label=f"envelope (LP {cfg.envelope_lp_hz:g} Hz)")
    axs[2].legend(loc="upper right", fontsize=7)
    axs[2].set_title("rectified signal and envelope")
    e0, e1 = int(t0 / det["epoch_s"]), int(t1 / det["epoch_s"])
    te = (np.arange(e0, e1) + 0.5) * det["epoch_s"]
    axs[3].plot(te, det["rms"][e0:e1], drawstyle="steps-mid", color="#2a6f97", lw=0.9, label="frame RMS (0.25 s)")
    axs[3].plot(te, 3.0 * det["baseline"][e0:e1], "--", color="#c98b2b", lw=0.9, label="3 x adaptive baseline")
    for k, fb in enumerate(np.arange(t0, t1, frame_s)):
        axs[3].axvline(fb, color="#000", alpha=0.25 if k % n_frames == 0 else 0.06, lw=0.8 if k % n_frames == 0 else 0.4)
    for a, b in det["bursts_s"]:
        if b > t0 and a < t1:
            for ax in axs[1:]:
                ax.axvspan(max(a, t0), min(b, t1), color="#5a8f3d", alpha=0.18)
    axs[3].set_title("0.25 s frames (thin), 1 s windows (bold), rule-based burst CANDIDATES (green; not ground truth)",
                     fontsize=7)
    axs[3].legend(loc="upper right", fontsize=7)
    axs[3].set_xlabel("time since recording start (s)")
    for ax in axs[:3]:
        ax.set_ylabel("uV")
    fig.tight_layout()
    fig.savefig(FIG / f"SP_{rec_name}_processing_chain.png")
    plt.close(fig)

    # ---- figure 2: whole night: hypnogram (sleep stages) + candidate density ----
    summary = {"record": rec_name, "channel": ch, "fs_hz": fs, "duration_h": round(hours, 3),
               "preprocessing": {"band_hz": list(cfg.band_hz), "notch_hz": cfg.notch_hz,
                                 "mains_peak_ratio_50hz": None if not np.isfinite(ratio) else round(ratio, 2)},
               "n_burst_candidates": len(det["bursts_s"]),
               "burst_candidates_per_hour": round(len(det["bursts_s"]) / hours, 2),
               "n_episode_candidates": len(episodes),
               "episode_candidates_per_hour": round(len(episodes) / hours, 2),
               "episode_types": dict(Counter(e["type"] for e in episodes)),
               "interpretation": "Rule-based chin-EMG burst candidates. NOT validated bruxism events; "
                                 "no audio/video or masseter channel exists to confirm them."}
    txt = edf.with_suffix(".txt")
    fig, axs = plt.subplots(2, 1, figsize=(8.2, 4.2), sharex=True)
    audit = L.edf_header_audit(edf)
    summary["edf_hours_present"] = audit["hours_present"]
    summary["edf_hours_declared_in_header"] = audit["hours_declared"]
    if txt.exists():
        ts, st = stage_timeline(L.parse_cap_txt(txt), audit["start_time"])
        st_arr = np.array(st)
        yv = [STAGE_ORDER.index(s) if s in STAGE_ORDER else np.nan for s in st]
        axs[0].step(ts / 3600, yv, where="post", color="#333", lw=0.7)
        axs[0].axvspan(hours, max(hours, ts.max() / 3600 + 0.01), color="#b0413e", alpha=0.08)
        axs[0].set_yticks(range(len(STAGE_ORDER)))
        axs[0].set_yticklabels(STAGE_ORDER)
        axs[0].invert_yaxis()
        axs[0].set_title(f"{rec_name}: expert SLEEP-STAGE scoring, aligned by clock time (NOT bruxism labels); "
                         f"shaded = scored but no signal in the EDF ({hours:.2f} h present)", fontsize=7)
        inside = ts < hours * 3600
        summary["sleep_stage_epochs_scored"] = dict(Counter(st))
        summary["sleep_stage_epochs_with_signal"] = dict(Counter(st_arr[inside].tolist()))
        # unsupervised statistic: candidate rate per sleep stage (signal-covered epochs only)
        starts = np.array([a for a, _ in det["bursts_s"]])
        per_stage = {}
        for stg in sorted(set(st_arr[inside].tolist())):
            t_ep = ts[inside & (st_arr == stg)]
            n = int(sum(((starts >= t0e) & (starts < t0e + 30)).sum() for t0e in t_ep))
            per_stage[stg] = {"epochs": int(len(t_ep)), "candidates": n,
                              "candidates_per_hour": round(n / (len(t_ep) * 30 / 3600), 1)}
        summary["burst_candidates_by_sleep_stage"] = per_stage
    bins = np.arange(0, hours + 1 / 12, 1 / 12)
    axs[1].hist([a / 3600 for a, _ in det["bursts_s"]], bins=bins, color="#5a8f3d")
    axs[1].set_ylabel("candidates / 5 min")
    axs[1].set_xlabel("time since recording start (h)")
    axs[1].set_title("rule-based EMG burst candidates over the night")
    fig.tight_layout()
    fig.savefig(FIG / f"SP_{rec_name}_night_overview.png")
    plt.close(fig)

    # ---- figure 3: feature distributions, candidate frames vs background ----
    fl = int(round(frame_s * fs))
    feats = frame_features(frame_signal(filt[:, None], fl), fs, RAW_FEATURES, deadband=0.0)
    active = det["active"][: len(feats)]
    feats = feats[: len(active)]
    fig, axs = plt.subplots(2, 3, figsize=(8.2, 4.4))
    for ax, k, col in zip(axs.ravel(), RAW_FEATURES, range(len(RAW_FEATURES))):
        v = feats[:, col]
        v = np.log10(np.maximum(v, 1e-6)) if k in ("rms", "mav", "wl") else v
        rng = np.percentile(v, [0.5, 99.5])
        ax.hist(v[~active], bins=50, range=rng, density=True, color="#999", alpha=0.7, label="background frames")
        if active.any():
            ax.hist(v[active], bins=50, range=rng, density=True, color="#5a8f3d", alpha=0.7, label="candidate frames")
        ax.set_title(("log10 " if k in ("rms", "mav", "wl") else "") + k.upper())
        ax.set_yticks([])
    axs[0, 0].legend(fontsize=6)
    fig.suptitle(f"{rec_name}: frame feature distributions (0.25 s frames; grouping by RULE-BASED candidates, "
                 "not ground truth)", fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / f"SP_{rec_name}_feature_distributions.png")
    plt.close(fig)
    print(f"  {rec_name}: {summary['n_burst_candidates']} burst candidates "
          f"({summary['burst_candidates_per_hour']}/h), {summary['n_episode_candidates']} episode candidates "
          f"{summary['episode_types']}")
    return summary


def hdc_emg_demo() -> dict | None:
    if not L.HDC_EMG_MAT.exists():
        return None
    rec = L.load_hdc_emg()[0]
    fs = rec.fs
    seg = np.cumsum(np.r_[0, np.diff(rec.labels) != 0])
    s0 = int(np.flatnonzero(seg == 1)[0] - 1.5 * fs)
    sl = slice(max(0, s0), max(0, s0) + int(12 * fs))
    tt = np.arange(sl.start, sl.stop) / fs
    ws = make_windows(rec.data, rec.labels, fs, frame_len=50, n_frames=4, hop_frames=1, kinds=ENVELOPE_FEATURES,
                      ch_names=rec.ch_names)
    qz = Quantizer(16).fit(ws.X)
    lv = qz.transform(ws.X)
    fig, axs = plt.subplots(3, 1, figsize=(8.2, 6.2), gridspec_kw={"height_ratios": [2, 0.5, 2]})
    for c in range(4):
        axs[0].plot(tt, rec.data[sl, c], lw=0.8, label=rec.ch_names[c])
    for fb in np.arange(sl.start, sl.stop, 50) / fs:
        axs[0].axvline(fb, color="#000", alpha=0.05, lw=0.4)
    axs[0].legend(ncol=4, fontsize=7, loc="upper right")
    axs[0].set_title("HDC-EMG subject S1: published envelope signals (4 forearm channels), 100 ms frames")
    axs[1].imshow(rec.labels[sl][None, :], aspect="auto", cmap="tab10", vmin=1, vmax=10,
                  extent=[tt[0], tt[-1], 0, 1])
    axs[1].set_yticks([])
    axs[1].set_title("annotated events (dataset labels: 1 = rest, 2-5 = gestures) - TRUE labels")
    m = (ws.t_start >= tt[0]) & (ws.t_start + 0.4 <= tt[-1])
    img = lv[m].reshape(m.sum(), -1).T
    axs[2].imshow(img, aspect="auto", cmap="viridis", extent=[ws.t_start[m][0], ws.t_start[m][-1] + 0.1, 32, 0])
    axs[2].set_title("quantised feature levels sent to the FPGA (32 terms per 400 ms window: 4 frames x 8 features); "
                     "gaps = windows spanning two labels are discarded")
    axs[2].set_xlabel("time (s)")
    axs[2].set_ylabel("term index")
    for ax in axs:
        ax.set_xlim(tt[0], tt[-1])
    fig.tight_layout()
    fig.savefig(FIG / "SP_hdc_emg_events_windows_levels.png")
    plt.close(fig)

    y = ws.y
    fig, axs = plt.subplots(2, 4, figsize=(8.2, 3.8))
    for ax, col in zip(axs.ravel(), range(8)):
        v = np.log1p(ws.X[:, 0, col])
        for lab, colr, name in ((1, "#999", "rest"), (2, "#b0413e", "label 2 (target)"), (3, "#2a6f97", "labels 3-5")):
            sel = (y == lab) if lab < 3 else (y >= 3)
            ax.hist(v[sel], bins=40, density=True, alpha=0.6, color=colr, label=name)
        ax.set_title(ws.names[col], fontsize=7)
        ax.set_yticks([])
    axs[0, 0].legend(fontsize=5)
    fig.suptitle("HDC-EMG S1: log1p feature distributions by true label", fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "SP_hdc_emg_feature_distributions.png")
    plt.close(fig)
    print("  HDC-EMG: figures written")
    return {"dataset": "HDC-EMG", "subject": "S1", "n_windows": int(len(y)), "features": ws.names}


def main() -> int:
    FIG.mkdir(exist_ok=True)
    out = {"cap": [], "hdc_emg": None,
           "note": "CAP results are signal-processing demonstrations on chin EMG without bruxism labels."}
    recs = sys.argv[1:] or sorted(p.stem for p in L.CAP_DIR.glob("*.edf"))
    print("CAP Sleep demonstrations:")
    for r in recs:
        s = cap_demo(r)
        if s:
            out["cap"].append(s)
    print("HDC-EMG demonstration:")
    out["hdc_emg"] = hdc_emg_demo()
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "signal_processing_demo.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("[saved] results/signal_processing_demo.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
