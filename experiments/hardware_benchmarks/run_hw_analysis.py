"""E6 - hardware analysis: resources, latency, throughput, memory, power status.

Every number carries its provenance:
    exact        derived from the RTL (cycle model validated against simulation; memory bits)
    estimate     Yosys synth_xilinx (open-source 7-series mapping) - NOT Vivado
    vivado       parsed from rtl/vivado/reports/*.rpt if a real Vivado run exists
    measured     only if results/board_measurements.json exists (written on the PYNQ-Z2)
Nothing is invented: unavailable items are reported as "not available".
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common as C                                              # noqa: E402
from p34hdc.hdc import regmodel as rm                           # noqa: E402
from p34hdc.hdc import rtl_sim                                  # noqa: E402
from p34hdc.hdc.core import Encoder, HDCModel                   # noqa: E402

ZYNQ7020 = {"LUT": 53200, "FF": 106400, "BRAM36": 140, "DSP": 220}
ASSUMED_CLOCK_MHZ = 100.0
REPORTS = C.ROOT / "rtl" / "vivado" / "reports"


def memory_bits(cfg) -> dict:
    nw = cfg.n_words
    m = {"item_id_ram": cfg.n_feat * nw * cfg.W, "item_l0_ram": nw * cfg.W, "query_ram": nw * cfg.W,
         "prototype_ram": cfg.n_class * nw * cfg.W, "accumulator_ram": cfg.n_class * nw * cfg.W * cfg.acc_w}
    m["total_bits"] = sum(m.values())
    m["fraction_of_zynq7020_bram"] = m["total_bits"] / (ZYNQ7020["BRAM36"] * 36 * 1024)
    return m


def yosys_estimate(D: int) -> dict | None:
    sim = rtl_sim.find_simulator()
    pre = [] if sim is None or sim["kind"] == "native" else sim["prefix"]
    try:
        chk = subprocess.run(pre + ["sh", "-c", "command -v yosys"], capture_output=True, timeout=60)
        if chk.returncode != 0:
            return None
        t0 = time.time()
        r = subprocess.run(pre + ["bash", "yosys_estimate.sh", str(D), str(C.N_FEAT), str(C.N_FRAMES), "2", "8", "40"],
                           cwd=C.ROOT / "rtl" / "vivado", capture_output=True, text=True, timeout=3600)
    except (OSError, subprocess.SubprocessError):
        return None
    stat = C.ROOT / "build" / "yosys" / f"yosys_D{D}.stat"
    if r.returncode != 0 or not stat.exists():
        return None
    text = stat.read_text(errors="replace")
    top = text[text.rfind("design hierarchy"):] if "design hierarchy" in text else text[text.rfind("Number of cells"):]
    cells = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s+(\$?[A-Za-z0-9_]+)\s+(\d+)\s*$", top, re.M)}
    lut = sum(v for k, v in cells.items() if re.fullmatch(r"LUT[1-6]", k))
    lutram = sum(v for k, v in cells.items() if re.fullmatch(r"RAM\d+[XM]\d+[SD]?", k))
    ff = sum(v for k, v in cells.items() if re.fullmatch(r"FD[RSCP]E", k))
    b18, b36 = cells.get("RAMB18E1", 0), cells.get("RAMB36E1", 0)
    return {"LUT": lut, "LUTRAM_cells": lutram, "FF": ff, "RAMB18E1": b18, "RAMB36E1": b36,
            "BRAM36_equivalent": b36 + b18 / 2, "DSP48E1": cells.get("DSP48E1", 0), "CARRY4": cells.get("CARRY4", 0),
            "LUT_pct_zynq7020": 100 * lut / ZYNQ7020["LUT"], "FF_pct_zynq7020": 100 * ff / ZYNQ7020["FF"],
            "BRAM_pct_zynq7020": 100 * (b36 + b18 / 2) / ZYNQ7020["BRAM36"],
            "runtime_s": round(time.time() - t0, 1), "provenance": "estimate (Yosys synth_xilinx, not Vivado)"}


def vivado_reports() -> dict:
    """Parse the real Vivado post-implementation reports (rtl/vivado/reports), if present."""
    out = {"available": False}
    util, hier = REPORTS / "utilization_impl.rpt", REPORTS / "utilization_impl_hier.rpt"
    timing, power = REPORTS / "timing_summary_impl.rpt", REPORTS / "power_impl.rpt"
    info = C.ROOT / "pynq_deployment" / "overlay" / "BUILD_INFO.txt"
    if not util.exists():
        return out
    t = util.read_text(errors="replace")
    num = lambda pat, txt=t: (float(m.group(1)) if (m := re.search(pat, txt)) else None)   # noqa: E731
    out.update(available=True, provenance="Vivado post-implementation reports (place-and-route), not a board measurement",
               whole_system={"LUT": num(r"\| Slice LUTs\s*\|\s*(\d+)"), "FF": num(r"\| Slice Registers\s*\|\s*(\d+)"),
                             "BRAM_tiles": num(r"\| Block RAM Tile\s*\|\s*([\d.]+)"), "DSP": num(r"\| DSPs\s*\|\s*(\d+)"),
                             "note": "accelerator + AXI DMA + two AXI interconnects + reset block"})
    if hier.exists():
        for line in hier.read_text(errors="replace").splitlines():
            cols = [c.strip() for c in line.split("|")]
            if len(cols) > 10 and cols[1] == "hdc_bruxism_0":
                v = [float(x) for x in cols[3:11]]
                out["accelerator_only"] = {"LUT": v[0], "LUT_logic": v[1], "LUTRAM": v[2], "SRL": v[3], "FF": v[4],
                                           "RAMB36": v[5], "RAMB18": v[6], "DSP": v[7],
                                           "BRAM_tiles": v[5] + v[6] / 2,
                                           "LUT_pct_zynq7020": 100 * v[0] / ZYNQ7020["LUT"],
                                           "FF_pct_zynq7020": 100 * v[4] / ZYNQ7020["FF"],
                                           "BRAM_pct_zynq7020": 100 * (v[5] + v[6] / 2) / ZYNQ7020["BRAM36"]}
    if timing.exists():
        m = re.search(r"WNS\(ns\)\s+TNS\(ns\).*?\n\s*-+.*?\n\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(\d+)\s+(\d+)\s+(-?[\d.]+)",
                      timing.read_text(errors="replace"), re.S)
        if m:
            wns, whs = float(m.group(1)), float(m.group(5))
            out["timing"] = {"setup_WNS_ns": wns, "TNS_ns": float(m.group(2)), "failing_endpoints": int(m.group(3)),
                             "hold_WHS_ns": whs, "met": wns >= 0 and whs >= 0}
    if info.exists():
        m = re.search(r"FCLK: ([\d.]+) MHz", info.read_text())
        if m and "timing" in out:
            f = float(m.group(1))
            out["timing"]["constraint_mhz"] = f
            out["timing"]["fmax_estimate_mhz"] = round(1000.0 / (1000.0 / f - out["timing"]["setup_WNS_ns"]), 1)
            out["timing"]["fmax_note"] = "1 / (period - WNS) of this implementation run; not a characterised Fmax"
        out["build_info"] = info.read_text().strip().splitlines()
    if power.exists():
        pt = power.read_text(errors="replace")
        pw = lambda pat: (float(m.group(1)) if (m := re.search(pat, pt)) else None)      # noqa: E731
        hdc = re.search(r"\|\s+hdc_bruxism_0\s+\|\s+([\d.<]+)", pt)
        out["power_vendor_estimate"] = {
            "total_on_chip_w": pw(r"Total On-Chip Power \(W\)\s*\|\s*([\d.]+)"),
            "dynamic_w": pw(r"\| Dynamic \(W\)\s*\|\s*([\d.]+)"), "static_w": pw(r"Device Static \(W\)\s*\|\s*([\d.]+)"),
            "accelerator_dynamic_w": hdc.group(1) if hdc else None,
            "provenance": "Vivado report_power, vectorless ESTIMATE with default toggle rates; total is dominated "
                          "by the Zynq processor. NOT a measurement."}
    return out


def software_latency(D: int, n: int = 300) -> dict:
    cfg = C.hdc_config(D, "target")
    enc, model = Encoder(cfg), HDCModel(cfg)
    lv = np.random.default_rng(0).integers(0, 16, (n, cfg.n_frames, cfg.n_feat))
    t0 = time.perf_counter()
    for i in range(n):
        model.step_hv(enc.encode(lv[i])[0])
    single = (time.perf_counter() - t0) / n
    t0 = time.perf_counter()
    model.predict_hv(enc.encode(lv))
    batch = (time.perf_counter() - t0) / n
    return {"per_window_us_single": 1e6 * single, "per_window_us_batched": 1e6 * batch,
            "provenance": "measured on this laptop CPU (NumPy); NOT the Zynq Cortex-A9"}


def run(dims, do_yosys):
    rows = []
    for D in dims:
        cfg = C.hdc_config(D, "target")
        inf, lrn1, lrn2 = (rm.window_cycles(cfg, p) for p in (0, 1, 2))
        row = {"D": D,
               "cycles": {"inference": inf, "learn_1_pass": lrn1, "learn_2_passes": lrn2,
                          "item_memory_init": rm.im_init_cycles(cfg),
                          "provenance": "exact (RTL cycle model, validated against simulation LAST_CYCLES)"},
               "latency_at_assumed_clock": {
                   "clock_mhz_ASSUMED": ASSUMED_CLOCK_MHZ,
                   "inference_us": inf / ASSUMED_CLOCK_MHZ, "learn_worst_us": lrn2 / ASSUMED_CLOCK_MHZ,
                   "throughput_windows_per_s": 1e6 * ASSUMED_CLOCK_MHZ / inf,
                   "realtime_margin_vs_100ms_hop": 0.1 / (inf / (ASSUMED_CLOCK_MHZ * 1e6)),
                   "provenance": "exact cycle count x the 100 MHz clock constraint (timing met in Vivado for "
                                 "D = 2000; other D not implemented); not measured on a board"},
               "memory_bits": {**memory_bits(cfg), "provenance": "exact"},
               "software_reference": software_latency(D)}
        if do_yosys:
            y = yosys_estimate(D)
            row["resources_yosys"] = y or {"status": "not available (yosys not found or failed)"}
            if y:
                print(f"D={D}: LUT={y['LUT']} FF={y['FF']} BRAM36eq={y['BRAM36_equivalent']} DSP={y['DSP48E1']} "
                      f"({y['runtime_s']} s)", flush=True)
        rows.append(row)
        print(f"D={D}: {inf} cycles/inference = {inf / ASSUMED_CLOCK_MHZ:.1f} us @ assumed 100 MHz", flush=True)
    board = C.RESULTS / "board_measurements.json"
    return {"experiment": "E6 hardware analysis", "target": "PYNQ-Z2 (xc7z020clg400-1)", "zynq7020_capacity": ZYNQ7020,
            "config": {"N_FEAT": C.N_FEAT, "N_FRAMES": C.N_FRAMES, "N_CLASS": 2, "ACC_W": 8, "W": 40},
            "rows": rows, "vivado": vivado_reports(),
            "bitstream": ("generated: pynq_deployment/overlay/hdc_bruxism.bit" if
                          (C.ROOT / "pynq_deployment" / "overlay" / "hdc_bruxism.bit").exists() else "not generated"),
            "power_energy": (json.loads(board.read_text()) if board.exists() else
                             "no board measurement exists; a Vivado vectorless ESTIMATE is under vivado.power_vendor_estimate; "
                             "see pynq_deployment/notebooks/04_benchmark.ipynb and docs/BOARD_VALIDATION_TASKS.md")}


def plot(out):
    plt, fig, ax = C.new_figure((6.4, 4.0))
    D = [r["D"] for r in out["rows"]]
    ax.plot(D, [r["latency_at_assumed_clock"]["inference_us"] for r in out["rows"]], "o-", color="#2a6f97",
            label="FPGA inference (RTL cycles x assumed 100 MHz)")
    ax.plot(D, [r["latency_at_assumed_clock"]["learn_worst_us"] for r in out["rows"]], "s-", color="#5a8f3d",
            label="FPGA inference + learning, worst case (2 passes)")
    ax.plot(D, [r["software_reference"]["per_window_us_single"] for r in out["rows"]], "^--", color="#b0413e",
            label="software reference, laptop CPU (measured)")
    ax.set_yscale("log")
    ax.set_xticks(D)
    ax.set_xlabel("hypervector dimension D (bits)")
    ax.set_ylabel("time per window (microseconds, log)")
    ax.set_title("E6 latency per window (no board measurement)")
    ax.legend(fontsize=7)
    C.save_fig(fig, "E6_latency.png")
    plt.close(fig)
    if all("LUT" in r.get("resources_yosys", {}) for r in out["rows"]):
        plt, fig, ax = C.new_figure((6.4, 4.0))
        for key, col, lab in (("LUT_pct_zynq7020", "#2a6f97", "LUT"), ("FF_pct_zynq7020", "#5a8f3d", "FF"),
                              ("BRAM_pct_zynq7020", "#c98b2b", "BRAM")):
            ax.plot(D, [r["resources_yosys"][key] for r in out["rows"]], "o-", color=col, label=lab)
        ax.set_xticks(D)
        ax.set_xlabel("hypervector dimension D (bits)")
        ax.set_ylabel("% of Zynq-7020 (Yosys ESTIMATE, not Vivado)")
        ax.set_title("E6 resource estimate")
        ax.legend()
        C.save_fig(fig, "E6_resources_yosys_estimate.png")
        plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-yosys", action="store_true")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    res = run([1000, 2000] if a.quick else C.DIMS, not a.no_yosys and not a.quick)
    C.save_json("E6_hardware_analysis" + ("_quick" if a.quick else "") + ".json", res)
    if not a.quick:
        plot(res)
