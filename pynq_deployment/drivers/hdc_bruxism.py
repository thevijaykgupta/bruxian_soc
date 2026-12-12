"""PYNQ driver for the hdc_bruxism_top accelerator (AXI4-Lite + AXI-DMA).

The driver talks to a small *bus* object, so the identical driver code runs
    * on the PYNQ-Z2 board      -> PynqBus      (pynq.Overlay MMIO + AXI DMA)
    * on a laptop, no hardware  -> EmulatorBus  (bit-exact software model of the IP)

All classifier updates requested through `learn()` are executed by the
programmable logic.  The host only streams labelled windows and control words;
it never computes prototypes.

Quick start on the board (see ../START_HERE_PYNQ.md):

    from hdc_bruxism import HdcBruxism
    hdc = HdcBruxism.from_overlay("../overlay/hdc_bruxism.bit")
    print(hdc.self_test())
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
try:                                   # already importable (laptop: src/ on sys.path)?
    import p34hdc  # noqa: F401
except ImportError:                    # board: use the copy shipped in pynq_deployment/python
    for _p in (_HERE.parents[1] / "src", _HERE.parent / "python"):
        if (_p / "p34hdc").is_dir():
            sys.path.insert(0, str(_p))
            break

from p34hdc.hdc import regmodel as rm                     # noqa: E402
from p34hdc.hdc.core import HDCConfig, lfsr_bits, words_to_bits  # noqa: E402


# ============================================================================
# Bus back-ends
# ============================================================================
class EmulatorBus:
    """Laptop back-end: the register-level software twin of the IP."""

    name = "software emulator (no hardware)"

    def __init__(self, cfg: HDCConfig):
        self.emu = rm.HdcIpEmulator(cfg)

    def read(self, addr: int) -> int:
        return self.emu.read(addr)

    def write(self, addr: int, value: int) -> None:
        self.emu.write(addr, value)

    def stream(self, beats: np.ndarray, n_results: int) -> np.ndarray:
        beats = [int(b) for b in beats]
        last = [0] * (len(beats) - 1) + [1]
        out = self.emu.send(beats, last)
        if len(out) != n_results:
            raise RuntimeError(f"expected {n_results} result beats, got {len(out)}")
        return np.array([o[0] for o in out], dtype=np.uint32)


class PynqBus:
    """Board back-end: AXI4-Lite through MMIO, windows through the AXI DMA.

    One MM2S transfer carries a whole batch (TLAST on its final beat); the IP
    answers with one S2MM packet of one 32-bit beat per window.
    """

    name = "PYNQ-Z2 programmable logic"

    def __init__(self, overlay, ip_name: str = "hdc_bruxism_0", dma_name: str = "axi_dma_0",
                 timeout_s: float = 10.0):
        from pynq import allocate

        self._allocate = allocate
        self.overlay = overlay
        if not hasattr(overlay, ip_name):
            raise AttributeError(f"overlay has no IP '{ip_name}'. Available: {sorted(overlay.ip_dict)}")
        self.ip = getattr(overlay, ip_name)
        self.dma = getattr(overlay, dma_name)
        self.timeout_s = timeout_s

    def read(self, addr: int) -> int:
        return int(self.ip.read(addr)) & 0xFFFFFFFF

    def write(self, addr: int, value: int) -> None:
        self.ip.write(addr, int(value) & 0xFFFFFFFF)

    def _wait(self, channel, what: str) -> None:
        t0 = time.time()
        while not channel.idle:
            if time.time() - t0 > self.timeout_s:
                raise TimeoutError(f"AXI DMA {what} channel did not finish within {self.timeout_s} s "
                                   "(see TROUBLESHOOTING.md: 'DMA transfer hangs')")
            time.sleep(0.0005)

    def stream(self, beats: np.ndarray, n_results: int) -> np.ndarray:
        tx = self._allocate(shape=(len(beats),), dtype=np.uint32)
        rx = self._allocate(shape=(n_results,), dtype=np.uint32)
        try:
            tx[:] = np.asarray(beats, dtype=np.uint32)
            tx.flush()
            self.dma.recvchannel.transfer(rx)          # arm the receiver first
            self.dma.sendchannel.transfer(tx)
            self._wait(self.dma.sendchannel, "send (MM2S)")
            self._wait(self.dma.recvchannel, "receive (S2MM)")
            rx.invalidate()
            return np.array(rx, dtype=np.uint32)
        finally:
            tx.freebuffer()
            rx.freebuffer()


# ============================================================================
# Driver
# ============================================================================
class HdcBruxism:
    """High-level interface to the HDC accelerator."""

    def __init__(self, bus, max_windows_per_transfer: int = 256):
        self.bus = bus
        version = bus.read(rm.REG_VERSION)
        if version != rm.VERSION_MAGIC:
            raise RuntimeError(f"VERSION register reads 0x{version:08X}, expected 0x{rm.VERSION_MAGIC:08X}: "
                               "wrong bitstream, wrong base address, or PL not programmed")
        p = rm.decode_param(bus.read(rm.REG_PARAM0), bus.read(rm.REG_PARAM1))
        self.cfg = HDCConfig(D=p["D"], W=p["W"], n_feat=p["n_feat"], n_frames=p["n_frames"],
                             n_levels=p["n_levels"], n_class=p["n_class"], acc_w=p["acc_w"],
                             seed=bus.read(rm.REG_SEED))
        self.max_windows = max_windows_per_transfer
        self.wait_ready()

    # ---- construction -----------------------------------------------------
    @classmethod
    def from_overlay(cls, bitfile: str, ip_name: str = "hdc_bruxism_0", dma_name: str = "axi_dma_0", **kw):
        from pynq import Overlay

        return cls(PynqBus(Overlay(bitfile), ip_name, dma_name), **kw)

    @classmethod
    def emulated(cls, cfg: HDCConfig, **kw):
        return cls(EmulatorBus(cfg), **kw)

    # ---- status / control -------------------------------------------------
    def status(self) -> dict:
        s = self.bus.read(rm.REG_STATUS)
        return {"ready": bool(s & rm.ST_READY), "busy": bool(s & rm.ST_BUSY),
                "init_done": bool(s & rm.ST_INIT_DONE), "result_pending": bool(s & rm.ST_RESULT_PENDING),
                "frame_err": bool(s & rm.ST_FRAME_ERR), "cmd_err": bool(s & rm.ST_CMD_ERR)}

    def wait_ready(self, timeout_s: float = 5.0) -> None:
        t0 = time.time()
        while not self.bus.read(rm.REG_STATUS) & rm.ST_READY:
            if time.time() - t0 > timeout_s:
                raise TimeoutError(f"accelerator not ready after {timeout_s} s; STATUS={self.status()}")
            time.sleep(0.001)

    def _cmd(self, op: int) -> None:
        self.bus.write(rm.REG_CMD, op)
        self.wait_ready()

    def set_learning(self, enable: bool, mode: int = 1, shift: int = 2, margin_thr: int | None = None) -> None:
        """mode 0 = accumulate, 1 = error-driven (+ margin).  step = 1 << shift."""
        if margin_thr is not None:
            self.bus.write(rm.REG_MARGIN, int(margin_thr))
        self.bus.write(rm.REG_CTRL, rm.ctrl_word(learn_en=enable, mode=mode, shift=shift))

    def reset_model(self) -> None:
        self._cmd(rm.CMD_MODEL_RESET)

    def init_item_memory(self, seed: int) -> None:
        self.bus.write(rm.REG_SEED, seed)
        self._cmd(rm.CMD_IM_INIT)
        self.cfg = HDCConfig(**{**self.cfg.__dict__, "seed": seed & 0xFFFFFFFF or 1})

    def clear_stats(self) -> None:
        self.bus.write(rm.REG_CMD, rm.CMD_CLEAR_STATS)

    def stats(self) -> dict:
        r = self.bus.read
        pred, best, second = rm.unpack_result(r(rm.REG_RESULT))
        return {"n_windows": r(rm.REG_N_WINDOWS), "n_updates": r(rm.REG_N_UPDATES),
                "last_cycles": r(rm.REG_LAST_CYCLES), "last_pred": pred, "last_best": best, "last_second": second,
                "dist": [r(rm.REG_DIST0 + 4 * c) for c in range(min(self.cfg.n_class, 8))], **self.status()}

    # ---- windows ----------------------------------------------------------
    def process(self, levels, labels=None, learn: bool = False):
        """Stream windows.  levels: (B, T, F) or (T, F) ints in [0, Q).
        Returns (pred, best_dist, second_dist) arrays.  With learn=True (and learning
        enabled via set_learning) each window also updates the model IN THE FPGA;
        the returned prediction is the one made before that update."""
        levels = np.asarray(levels)
        if levels.ndim == 2:
            levels = levels[None]
        n = len(levels)
        if labels is not None and len(labels) != n:
            raise ValueError("labels length mismatch")
        res = np.empty(n, dtype=np.uint32)
        for s in range(0, n, self.max_windows):
            beats = []
            for i in range(s, min(n, s + self.max_windows)):
                beats.extend(rm.pack_window(self.cfg, levels[i], None if labels is None else int(labels[i]),
                                            learn and labels is not None))
            m = min(n, s + self.max_windows) - s
            res[s:s + m] = self.bus.stream(np.array(beats, dtype=np.uint32), m)
        return ((res >> 28) & 0xF).astype(np.int64), (res & 0x3FFF).astype(np.int64), ((res >> 14) & 0x3FFF).astype(np.int64)

    def infer(self, levels):
        return self.process(levels)

    def learn(self, levels, labels, epochs: int = 1):
        """Send labelled windows `epochs` times.  Returns the pre-update predictions of the last pass."""
        out = None
        for _ in range(epochs):
            out = self.process(levels, labels, learn=True)
        return out

    # ---- memory access ----------------------------------------------------
    def _read_word(self, sel: int, addr: int, n_stg: int) -> list[int]:
        self.bus.write(rm.REG_MEM_SEL, sel)
        self.bus.write(rm.REG_MEM_ADDR, addr)
        self.bus.write(rm.REG_CMD, rm.CMD_MEM_READ)
        return [self.bus.read(rm.REG_STG0 + 4 * i) for i in range(n_stg)]

    def _read_bits(self, sel: int, n_entries: int) -> np.ndarray:
        cfg, n_stg = self.cfg, (self.cfg.W + 31) // 32
        out = np.zeros((n_entries, cfg.D), dtype=np.uint8)
        for e in range(n_entries):
            words = []
            for w in range(cfg.n_words):
                s = self._read_word(sel, e * cfg.n_words + w, n_stg)
                words.append(sum(v << (32 * i) for i, v in enumerate(s)))
            out[e] = words_to_bits(words, cfg.W)
        return out

    def read_prototypes(self) -> np.ndarray:
        """(C, D) binary class prototypes currently used by the FPGA."""
        return self._read_bits(rm.SEL_PROTO, self.cfg.n_class)

    def read_item_memory(self) -> np.ndarray:
        """(F+1, D): feature ID hypervectors followed by the level base L0."""
        ids = self._read_bits(rm.SEL_ID, self.cfg.n_feat)
        return np.concatenate([ids, self._read_bits(rm.SEL_L0, 1)])

    def read_query(self) -> np.ndarray:
        return self._read_bits(rm.SEL_QUERY, 1)[0]

    def read_accumulators(self) -> np.ndarray:
        """(C, D) signed class accumulators: the complete learning state."""
        cfg = self.cfg
        n_stg = (cfg.W * cfg.acc_w + 31) // 32
        acc = np.zeros((cfg.n_class, cfg.D), dtype=np.int32)
        for c in range(cfg.n_class):
            for w in range(cfg.n_words):
                acc[c, w * cfg.W:(w + 1) * cfg.W] = rm.stg_to_acc_word(
                    cfg, self._read_word(rm.SEL_ACC, c * cfg.n_words + w, n_stg))
        return acc

    def write_accumulators(self, acc: np.ndarray) -> None:
        """Restore / initialise the model.  The FPGA re-thresholds the prototypes itself."""
        cfg = self.cfg
        acc = np.asarray(acc)
        if acc.shape != (cfg.n_class, cfg.D):
            raise ValueError(f"acc shape {acc.shape} != {(cfg.n_class, cfg.D)}")
        if np.abs(acc).max() > cfg.acc_max:
            raise ValueError(f"accumulator magnitude exceeds +-{cfg.acc_max}")
        self.bus.write(rm.REG_MEM_SEL, rm.SEL_ACC)
        for c in range(cfg.n_class):
            for w in range(cfg.n_words):
                for i, v in enumerate(rm.acc_word_to_stg(cfg, acc[c, w * cfg.W:(w + 1) * cfg.W])):
                    self.bus.write(rm.REG_STG0 + 4 * i, v)
                self.bus.write(rm.REG_MEM_ADDR, c * cfg.n_words + w)
                self.bus.write(rm.REG_CMD, rm.CMD_ACC_WRITE)

    def save_model(self, path) -> None:
        np.savez_compressed(path, acc=self.read_accumulators().astype(np.int16),
                            cfg=np.array(list(self.cfg.__dict__.items()), dtype=object), format_version=1)

    def load_model(self, path) -> None:
        z = np.load(path, allow_pickle=True)
        saved = {k: int(v) for k, v in z["cfg"]}
        for k in ("D", "W", "n_feat", "n_frames", "n_levels", "n_class", "acc_w"):
            if saved[k] != getattr(self.cfg, k):
                raise ValueError(f"model/bitstream mismatch: {k}={saved[k]} in file, {getattr(self.cfg, k)} in hardware")
        if saved["seed"] != self.cfg.seed:
            self.init_item_memory(saved["seed"])
        self.write_accumulators(z["acc"].astype(np.int32))

    # ---- self-test ----------------------------------------------------------
    def replay(self, ops) -> dict:
        """Execute a verification scenario (see p34hdc.hdc.scenarios) on this bus."""
        reads, outs, pending = [], [], []

        def flush():
            if pending:
                bpw = rm.beats_per_window(self.cfg)
                res = self.bus.stream(np.array([b for b, _ in pending], dtype=np.uint32), len(pending) // bpw)
                outs.extend((int(r), 1 if i == len(res) - 1 else 0) for i, r in enumerate(res))
                pending.clear()

        for op in ops:
            if op[0] == "S":
                pending.append((op[1], op[2]))
                continue
            flush()
            if op[0] == "W":
                self.bus.write(op[1], op[2])
            elif op[0] == "R":
                reads.append((op[1], self.bus.read(op[1])))
            elif op[0] == "Q":
                self.wait_ready()
        flush()
        return {"reads": reads, "outs": outs}

    def self_test(self, n_win: int = 8, verbose: bool = True) -> dict:
        """Hardware self-test.  DESTROYS the current model (ends with a model reset).

        1. identification and parameters
        2. LFSR item memory equals the software LFSR (first feature + level base)
        3. full functional scenario (inference, both learning modes, saturation,
           read-back, restore, reset, re-seed) compared register-by-register and
           result-by-result with the bit-exact software emulator
        """
        from p34hdc.hdc import scenarios
        from p34hdc.hdc.rtl_sim import run_emulator

        rep = {"backend": self.bus.name, "config": dict(self.cfg.__dict__), "checks": {}}
        ok = rep["checks"]
        ok["version"] = self.bus.read(rm.REG_VERSION) == rm.VERSION_MAGIC
        ok["ready"] = self.status()["ready"]

        self.bus.write(rm.REG_CTRL, 0)
        self.bus.write(rm.REG_MARGIN, 0)
        self.init_item_memory(self.bus.read(rm.REG_SEED))
        cfg = self.cfg
        ref = lfsr_bits(cfg.seed, (cfg.n_feat + 1) * cfg.D).reshape(cfg.n_feat + 1, cfg.D)
        ok["item_memory_id0_matches_lfsr"] = bool((self._read_bits(rm.SEL_ID, 1)[0] == ref[0]).all())
        ok["item_memory_l0_matches_lfsr"] = bool((self._read_bits(rm.SEL_L0, 1)[0] == ref[cfg.n_feat]).all())

        self.reset_model()
        self.clear_stats()
        # the scenario assumes the reset-state SEED, so run it with the default seed
        self.init_item_memory(rm.DEFAULT_SEED)
        ref_cfg = HDCConfig(**{**cfg.__dict__, "seed": rm.DEFAULT_SEED})
        ops = [o for o in scenarios.full_scenario(ref_cfg, n_win=n_win, model_words=min(8, cfg.n_words))]
        got = self.replay(ops)
        exp = run_emulator(ref_cfg, ops)
        bad_o = [i for i, (a, b) in enumerate(zip(got["outs"], exp["outs"])) if a[0] != b[0]]
        bad_r = [i for i, (a, b) in enumerate(zip(got["reads"], exp["reads"])) if a != b]
        ok["scenario_results_match"] = not bad_o and len(got["outs"]) == len(exp["outs"])
        ok["scenario_registers_match"] = not bad_r and len(got["reads"]) == len(exp["reads"])
        rep["scenario"] = {"result_beats": len(got["outs"]), "register_reads": len(got["reads"]),
                           "mismatching_results": bad_o[:10], "mismatching_reads": bad_r[:10]}
        if bad_r:
            a, b = got["reads"][bad_r[0]], exp["reads"][bad_r[0]]
            rep["scenario"]["first_read_mismatch"] = f"addr 0x{a[0]:03X}: hw 0x{a[1]:08X} sw 0x{b[1]:08X}"

        # leave the device in a clean state with the default seed
        self.bus.write(rm.REG_CTRL, 0)
        self.bus.write(rm.REG_MARGIN, 0)
        self.init_item_memory(rm.DEFAULT_SEED)
        self.reset_model()
        self.clear_stats()
        rep["passed"] = all(ok.values())
        if verbose:
            for k, v in ok.items():
                print(f"  [{'PASS' if v else 'FAIL'}] {k}")
            print(f"SELF-TEST {'PASSED' if rep['passed'] else 'FAILED'} on {self.bus.name} "
                  f"({rep['scenario']['result_beats']} windows, {rep['scenario']['register_reads']} register reads)")
        return rep
