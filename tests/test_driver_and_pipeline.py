"""Driver (on the software emulator), signal-processing and protocol tests."""
import numpy as np
import pytest

from hdc_bruxism import HdcBruxism
from p34hdc.evaluation import metrics as M
from p34hdc.features.emg_features import Quantizer, frame_features, frame_signal, make_windows
from p34hdc.hdc.core import HDCConfig, HDCModel
from p34hdc.hdc.scenarios import synth_levels
from p34hdc.learning.personalize import AdaptConfig, adapt, pick_k_per_class
from p34hdc.preprocessing import emg as P

CFG = HDCConfig(D=1000, n_feat=8, n_frames=4, n_class=2)


# ------------------------------------------------------------------ driver
def test_driver_self_test_passes_on_emulator():
    rep = HdcBruxism.emulated(CFG).self_test(n_win=4, verbose=False)
    assert rep["passed"], rep


def test_driver_learning_matches_reference_model_and_improves_accuracy():
    rng = np.random.default_rng(0)
    y_tr, y_te = rng.integers(0, 2, 40), rng.integers(0, 2, 60)
    L_tr, L_te = synth_levels(CFG, y_tr, rng), synth_levels(CFG, y_te, rng)

    hdc = HdcBruxism.emulated(CFG)
    before, _, _ = hdc.infer(L_te)
    hdc.set_learning(True, mode=0, shift=0)
    hdc.learn(L_tr, y_tr)
    hdc.set_learning(False)
    after, best, second = hdc.infer(L_te)

    ref = HDCModel(CFG)
    for lv, lab in zip(L_tr, y_tr):
        ref.step(lv, int(lab), learn=True)
    assert (hdc.read_accumulators() == ref.acc).all()
    assert (hdc.read_prototypes() == ref.proto).all()
    assert (after == ref.predict(L_te)).all()
    assert (after == y_te).mean() > 0.95 > (before == y_te).mean()
    assert (second >= best).all()
    assert hdc.stats()["n_updates"] == 40


def test_driver_header_learn_flag_is_gated_by_ctrl():
    hdc = HdcBruxism.emulated(CFG)
    L = synth_levels(CFG, np.array([0, 1]), np.random.default_rng(1))
    hdc.process(L, [0, 1], learn=True)                 # CTRL.learn_en = 0
    assert not hdc.read_accumulators().any()


def test_driver_save_restore_roundtrip(tmp_path):
    rng = np.random.default_rng(2)
    y = rng.integers(0, 2, 20)
    L = synth_levels(CFG, y, rng)
    a = HdcBruxism.emulated(CFG)
    a.set_learning(True, mode=1, shift=2, margin_thr=20)
    a.learn(L, y, epochs=2)
    a.save_model(tmp_path / "user.npz")
    b = HdcBruxism.emulated(CFG)
    b.load_model(tmp_path / "user.npz")
    assert (a.read_accumulators() == b.read_accumulators()).all()
    assert (a.infer(L)[0] == b.infer(L)[0]).all()
    b.reset_model()
    assert not b.read_accumulators().any()


def test_driver_rejects_out_of_range_model():
    hdc = HdcBruxism.emulated(CFG)
    with pytest.raises(ValueError):
        hdc.write_accumulators(np.full((2, CFG.D), 200))


def test_driver_batches_larger_than_one_transfer():
    hdc = HdcBruxism.emulated(CFG, max_windows_per_transfer=7)
    L = synth_levels(CFG, np.zeros(20, dtype=int), np.random.default_rng(3))
    assert len(hdc.infer(L)[0]) == 20 and hdc.stats()["n_windows"] == 20


# ------------------------------------------------------------------ signal processing
def test_bandpass_and_notch_remove_out_of_band_components():
    fs, t = 1000.0, np.arange(0, 4, 1 / 1000.0)
    x = np.sin(2 * np.pi * 2 * t) + np.sin(2 * np.pi * 100 * t) + np.sin(2 * np.pi * 50 * t)
    out = P.condition(x, fs, P.PreprocConfig(band_hz=(20, 450), notch_hz=50.0))
    spec = np.abs(np.fft.rfft(out["filtered"][:, 0]))
    f = np.fft.rfftfreq(len(t), 1 / fs)
    peak = lambda f0: spec[np.argmin(np.abs(f - f0))]      # noqa: E731
    assert peak(100) > 20 * peak(2) and peak(100) > 20 * peak(50)
    assert (out["rectified"] >= 0).all() and (out["envelope"] >= 0).all()
    assert P.mains_peak_ratio(x, fs) > 10


def test_features_on_known_signals():
    fs = 1000.0
    t = np.arange(1000) / fs
    sine = np.sin(2 * np.pi * 50 * t)[:, None]
    f = frame_features(frame_signal(sine, 1000), fs, ("rms", "mav", "wl", "zc", "ssc", "mnf"))[0]
    assert abs(f[0] - 1 / np.sqrt(2)) < 1e-3            # RMS of a unit sine
    assert abs(f[1] - 2 / np.pi) < 1e-2                 # MAV (20 samples per period)
    assert abs(f[2] - 4 * 50) < 2                       # waveform length = 4*A*f
    assert abs(f[3] - 100) <= 2 and abs(f[4] - 100) <= 2  # zero crossings / slope sign changes
    assert abs(f[5] - 50) < 2                           # mean frequency


