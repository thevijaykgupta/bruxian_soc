"""Unit tests of the bit-exact HDC reference model (no simulator needed)."""
import numpy as np
import pytest

from p34hdc.hdc import regmodel as rm
from p34hdc.hdc.core import (DEFAULT_SEED, LFSR_MASK, MODE_ACCUMULATE, MODE_ERROR_DRIVEN, Encoder, HDCConfig,
                             HDCModel, bits_to_words, encode_slow, flip_bits, item_memory, lfsr_bits,
                             words_to_bits)

CFG = HDCConfig(D=1000, n_feat=5, n_frames=3, n_class=2)


def test_lfsr_matches_bit_serial_definition():
    state, ref = DEFAULT_SEED, []
    for _ in range(200):
        b = state & 1
        ref.append(b)
        state = (state >> 1) ^ (LFSR_MASK if b else 0)
    assert lfsr_bits(DEFAULT_SEED, 200).tolist() == ref


def test_lfsr_zero_seed_is_replaced_and_sequence_is_balanced():
    assert (lfsr_bits(0, 64) == lfsr_bits(1, 64)).all()
    assert abs(lfsr_bits(DEFAULT_SEED, 50_000).mean() - 0.5) < 0.01


def test_lfsr_has_no_short_cycle():
    state, seen = 1, set()
    for _ in range(100_000):
        assert state not in seen
        seen.add(state)
        state = (state >> 1) ^ (LFSR_MASK if state & 1 else 0)


def test_item_memory_rows_are_quasi_orthogonal():
    im = item_memory(HDCConfig(D=10000, n_feat=8, n_frames=4)).astype(int)
    for i in range(len(im)):
        for j in range(i):
            assert abs((im[i] != im[j]).mean() - 0.5) < 0.03


@pytest.mark.parametrize("D", [1000, 2000, 4000, 6000, 8000, 10000])
def test_all_required_dimensions_are_supported(D):
    cfg = HDCConfig(D=D, n_feat=8, n_frames=4)
    q = Encoder(cfg).encode(np.random.default_rng(D).integers(0, 16, (3, 4, 8)))
    assert q.shape == (3, D) and abs(q.mean() - 0.5) < 0.06


def test_invalid_configurations_are_rejected():
    with pytest.raises(ValueError):
        HDCConfig(D=1001)
    with pytest.raises(ValueError):
        HDCConfig(D=1000, n_levels=12)
    with pytest.raises(ValueError):
        HDCConfig(D=20000)


def test_vectorised_encoder_equals_word_serial_transcription():
    rng = np.random.default_rng(1)
    for cfg in (CFG, HDCConfig(D=960, W=32, n_feat=4, n_frames=4, n_levels=8)):   # even N -> ties occur
        enc = Encoder(cfg)
        lv = rng.integers(0, cfg.n_levels, (5, cfg.n_frames, cfg.n_feat))
        q = enc.encode(lv)
        for i in range(len(lv)):
            assert (encode_slow(cfg, lv[i]) == q[i]).all()


def test_level_hypervectors_are_continuous():
    """Neighbouring levels are similar, extreme levels are ~orthogonal (thermometer CiM)."""
    cfg = HDCConfig(D=4000, n_feat=1, n_frames=1)
    enc = Encoder(cfg)
    d = [(enc.table[0, 0, 0] != enc.table[0, 0, q]).sum() for q in range(cfg.n_levels)]
    assert d == [q * cfg.K for q in range(cfg.n_levels)]
    assert abs(d[-1] / cfg.D - 0.5) < 0.01


def test_permutation_is_word_rotation():
    cfg = HDCConfig(D=1000, n_feat=2, n_frames=3)
    enc = Encoder(cfg)
    assert (enc.table[2, 1, 5] == np.roll(enc.table[0, 1, 5], -2 * cfg.W)).all()


def test_pack_roundtrip():
    bits = np.random.default_rng(0).integers(0, 2, 1000, dtype=np.uint8)
    assert (words_to_bits(bits_to_words(bits, 40), 40) == bits).all()
    vals = np.array([0, 127, -127, -1, 1] * 8)
    assert (rm.stg_to_acc_word(CFG, rm.acc_word_to_stg(CFG, vals)) == vals).all()
    assert rm.unpack_result(rm.pack_result(3, 1234, 4321)) == (3, 1234, 4321)


def test_tie_break_and_argmin_lowest_index():
    m = HDCModel(CFG)
    assert (m.proto[0] == (np.arange(CFG.D) & 1)).all()            # acc == 0 -> bit parity
    q = np.zeros(CFG.D, dtype=np.uint8)
    pred, best, second, dist = m.step_hv(q)
    assert pred == 0 and best == second == CFG.D // 2


