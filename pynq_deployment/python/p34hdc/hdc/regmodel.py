"""Register/stream-level software emulator of the hdc_bruxism_top IP.

`HdcIpEmulator` exposes exactly the bus-level behaviour of the RTL:
    write(addr, data) / read(addr)      AXI4-Lite registers
    send(beats, last=...) -> results    AXI4-Stream windows in / result beats out

It is built on the bit-exact HDCModel, and is itself verified against the RTL
simulation transcript (tests/test_rtl_equivalence.py), so the PYNQ driver can
be developed and tested on a laptop with no board and no simulator.

The address constants and the pack/unpack helpers in this module are the single
source of truth shared by the emulator, the RTL stimulus generator and the
PYNQ driver.
"""
from __future__ import annotations

import numpy as np

from .core import DEFAULT_SEED, HDCConfig, HDCModel, bits_to_words, item_memory, words_to_bits

# ---- register map ---------------------------------------------------------
REG_CTRL, REG_STATUS, REG_CMD, REG_SEED = 0x00, 0x04, 0x08, 0x0C
REG_MEM_SEL, REG_MEM_ADDR, REG_MARGIN, REG_RESULT = 0x10, 0x14, 0x18, 0x1C
REG_N_WINDOWS, REG_N_UPDATES, REG_LAST_CYCLES = 0x20, 0x24, 0x28
REG_PARAM0, REG_PARAM1, REG_VERSION = 0x30, 0x34, 0x38
REG_DIST0, REG_STG0 = 0x40, 0x100
VERSION_MAGIC = 0x48444331

CMD_IM_INIT, CMD_MODEL_RESET, CMD_MEM_READ, CMD_ACC_WRITE, CMD_CLEAR_STATS, CMD_IRQ_ACK = 1, 2, 3, 4, 5, 6
SEL_PROTO, SEL_ACC, SEL_ID, SEL_L0, SEL_QUERY = 0, 1, 2, 3, 4

ST_READY, ST_BUSY, ST_INIT_DONE, ST_RESULT_PENDING, ST_FRAME_ERR, ST_CMD_ERR = (1 << i for i in range(6))


def ctrl_word(learn_en=False, mode=0, shift=0, irq_en=False) -> int:
    return int(bool(learn_en)) | (int(mode) & 1) << 1 | (int(shift) & 7) << 4 | int(bool(irq_en)) << 8


def decode_param(p0: int, p1: int) -> dict:
    return dict(D=p0 & 0xFFFF, W=(p0 >> 16) & 0xFF, acc_w=(p0 >> 24) & 0xFF,
                n_feat=p1 & 0xFF, n_frames=(p1 >> 8) & 0xFF,
                n_class=(p1 >> 16) & 0x1F, n_levels=(p1 >> 24) & 0x1F)


def levels_per_beat(cfg: HDCConfig) -> int:
    return 32 // cfg.level_w


def beats_per_window(cfg: HDCConfig) -> int:
    lpb = levels_per_beat(cfg)
    return 1 + (cfg.n_terms + lpb - 1) // lpb


def pack_window(cfg: HDCConfig, levels, label: int | None = None, learn: bool = False) -> list[int]:
    """levels (T, F) -> list of 32-bit stream beats (header + level beats)."""
    flat = np.asarray(levels, dtype=np.int64).reshape(-1)
    if flat.size != cfg.n_terms:
        raise ValueError(f"expected {cfg.n_terms} levels, got {flat.size}")
    if flat.min() < 0 or flat.max() >= cfg.n_levels:
        raise ValueError("level out of range")
    hdr = (1 if learn else 0) | ((int(label) & 0xF) << 8 if label is not None else 0)
    lpb, lw = levels_per_beat(cfg), cfg.level_w
    beats = [hdr]
    for b0 in range(0, cfg.n_terms, lpb):
        word = 0
        for j, q in enumerate(flat[b0:b0 + lpb]):
            word |= int(q) << (j * lw)
        beats.append(word)
    return beats


def unpack_result(beat: int) -> tuple[int, int, int]:
    """result beat -> (pred_class, best_dist, second_dist)."""
    return (beat >> 28) & 0xF, beat & 0x3FFF, (beat >> 14) & 0x3FFF


def pack_result(pred: int, best: int, second: int) -> int:
    return (pred & 0xF) << 28 | (second & 0x3FFF) << 14 | (best & 0x3FFF)


