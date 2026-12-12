#!/usr/bin/env python3
"""Post-implementation functional simulation of the accelerator (Vivado xsim).

Extracts the placed-and-routed netlist of the `hdc_bruxism_0` cell from the
implemented design, simulates it with Xilinx primitive models (unisims) under
the same testbench and stimulus as the RTL tests, and compares every result
beat and register read with the bit-exact software emulator.

This exercises the logic that is in the bitstream (LUTs, flip-flops, block RAMs
after optimisation, placement and routing).  It is a FUNCTIONAL simulation
(no SDF delays) and is not a substitute for running on the board.

    python scripts/run_postimpl_sim.py [--n-win 8] [--vivado C:/Xilinx/Vivado/2024.1]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from p34hdc.hdc import regmodel as rm                      # noqa: E402
from p34hdc.hdc import rtl_sim, scenarios                  # noqa: E402
from p34hdc.hdc.core import HDCConfig                      # noqa: E402

PORTS = ["aclk", "aresetn", "s_axi_awaddr", "s_axi_awvalid", "s_axi_awready", "s_axi_wdata", "s_axi_wstrb",
         "s_axi_wvalid", "s_axi_wready", "s_axi_bresp", "s_axi_bvalid", "s_axi_bready", "s_axi_araddr",
         "s_axi_arvalid", "s_axi_arready", "s_axi_rdata", "s_axi_rresp", "s_axi_rvalid", "s_axi_rready",
         "s_axis_tdata", "s_axis_tvalid", "s_axis_tready", "s_axis_tlast", "m_axis_tdata", "m_axis_tvalid",
         "m_axis_tready", "m_axis_tlast", "irq"]


def find_vivado(hint: str | None) -> Path | None:
    cands = [hint, os.environ.get("XILINX_VIVADO")]
    w = shutil.which("vivado")
    if w:
        cands.append(str(Path(w).resolve().parents[1]))
    for base in (Path("C:/Xilinx/Vivado"), Path("/tools/Xilinx/Vivado"), Path("/opt/Xilinx/Vivado")):
        if base.is_dir():
            cands += [str(p) for p in sorted(base.iterdir(), reverse=True)]
    for c in cands:
        if c and (Path(c) / "bin").is_dir():
            return Path(c)
    return None


def run(cmd, cwd, log):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, shell=isinstance(cmd, str))
    log.write_text(r.stdout + r.stderr, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"command failed ({cmd}); see {log}\n{(r.stdout + r.stderr)[-1500:]}")
    return r.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-win", type=int, default=8)
    ap.add_argument("--vivado")
    ap.add_argument("--proj-dir", default=str(Path.home() / "p34_vivado_build"))
    a = ap.parse_args()
    viv = find_vivado(a.vivado)
    proj = Path(a.proj_dir)
    dcp = proj / "hdc_bruxism.runs" / "impl_1" / "hdc_bruxism_wrapper_routed.dcp"
    out_json = ROOT / "results" / "postimpl_simulation.json"
    if viv is None or not dcp.exists():
        msg = "Vivado not found" if viv is None else f"routed checkpoint not found: {dcp} (run rtl/vivado/build.tcl)"
        print("SKIPPED:", msg)
        return 0
    work = proj / "postsim"                       # space-free directory
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    ext = ".bat" if os.name == "nt" else ""
    binp = lambda t: str(viv / "bin" / (t + ext))            # noqa: E731

    # hardware parameters come from the build record, not from an assumption
    info = (ROOT / "pynq_deployment" / "overlay" / "BUILD_INFO.txt").read_text()
    kv = dict(t.split("=") for t in info.split("parameters:")[1].split())
    cfg = HDCConfig(D=int(kv["D"]), W=int(kv["W"]), n_feat=int(kv["N_FEAT"]), n_frames=int(kv["N_FRAMES"]),
                    n_levels=int(kv["N_LEVELS"]), n_class=int(kv["N_CLASS"]), acc_w=int(kv["ACC_W"]))

    # 1. netlist of the accelerator cell from the ROUTED design
    (work / "netlist.tcl").write_text(
        f'open_checkpoint {{{dcp.as_posix()}}}\n'
        'set c [get_cells hdc_bruxism_i/hdc_bruxism_0]\n'
        'puts "NETLIST_REF: [get_property REF_NAME $c]"\n'
        'write_verilog -force -mode funcsim -cell $c hdc_netlist.v\n', encoding="ascii")
    t0 = time.time()
    out = run(f'"{binp("vivado")}" -mode batch -nolog -nojournal -source netlist.tcl', work, work / "netlist.log")
    ref = [ln.split(":", 1)[1].strip() for ln in out.splitlines() if ln.startswith("NETLIST_REF:")][0]
    netlist = work / "hdc_netlist.v"
    prims = {p: netlist.read_text().count(f"\n  {p} ") for p in ("RAMB36E1", "RAMB18E1", "FDRE", "FDSE", "CARRY4", "DSP48E1")}

    # 2. adapter: the testbench instantiates `hdc_bruxism_top`; map it onto the netlist module
    conn = ",\n        ".join(f".{p}({p})" for p in PORTS)
    # Vivado's block-RAM power optimisation gates the RAM read enables with a signal generated in
    # the reset block OUTSIDE this cell (net hdc_bruxism_i/pwropt = NOT reset-sequencer state, i.e.
    # "out of reset").  It appears as an extra input port of the extracted cell and is driven here
    # with aresetn, which has the same value except for one clock around the reset edge.
    import re
    head = netlist.read_text()[:20000]
    top_ports = re.search(r"module " + re.escape(ref) + r"\s*\((.*?)\);", head, re.S).group(1)
    extra = [x.strip() for x in top_ports.split(",") if x.strip() not in PORTS]
    unknown = [x for x in extra if not x.startswith("pwropt")]
    if unknown:
        raise RuntimeError(f"netlist has unexpected ports {unknown}; the harness must be extended")
    for x in extra:
        conn += f",\n        .{x}(aresetn)"
    decl = """    input aclk, input aresetn,
    input [11:0] s_axi_awaddr, input s_axi_awvalid, output s_axi_awready,
    input [31:0] s_axi_wdata, input [3:0] s_axi_wstrb, input s_axi_wvalid, output s_axi_wready,
    output [1:0] s_axi_bresp, output s_axi_bvalid, input s_axi_bready,
    input [11:0] s_axi_araddr, input s_axi_arvalid, output s_axi_arready,
    output [31:0] s_axi_rdata, output [1:0] s_axi_rresp, output s_axi_rvalid, input s_axi_rready,
    input [31:0] s_axis_tdata, input s_axis_tvalid, output s_axis_tready, input s_axis_tlast,
    output [31:0] m_axis_tdata, output m_axis_tvalid, input m_axis_tready, output m_axis_tlast,
    output irq"""
    (work / "adapter.v").write_text(
        "`timescale 1ns / 1ps\n// parameters are accepted and ignored: the netlist is fixed-function\n"
        "module hdc_bruxism_top #(parameter D=0, W=0, N_FEAT=0, N_FRAMES=0, N_LEVELS=0, N_CLASS=0, ACC_W=0,\n"
        f"                         DEFAULT_SEED=0) (\n{decl});\n    {ref} netlist (\n        {conn});\nendmodule\n",
        encoding="ascii")
    shutil.copy2(ROOT / "rtl" / "testbench" / "tb_hdc_top.v", work / "tb_hdc_top.v")
    shutil.copy2(viv / "data" / "verilog" / "src" / "glbl.v", work / "glbl.v")

    # 3. stimulus + software expectation
    ops = scenarios.full_scenario(cfg, n_win=a.n_win, seed=7, model_words=8)
    rtl_sim.write_stim(ops, work / "stim.txt")
    emu = rtl_sim.run_emulator(cfg, ops)

    # 4. compile, elaborate, simulate
    run(f'"{binp("xvlog")}" hdc_netlist.v adapter.v tb_hdc_top.v glbl.v', work, work / "xvlog.log")
    run(f'"{binp("xelab")}" -L unisims_ver tb_hdc_top glbl -s postsim', work, work / "xelab.log")
    run(f'"{binp("xsim")}" postsim -R -testplusarg "STIM=stim.txt" -testplusarg "OUT=out.txt" -testplusarg "BP=1"',
        work, work / "xsim.log")
    got = rtl_sim.parse_transcript(work / "out.txt")

    bad_o = [i for i, (x, y) in enumerate(zip(got["outs"], emu["outs"])) if x != y]
    bad_r = [i for i, (x, y) in enumerate(zip(got["reads"], emu["reads"])) if x != y]
    ok = (not bad_o and not bad_r and len(got["outs"]) == len(emu["outs"]) and len(got["reads"]) == len(emu["reads"]))
    res = {"what": "post-implementation FUNCTIONAL simulation of the routed accelerator netlist (xsim, unisims)",
           "not": "no SDF timing back-annotation; not a board test",
           "vivado": str(viv), "routed_checkpoint": str(dcp), "netlist_module": ref, "netlist_primitives": prims,
           "extra_cell_inputs_tied_to_aresetn": extra,
           "extra_input_note": "BRAM read-enable gating added by Vivado power optimisation; in the real "
                               "design it is driven by the reset block (enabled whenever out of reset)",
           "config": dict(cfg.__dict__), "back_pressure": True,
           "result_beats": len(got["outs"]), "register_reads": len(got["reads"]),
           "update_passes_exercised": int(emu["emulator"].model.n_updates),
           "mismatching_result_beats": bad_o[:10], "mismatching_register_reads": bad_r[:10],
           "bit_exact_vs_software": bool(ok), "runtime_s": round(time.time() - t0, 1)}
    if bad_r:
        x, y = got["reads"][bad_r[0]], emu["reads"][bad_r[0]]
        res["first_read_mismatch"] = f"addr 0x{x[0]:03X}: netlist 0x{x[1]:08X} software 0x{y[1]:08X}"
    out_json.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("netlist_module", "netlist_primitives", "result_beats", "register_reads",
                                           "update_passes_exercised", "bit_exact_vs_software", "runtime_s")}, indent=1))
    print("POST-IMPLEMENTATION NETLIST", "MATCHES the software model" if ok else "DOES NOT MATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
