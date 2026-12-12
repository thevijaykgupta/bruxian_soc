"""Verification scenarios shared by the RTL-equivalence tests and experiment E2."""
from __future__ import annotations

import numpy as np

from .core import HDCConfig
from . import regmodel as rm


def synth_levels(cfg: HDCConfig, labels: np.ndarray, rng: np.random.Generator, spread: float = 2.5) -> np.ndarray:
    """Synthetic class-dependent level windows (verification stimulus, NOT EMG data)."""
    proto_rng = np.random.default_rng(1234)
    means = proto_rng.uniform(2, cfg.n_levels - 3, size=(cfg.n_class, cfg.n_frames, cfg.n_feat))
    x = means[labels] + rng.normal(0, spread, size=(len(labels), cfg.n_frames, cfg.n_feat))
    return np.clip(np.rint(x), 0, cfg.n_levels - 1).astype(np.int64)


def ops_send_windows(cfg, levels, labels=None, learn=None, batch_last=True) -> list:
    """Stream ops for a batch of windows (TLAST on the final beat of the batch)."""
    ops = []
    n = len(levels)
    for i in range(n):
        lab = None if labels is None else int(labels[i])
        lrn = bool(learn[i]) if learn is not None else False
        beats = rm.pack_window(cfg, levels[i], lab, lrn)
        for bi, b in enumerate(beats):
            last = batch_last and i == n - 1 and bi == len(beats) - 1
            ops.append(("S", b, int(last)))
    return ops


def ops_read_mem(cfg, sel: int, addr: int) -> list:
    n_stg = (cfg.W * cfg.acc_w + 31) // 32 if sel == rm.SEL_ACC else (cfg.W + 31) // 32
    ops = [("W", rm.REG_MEM_SEL, sel), ("W", rm.REG_MEM_ADDR, addr), ("W", rm.REG_CMD, rm.CMD_MEM_READ)]
    ops += [("R", rm.REG_STG0 + 4 * i) for i in range(n_stg)]
    return ops


def ops_read_model(cfg, classes=None, words=None) -> list:
    ops = []
    for c in (range(cfg.n_class) if classes is None else classes):
        for w in (range(cfg.n_words) if words is None else words):
            ops += ops_read_mem(cfg, rm.SEL_ACC, c * cfg.n_words + w)
            ops += ops_read_mem(cfg, rm.SEL_PROTO, c * cfg.n_words + w)
    return ops


def ops_write_acc_word(cfg, cls: int, w: int, values) -> list:
    ops = [("W", rm.REG_STG0 + 4 * i, v) for i, v in enumerate(rm.acc_word_to_stg(cfg, values))]
    ops += [("W", rm.REG_MEM_SEL, rm.SEL_ACC), ("W", rm.REG_MEM_ADDR, cls * cfg.n_words + w),
            ("W", rm.REG_CMD, rm.CMD_ACC_WRITE)]
    return ops


