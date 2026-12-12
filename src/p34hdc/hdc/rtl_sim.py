"""RTL simulation harness: run rtl/testbench/tb_hdc_top.v from Python.

A *scenario* is a non-adaptive list of bus operations:
    ("W", addr, data)   AXI4-Lite write
    ("R", addr)         AXI4-Lite read
    ("S", data, last)   AXI4-Stream beat
    ("Q",)              wait for STATUS.ready
    ("N", count)        wait until `count` result beats were produced
The same list is executed by the RTL (`run_rtl`) and by the software emulator
(`run_emulator`); the two transcripts must be identical.

Simulator discovery (no tool is assumed): native Icarus Verilog on PATH, else
Icarus inside any WSL distribution.  `find_simulator()` returns None when no
simulator is available, and the tests are skipped with an explicit reason.
"""
from __future__ import annotations

import functools
import os
import shutil
import subprocess
from pathlib import Path

from .core import HDCConfig
from .regmodel import HdcIpEmulator

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RTL_SRC = PROJECT_ROOT / "rtl" / "src"
RTL_TB = PROJECT_ROOT / "rtl" / "testbench"
RTL_FILES = ["hdc_primitives.v", "hdc_bruxism_core.v", "hdc_bruxism_top.v"]


def _wsl_distros() -> list[str]:
    try:
        raw = subprocess.run(["wsl", "-l", "-q"], capture_output=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    text = raw.decode("utf-16-le", "ignore") if b"\x00" in raw else raw.decode("utf-8", "ignore")
    return [d.strip() for d in text.splitlines() if d.strip() and "docker" not in d.lower()]


@functools.lru_cache(maxsize=1)
def find_simulator() -> dict | None:
    """Locate Icarus Verilog.  Returns {'kind': 'native'|'wsl', 'prefix': [...]} or None."""
    if os.environ.get("P34_NO_RTL_SIM"):
        return None
    iv, vvp = shutil.which("iverilog"), shutil.which("vvp")
    if iv and vvp:
        try:
            if subprocess.run([iv, "-V"], capture_output=True, timeout=30).returncode == 0:
                return {"kind": "native", "prefix": []}
        except (OSError, subprocess.SubprocessError):
            pass
    if shutil.which("wsl"):
        for distro in _wsl_distros():
            try:
                r = subprocess.run(["wsl", "-d", distro, "--", "sh", "-c", "command -v iverilog && command -v vvp"],
                                   capture_output=True, timeout=60)
                if r.returncode == 0 and b"iverilog" in r.stdout:
                    return {"kind": "wsl", "prefix": ["wsl", "-d", distro, "--"], "distro": distro}
            except (OSError, subprocess.SubprocessError):
                continue
    return None


def simulator_description() -> str:
    sim = find_simulator()
    if sim is None:
        return "none (install Icarus Verilog: `apt install iverilog` in WSL/Linux, or add iverilog to PATH)"
    return "Icarus Verilog (native)" if sim["kind"] == "native" else f"Icarus Verilog (WSL: {sim['distro']})"


def _param_args(cfg: HDCConfig, top: str = "tb_hdc_top") -> list[str]:
    p = dict(D=cfg.D, W=cfg.W, N_FEAT=cfg.n_feat, N_FRAMES=cfg.n_frames,
             N_LEVELS=cfg.n_levels, N_CLASS=cfg.n_class, ACC_W=cfg.acc_w)
    return [f"-P{top}.{k}={v}" for k, v in p.items()]


def write_stim(ops, path: Path) -> None:
    lines = []
    for op in ops:
        k = op[0]
        if k == "W":
            lines.append(f"W {op[1]:03x} {op[2] & 0xFFFFFFFF:08x}")
        elif k == "R":
            lines.append(f"R {op[1]:03x}")
        elif k == "S":
            lines.append(f"S {op[1] & 0xFFFFFFFF:08x} {int(op[2])}")
        elif k == "Q":
            lines.append("Q")
        elif k == "N":
            lines.append(f"N {int(op[1])}")
        else:
            raise ValueError(f"unknown op {op!r}")
    lines.append("E")
    path.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")


def parse_transcript(path: Path) -> dict:
    reads, outs, done = [], [], False
    for line in path.read_text(encoding="ascii", errors="replace").split("\n"):
        p = line.split()
        if not p:
            continue
        if p[0] == "R":
            reads.append((int(p[1], 16), int(p[2], 16)))
        elif p[0] == "O":
            outs.append((int(p[1], 16), int(p[2])))
        elif p[0] == "DONE":
            done = True
        elif p[0] == "TIMEOUT":
            raise RuntimeError("RTL simulation hit the testbench watchdog")
    if not done:
        raise RuntimeError(f"RTL simulation did not complete (see {path})")
    return {"reads": reads, "outs": outs}


def run_rtl(cfg: HDCConfig, ops, workdir: Path, name: str = "sim", backpressure: bool = False) -> dict:
    """Compile + run the testbench; returns {'reads': [(addr, data)], 'outs': [(beat, tlast)]}."""
    sim = find_simulator()
    if sim is None:
        raise RuntimeError("no Verilog simulator available: " + simulator_description())
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    rel = Path(os.path.relpath(PROJECT_ROOT, workdir)).as_posix()
    srcs = [f"{rel}/rtl/src/{f}" for f in RTL_FILES] + [f"{rel}/rtl/testbench/tb_hdc_top.v"]
    stim, out, vvp = f"{name}.stim", f"{name}.out", f"{name}.vvp"
    write_stim(ops, workdir / stim)
    (workdir / out).unlink(missing_ok=True)
    pre = sim["prefix"]
    c = subprocess.run(pre + ["iverilog", "-g2005", "-Wall", "-o", vvp] + _param_args(cfg) + srcs,
                       cwd=workdir, capture_output=True, text=True, timeout=600)
    (workdir / f"{name}.compile.log").write_text(c.stdout + c.stderr, encoding="utf-8")
    if c.returncode != 0:
        raise RuntimeError("iverilog compile failed:\n" + c.stdout + c.stderr)
    r = subprocess.run(pre + ["vvp", "-n", vvp, f"+STIM={stim}", f"+OUT={out}", f"+BP={int(backpressure)}"],
                       cwd=workdir, capture_output=True, text=True, timeout=3600)
    (workdir / f"{name}.run.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode != 0 or "TB ERROR" in r.stdout or "ERROR:" in r.stdout:
        raise RuntimeError("RTL simulation failed:\n" + r.stdout[-2000:] + r.stderr[-2000:])
    return parse_transcript(workdir / out)


def run_emulator(cfg: HDCConfig, ops, emu: HdcIpEmulator | None = None) -> dict:
    """Execute the same scenario on the software emulator."""
    emu = emu or HdcIpEmulator(cfg)
    reads, outs = [], []
    for op in ops:
        k = op[0]
        if k == "W":
            emu.write(op[1], op[2])
        elif k == "R":
            reads.append((op[1], emu.read(op[1])))
        elif k == "S":
            outs.extend(emu.send([op[1]], [op[2]]))
    return {"reads": reads, "outs": outs, "emulator": emu}