def acc_word_to_stg(cfg: HDCConfig, acc_bits_vals) -> list[int]:
    """W signed accumulator values (bit 0 first) -> list of 32-bit staging words."""
    big = 0
    mask = (1 << cfg.acc_w) - 1
    for b, v in enumerate(acc_bits_vals):
        big |= (int(v) & mask) << (b * cfg.acc_w)
    n = (cfg.W * cfg.acc_w + 31) // 32
    return [(big >> (32 * i)) & 0xFFFFFFFF for i in range(n)]


def stg_to_acc_word(cfg: HDCConfig, words) -> np.ndarray:
    big = 0
    for i, wv in enumerate(words):
        big |= int(wv) << (32 * i)
    mask, sign = (1 << cfg.acc_w) - 1, 1 << (cfg.acc_w - 1)
    out = np.zeros(cfg.W, dtype=np.int32)
    for b in range(cfg.W):
        v = (big >> (b * cfg.acc_w)) & mask
        out[b] = v - (1 << cfg.acc_w) if v & sign else v
    return out


def window_cycles(cfg: HDCConfig, n_update_passes: int) -> int:
    """Exact LAST_CYCLES value of the RTL for one window (validated in simulation)."""
    per_word = cfg.n_terms + cfg.n_class + 4          # ECLR + N*ERD + EFL + ETHR + (C+1)*AM
    # + ARGMIN (C cycles) + DEC + DONE, + 3 cycles per word (read, add, write) per update pass
    # + 1 cycle (AMW) for the registered popcount of the last word
    return cfg.n_words * per_word + cfg.n_class + 3 + n_update_passes * 3 * cfg.n_words


def im_init_cycles(cfg: HDCConfig) -> int:
    """Clock cycles of the LFSR item-memory generation (1 bit per clock)."""
    return (cfg.n_feat + 1) * cfg.D