def full_scenario(cfg: HDCConfig, n_win: int = 12, seed: int = 0, model_words: int | None = None) -> list:
    """Exercise every feature of the IP: item memory, inference, both learning modes,
    saturation, read-back, restore, reset, re-seeding, learn-disable gating."""
    rng = np.random.default_rng(seed)
    NW = cfg.n_words
    mw = sorted(set(rng.choice(NW, size=min(NW, model_words or NW), replace=False).tolist()))
    ops: list = [("Q",), ("R", rm.REG_VERSION), ("R", rm.REG_PARAM0), ("R", rm.REG_PARAM1), ("R", rm.REG_SEED)]
    done = 0

    def send(levels, labels=None, learn=None):
        nonlocal done
        ops.extend(ops_send_windows(cfg, levels, labels, learn))
        done += len(levels)
        ops.extend([("N", done), ("Q",)])

    def stats():
        ops.extend([("R", rm.REG_RESULT), ("R", rm.REG_N_WINDOWS), ("R", rm.REG_N_UPDATES),
                    ("R", rm.REG_LAST_CYCLES), ("R", rm.REG_STATUS)])
        ops.extend(("R", rm.REG_DIST0 + 4 * c) for c in range(min(cfg.n_class, 8)))

    # 1. LFSR item memory read-back (IDs + level base)
    for f in sorted({0, cfg.n_feat - 1}):
        for w in sorted({0, 1, NW - 1}):
            ops += ops_read_mem(cfg, rm.SEL_ID, f * NW + w)
    for w in sorted({0, NW // 2, NW - 1}):
        ops += ops_read_mem(cfg, rm.SEL_L0, w)

    # 2. inference on the reset model + query read-back
    lab = rng.integers(0, cfg.n_class, n_win)
    send(synth_levels(cfg, lab, rng))
    stats()
    for w in sorted({0, NW - 1}):
        ops += ops_read_mem(cfg, rm.SEL_QUERY, w)

    # 3. learning gated off: header says learn, CTRL.learn_en = 0 -> no update
    send(synth_levels(cfg, lab, rng), lab, np.ones(n_win, bool))
    stats()

    # 4. accumulate mode (mix of labelled and unlabelled windows)
    ops.append(("W", rm.REG_CTRL, rm.ctrl_word(learn_en=True, mode=0, shift=0)))
    lab = rng.integers(0, cfg.n_class, 2 * n_win)
    send(synth_levels(cfg, lab, rng), lab, rng.random(2 * n_win) < 0.8)
    stats()
    ops += ops_read_model(cfg, words=mw)

    # 5. error-driven mode with margin threshold and a larger step (drives saturation)
    ops.append(("W", rm.REG_MARGIN, cfg.D // 20))
    ops.append(("W", rm.REG_CTRL, rm.ctrl_word(learn_en=True, mode=1, shift=2)))
    lab = rng.integers(0, cfg.n_class, 2 * n_win)
    send(synth_levels(cfg, lab, rng, spread=4.0), lab, np.ones(2 * n_win, bool))
    stats()
    ops += ops_read_model(cfg, words=mw)

    # 6. inference only after adaptation
    ops.append(("W", rm.REG_CTRL, 0))
    lab = rng.integers(0, cfg.n_class, n_win)
    send(synth_levels(cfg, lab, rng))
    stats()

    # 7. host restore of accumulator words (+ automatic prototype re-threshold)
    m = cfg.acc_max
    for c, w in [(0, 0), (cfg.n_class - 1, NW - 1)]:
        vals = rng.integers(-m, m + 1, cfg.W)
        vals[:3] = [0, m, -m]
        ops += ops_write_acc_word(cfg, c, w, vals)
        ops += ops_read_model(cfg, classes=[c], words=[w])
    send(synth_levels(cfg, lab[:3], rng))

    # 8. model reset, then re-seed the item memory
    ops += [("W", rm.REG_CMD, rm.CMD_MODEL_RESET), ("Q",)]
    ops += ops_read_model(cfg, words=mw[:2])
    ops += [("W", rm.REG_SEED, 0xC0FFEE11), ("W", rm.REG_CMD, rm.CMD_IM_INIT), ("Q",)]
    ops += ops_read_mem(cfg, rm.SEL_ID, 1) + ops_read_mem(cfg, rm.SEL_L0, NW - 1)
    ops.append(("W", rm.REG_CTRL, rm.ctrl_word(learn_en=True, mode=0, shift=1)))
    lab = rng.integers(0, cfg.n_class, n_win)
    send(synth_levels(cfg, lab, rng), lab, np.ones(n_win, bool))
    stats()
    ops += ops_read_model(cfg, words=mw[:4])
    ops += [("W", rm.REG_CMD, rm.CMD_CLEAR_STATS), ("W", rm.REG_CMD, rm.CMD_IRQ_ACK),
            ("R", rm.REG_N_WINDOWS), ("R", rm.REG_STATUS)]
    return ops