def test_windows_never_span_two_label_segments():
    labels = np.r_[np.ones(500), 2 * np.ones(430), np.ones(570)].astype(int)
    data = np.random.default_rng(0).random((len(labels), 2))
    ws = make_windows(data, labels, 500.0, frame_len=50, n_frames=4, kinds=("mav", "wl"))
    assert ws.X.shape[1:] == (4, 4) and len(ws.y) > 0
    for seg in np.unique(ws.segment):
        assert len(np.unique(ws.y[ws.segment == seg])) == 1
    seg_bounds = {0: (0, 500), 1: (500, 930), 2: (930, 1500)}
    for t0, seg in zip(ws.t_start, ws.segment):
        lo, hi = seg_bounds[int(seg)]
        assert lo <= round(t0 * 500) and round(t0 * 500) + 200 <= hi


def test_quantizer_range_monotonicity_and_persistence(tmp_path):
    X = np.random.default_rng(0).gamma(2.0, 1.0, (500, 4, 3))
    q = Quantizer(16).fit(X)
    L = q.transform(X)
    assert L.min() == 0 and L.max() == 15 and L.dtype == np.int64
    xs = np.linspace(0, 20, 50)[:, None, None] * np.ones((1, 4, 3))
    assert (np.diff(q.transform(xs), axis=0) >= 0).all()
    q.save(tmp_path / "q.json")
    assert (Quantizer.load(tmp_path / "q.json").transform(X) == L).all()


def test_burst_detection_and_episode_scoring():
    fs = 200.0
    rng = np.random.default_rng(0)
    x = rng.normal(0, 1.0, int(120 * fs))
    for start, dur in [(30.0, 1.0), (32.0, 1.0), (34.0, 1.0), (80.0, 4.0)]:   # phasic triplet + tonic
        x[int(start * fs):int((start + dur) * fs)] *= 8
    det = P.detect_bursts(x, fs)
    eps = P.score_episodes(det["bursts_s"])
    assert [e["type"] for e in eps] == ["phasic", "tonic"]
    assert abs(eps[0]["start_s"] - 30) < 0.6 and abs(eps[1]["start_s"] - 80) < 0.6


# ------------------------------------------------------------------ protocol / metrics
def test_binary_metrics_and_false_alarm_rate():
    yt = np.array([1, 1, 1, 0, 0, 0, 0, 0])
    yp = np.array([1, 1, 0, 1, 0, 0, 0, 0])
    m = M.binary_metrics(yt, yp, negative_hours=0.5)
    assert m["sensitivity"] == pytest.approx(2 / 3) and m["specificity"] == pytest.approx(0.8)
    assert m["precision"] == pytest.approx(2 / 3) and m["f1"] == pytest.approx(2 / 3)
    assert m["false_alarms_per_hour"] == pytest.approx(2.0)


def test_mean_ci_and_paired_test():
    ci = M.mean_ci([0.8, 0.9, 1.0])
    assert ci["mean"] == pytest.approx(0.9) and ci["ci_lo"] < 0.9 < ci["ci_hi"]
    p = M.paired_test([0.9, 0.95, 0.99, 0.92, 0.97], [0.5, 0.6, 0.4, 0.7, 0.55])
    assert p["mean_diff"] > 0.3 and p["wilcoxon_p"] == pytest.approx(0.0625)


def test_pick_k_per_class_is_balanced_and_interleaved():
    y = np.array([0] * 50 + [1] * 8)
    idx = pick_k_per_class(y, 5, np.random.default_rng(0))
    assert sorted(np.bincount(y[idx]).tolist()) == [5, 5] and y[idx][:4].tolist() == [0, 1, 0, 1]


def test_adaptation_returns_copy_and_is_deterministic():
    rng = np.random.default_rng(0)
    base = HDCModel(CFG)
    Q = rng.integers(0, 2, (12, CFG.D), dtype=np.uint8)
    y = rng.integers(0, 2, 12)
    a, b = adapt(base, Q, y, AdaptConfig()), adapt(base, Q, y, AdaptConfig())
    assert not base.acc.any() and (a.acc == b.acc).all() and a.acc.any()


def test_hdc_emg_split_has_no_trial_leakage():
    from p34hdc.acquisition.loaders import HDC_EMG_MAT
    if not HDC_EMG_MAT.exists():
        pytest.skip("HDC-EMG dataset not cloned (upstream/HDC-EMG)")
    from p34hdc.evaluation.protocol import build_subjects
    subs = build_subjects()
    assert len(subs) == 5
    for s in subs:
        assert not set(s.segment[s.is_adapt]) & set(s.segment[~s.is_adapt])
        assert set(np.unique(s.y_raw)) == {1, 2, 3, 4, 5}
        for c in range(1, 6):                               # every class on both sides of the split
            assert ((s.y_raw == c) & s.is_adapt).any() and ((s.y_raw == c) & ~s.is_adapt).any()