def test_accumulate_learning_changes_model_and_prediction():
    rng = np.random.default_rng(3)
    m = HDCModel(CFG)
    a, b = (rng.integers(0, 2, CFG.D, dtype=np.uint8) for _ in range(2))
    assert m.step_hv(b)[0] == 0
    m.step_hv(a, 0, learn=True)
    m.step_hv(b, 1, learn=True)
    assert m.n_updates == 2
    assert (m.proto[0] == a).all() and (m.proto[1] == b).all()
    assert m.step_hv(b)[0] == 1 and m.step_hv(a)[0] == 0


def test_learning_disabled_leaves_model_untouched():
    m = HDCModel(CFG)
    m.step_hv(np.ones(CFG.D, dtype=np.uint8), 1, learn=False)
    assert not m.acc.any() and m.n_updates == 0


def test_counters_saturate_symmetrically():
    cfg = HDCConfig(D=1000, n_feat=5, n_frames=3, acc_w=4)       # range +-7
    m = HDCModel(cfg)
    q = (np.arange(cfg.D) % 3 == 0).astype(np.uint8)
    for _ in range(40):
        m.step_hv(q, 0, learn=True, shift=1)
    assert m.acc[0].max() == 7 and m.acc[0].min() == -7
    for _ in range(4):                                            # leaves saturation in 4 steps of 2
        m.step_hv(1 - q, 0, learn=True, shift=1)
    assert set(np.unique(m.acc[0])) == {-1, 1}


def test_error_driven_mode_updates_only_on_error_or_low_margin():
    rng = np.random.default_rng(5)
    m = HDCModel(CFG)
    a, b = (rng.integers(0, 2, CFG.D, dtype=np.uint8) for _ in range(2))
    m.step_hv(a, 0, learn=True)
    m.step_hv(b, 1, learn=True)
    n0, acc0 = m.n_updates, m.acc.copy()
    m.step_hv(a, 0, learn=True, mode=MODE_ERROR_DRIVEN, margin_thr=0)        # correct, confident
    assert m.n_updates == n0 and (m.acc == acc0).all()
    m.step_hv(a, 0, learn=True, mode=MODE_ERROR_DRIVEN, margin_thr=CFG.D)    # correct, margin < thr
    assert m.n_updates == n0 + 1
    m.step_hv(a, 1, learn=True, mode=MODE_ERROR_DRIVEN)                      # "wrong": two passes
    assert m.n_updates == n0 + 3
    assert (m.acc[0] == acc0[0]).all()            # +a (low margin) then -a (as wrong prediction)
    assert (m.acc[1] != acc0[1]).any()            # true class pulled towards the query


def test_fast_accumulate_equals_sequential_fpga_order():
    rng = np.random.default_rng(7)
    Q = rng.integers(0, 2, (60, CFG.D), dtype=np.uint8)
    y = rng.integers(0, 2, 60)
    a, b = HDCModel(CFG), HDCModel(CFG)
    a.fit_stream(Q, y, mode=MODE_ACCUMULATE)
    b.fit_accumulate_fast(Q, y)
    assert (a.acc == b.acc).all()


def test_save_load_roundtrip(tmp_path):
    m = HDCModel(CFG)
    m.acc[:] = np.random.default_rng(0).integers(-127, 128, m.acc.shape)
    m.save(tmp_path / "m.npz")
    m2 = HDCModel.load(tmp_path / "m.npz")
    assert m2.cfg == m.cfg and (m2.acc == m.acc).all() and (m2.proto == m.proto).all()


def test_reproducibility_same_seed_same_result():
    lv = np.random.default_rng(0).integers(0, 16, (4, 3, 5))
    assert (Encoder(CFG).encode(lv) == Encoder(HDCConfig(**CFG.__dict__)).encode(lv)).all()
    other = HDCConfig(**{**CFG.__dict__, "seed": 12345})
    assert (Encoder(CFG).encode(lv) != Encoder(other).encode(lv)).any()


def test_flip_bits_rate():
    x = np.zeros(200_000, dtype=np.uint8)
    assert abs(flip_bits(x, 0.05, np.random.default_rng(0)).mean() - 0.05) < 0.003
    assert not flip_bits(x, 0.0, np.random.default_rng(0)).any()


def test_cycle_model_is_monotone_in_dimension():
    c = [rm.window_cycles(HDCConfig(D=D, n_feat=8, n_frames=4), 0) for D in (1000, 2000, 4000, 10000)]
    assert c == sorted(c) and c[0] == 25 * (32 + 2 + 4) + 2 + 3