class HdcIpEmulator:
    """Behavioural twin of hdc_bruxism_top at the AXI register / stream level."""

    def __init__(self, cfg: HDCConfig):
        self.cfg = HDCConfig(**{**cfg.__dict__, "seed": DEFAULT_SEED})   # reset value of SEED
        self.model = HDCModel(self.cfg)
        self.im = item_memory(self.cfg)
        self.seed = DEFAULT_SEED
        self.ctrl = 0
        self.mem_sel = 0
        self.mem_addr = 0
        self.margin = 0
        self.result = 0
        self.n_windows = 0
        self.n_updates = 0
        self.last_cycles = 0
        self.result_pending = False
        self.frame_err = False
        self.cmd_err = False
        self.dist = np.zeros(self.cfg.n_class, dtype=np.int64)
        self.query = np.zeros(self.cfg.D, dtype=np.uint8)
        self.stg_words = (self.cfg.W * self.cfg.acc_w + 31) // 32
        self.stg = [0] * self.stg_words
        self._rx: list[int] = []

    # ---- registers --------------------------------------------------------
    def read(self, addr: int) -> int:
        cfg = self.cfg
        if addr >= REG_STG0:
            i = (addr - REG_STG0) >> 2
            return self.stg[i] if i < self.stg_words else 0
        if REG_DIST0 <= addr < 0x60:
            i = (addr - REG_DIST0) >> 2
            return int(self.dist[i]) if i < cfg.n_class else 0
        if addr == REG_CTRL:
            return self.ctrl & 0x173
        if addr == REG_STATUS:
            return (ST_READY | ST_INIT_DONE | (ST_RESULT_PENDING if self.result_pending else 0)
                    | (ST_FRAME_ERR if self.frame_err else 0) | (ST_CMD_ERR if self.cmd_err else 0))
        return {
            REG_SEED: self.seed, REG_MEM_SEL: self.mem_sel, REG_MEM_ADDR: self.mem_addr,
            REG_MARGIN: self.margin, REG_RESULT: self.result, REG_N_WINDOWS: self.n_windows,
            REG_N_UPDATES: self.n_updates, REG_LAST_CYCLES: self.last_cycles,
            REG_PARAM0: cfg.acc_w << 24 | cfg.W << 16 | cfg.D,
            REG_PARAM1: cfg.n_levels << 24 | cfg.n_class << 16 | cfg.n_frames << 8 | cfg.n_feat,
            REG_VERSION: VERSION_MAGIC,
        }.get(addr, 0)

    def write(self, addr: int, data: int) -> None:
        data &= 0xFFFFFFFF
        if addr >= REG_STG0:
            i = (addr - REG_STG0) >> 2
            if i < self.stg_words:
                self.stg[i] = data
        elif addr == REG_CTRL:
            self.ctrl = data & 0x173
        elif addr == REG_CMD:
            self._command(data & 7)
        elif addr == REG_SEED:
            self.seed = data
        elif addr == REG_MEM_SEL:
            self.mem_sel = data & 7
        elif addr == REG_MEM_ADDR:
            self.mem_addr = data & 0xFFFF
        elif addr == REG_MARGIN:
            self.margin = data & 0x3FFF

    def _mask_stg(self) -> None:
        total = self.cfg.W * self.cfg.acc_w
        big = sum(int(v) << (32 * i) for i, v in enumerate(self.stg)) & ((1 << total) - 1)
        self.stg = [(big >> (32 * i)) & 0xFFFFFFFF for i in range(self.stg_words)]

    def _command(self, op: int) -> None:
        cfg, W, NW = self.cfg, self.cfg.W, self.cfg.n_words
        if op == CMD_IM_INIT:
            self.cfg = HDCConfig(**{**cfg.__dict__, "seed": self.seed & 0xFFFFFFFF or 1})
            acc = self.model.acc
            self.model = HDCModel(self.cfg)
            self.model.acc = acc
            self.im = item_memory(self.cfg)
        elif op == CMD_MODEL_RESET:
            self.model.reset()
        elif op == CMD_MEM_READ:
            a, sel = self.mem_addr, self.mem_sel
            words = None
            if sel == SEL_PROTO:
                c, w = divmod(a, NW)
                words = bits_to_words(self.model.proto[c % cfg.n_class, w * W:(w + 1) * W], W) if c < cfg.n_class else [0]
            elif sel == SEL_ACC:
                c, w = divmod(a, NW)
                self.stg = acc_word_to_stg(cfg, self.model.acc[c, w * W:(w + 1) * W]) if c < cfg.n_class else [0] * self.stg_words
                return
            elif sel == SEL_ID:
                f, w = divmod(a, NW)
                words = bits_to_words(self.im[f, w * W:(w + 1) * W], W) if f < cfg.n_feat else [0]
            elif sel == SEL_L0:
                w = a % NW if a < NW else None
                words = bits_to_words(self.im[cfg.n_feat, w * W:(w + 1) * W], W) if w is not None else [0]
            else:
                w = a if a < NW else None
                words = bits_to_words(self.query[w * W:(w + 1) * W], W) if w is not None else [0]
            v = words[0]
            self.stg = [(v >> (32 * i)) & 0xFFFFFFFF for i in range(self.stg_words)]
        elif op == CMD_ACC_WRITE:
            c, w = divmod(self.mem_addr, NW)
            if c < cfg.n_class:
                self._mask_stg()
                self.model.acc[c, w * W:(w + 1) * W] = stg_to_acc_word(cfg, self.stg)
        elif op == CMD_CLEAR_STATS:
            self.n_windows = self.n_updates = 0
            self.frame_err = self.cmd_err = False
        elif op == CMD_IRQ_ACK:
            self.result_pending = False

    # ---- stream -----------------------------------------------------------
    def send(self, beats, last=None) -> list[tuple[int, int]]:
        """Push stream beats; returns the produced (result_beat, tlast) pairs."""
        cfg = self.cfg
        beats = list(beats)
        last = [0] * len(beats) if last is None else list(last)
        bpw = beats_per_window(cfg)
        lpb, lw = levels_per_beat(cfg), cfg.level_w
        out = []
        for data, tl in zip(beats, last):
            self._rx.append(int(data))
            if tl and len(self._rx) != bpw:
                self.frame_err = True
            if len(self._rx) < bpw:
                continue
            hdr, lvl_beats = self._rx[0], self._rx[1:]
            self._rx = []
            flat = [(lvl_beats[n // lpb] >> ((n % lpb) * lw)) & (cfg.n_levels - 1) for n in range(cfg.n_terms)]
            levels = np.array(flat).reshape(cfg.n_frames, cfg.n_feat)
            learn = bool(hdr & 1) and bool(self.ctrl & 1)
            label = (hdr >> 8) & 0xF
            learn = learn and label < cfg.n_class
            q = self.model.enc.encode(levels)[0]
            before = self.model.n_updates
            pred, best, second, dist = self.model.step_hv(
                q, label, learn=learn, mode=(self.ctrl >> 1) & 1,
                shift=(self.ctrl >> 4) & 7, margin_thr=self.margin)
            passes = self.model.n_updates - before
            self.query, self.dist = q, dist
            self.n_updates += passes
            self.n_windows += 1
            self.last_cycles = window_cycles(cfg, passes)
            self.result = pack_result(pred, best, second)
            self.result_pending = True
            out.append((self.result, int(bool(tl))))
        return out
