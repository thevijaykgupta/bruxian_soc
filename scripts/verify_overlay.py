#!/usr/bin/env python3
"""Board-free verification of the generated overlay (pynq_deployment/overlay/).

Checks, from the files themselves:
  1. the .bit header (design, part, build time, tool version);
  2. the .hwh hardware hand-off (device, IP instances, parameters, address map, DMA, clock);
  3. that .bit and .hwh come from the same build of the same design;
  4. that the bitstream was built from the RTL currently in rtl/src (CRC in BUILD_INFO.txt);
  5. that the PYNQ driver, register model, demo data and notebooks are compatible with it.

It does NOT prove that the bitstream works on a board.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
OVL = ROOT / "pynq_deployment" / "overlay"

from p34hdc.hdc import regmodel as rm                       # noqa: E402
from p34hdc.hdc.core import HDCConfig                       # noqa: E402


def parse_bit_header(path: Path) -> dict:
    d = path.read_bytes()
    pos = 2 + struct.unpack(">H", d[:2])[0] + 2            # preamble, then 0x0001
    out = {"file_bytes": len(d)}
    names = {b"a": "design", b"b": "part", b"c": "date", b"d": "time"}
    while pos < 400:
        key = d[pos:pos + 1]
        if key == b"e":
            out["payload_bytes"] = struct.unpack(">I", d[pos + 1:pos + 5])[0]
            out["header_bytes"] = pos + 5
            break
        n = struct.unpack(">H", d[pos + 1:pos + 3])[0]
        out[names[key]] = d[pos + 3:pos + 3 + n].rstrip(b"\x00").decode("ascii")
        pos += 3 + n
    out["sync_word_present"] = b"\xaa\x99\x55\x66" in d[:4096]
    return out


def parse_hwh(path: Path) -> dict:
    root = ET.parse(path).getroot()
    info = root.find("SYSTEMINFO").attrib
    mods = {}
    for m in root.iter("MODULE"):
        params = {p.attrib["NAME"]: p.attrib.get("VALUE", "") for p in m.iter("PARAMETER")}
        mods[m.attrib["INSTANCE"]] = {"type": m.attrib.get("MODTYPE"), "vlnv": m.attrib.get("VLNV"), "params": params}
    mem = [{k: r.attrib.get(k) for k in ("INSTANCE", "BASEVALUE", "HIGHVALUE", "MASTERBUSINTERFACE", "SLAVEBUSINTERFACE")}
           for r in root.iter("MEMRANGE")]
    return {"vivado": root.attrib.get("VIVADOVERSION"), "timestamp": root.attrib.get("TIMESTAMP"),
            "system": dict(info), "modules": mods, "memranges": mem}


def main() -> int:
    bit, hwh, binfo = OVL / "hdc_bruxism.bit", OVL / "hdc_bruxism.hwh", OVL / "BUILD_INFO.txt"
    if not (bit.exists() and hwh.exists() and binfo.exists()):
        print("SKIPPED: overlay not present (build it with rtl/vivado/build.tcl)")
        return 0
    b, h, info = parse_bit_header(bit), parse_hwh(hwh), binfo.read_text()
    checks: dict[str, bool] = {}
    notes: dict[str, object] = {}

    # ---- 1/2: individual files ----
    checks["bit: design is the block-design wrapper"] = b.get("design", "").startswith("hdc_bruxism_wrapper")
    checks["bit: part is xc7z020clg400 (PYNQ-Z2)"] = b.get("part") == "7z020clg400"
    checks["bit: configuration sync word present"] = b["sync_word_present"]
    checks["bit: length field matches file size"] = b.get("payload_bytes", -1) + b.get("header_bytes", 0) == b["file_bytes"]
    s = h["system"]
    checks["hwh: device 7z020 / clg400 / zynq"] = (s.get("DEVICE"), s.get("PACKAGE"), s.get("ARCH")) == ("7z020", "clg400", "zynq")
    checks["hwh: design name hdc_bruxism"] = s.get("NAME") == "hdc_bruxism"

    # ---- 3: same build ----
    t_bit = dt.datetime.strptime(b["date"] + " " + b["time"], "%Y/%m/%d %H:%M:%S")
    t_hwh = dt.datetime.strptime(h["timestamp"], "%a %b %d %H:%M:%S %Y")
    gap_min = (t_bit - t_hwh).total_seconds() / 60
    notes["hwh_generated"], notes["bit_generated"], notes["minutes_between"] = str(t_hwh), str(t_bit), round(gap_min, 1)
    checks["same build: bitstream written 0-90 min after the hand-off"] = 0 <= gap_min <= 90
    ver = re.search(r"Version=([\d.]+)", b["design"])
    checks["same build: identical Vivado version"] = bool(ver) and ver.group(1) == h["vivado"]
    checks["same build: wrapper name derives from hwh design name"] = b["design"].startswith(s.get("NAME", "?") + "_wrapper")

    # ---- 4: built from the current RTL ----
    crc_ok = True
    for name, crc in re.findall(r"rtl: (\S+) bytes=\d+ crc32=([0-9a-f]+)", info):
        for base in (ROOT / "rtl" / "src", ROOT / "pynq_deployment" / "rtl" / "src"):
            cur = format(zlib.crc32((base / name).read_bytes()) & 0xFFFFFFFF, "08x")
            if cur != crc:
                crc_ok = False
                notes.setdefault("rtl_crc_mismatch", []).append(f"{base.relative_to(ROOT)}/{name}: now {cur}, built {crc}")
    checks["bitstream built from the RTL now in rtl/src and pynq_deployment/rtl/src"] = crc_ok and "rtl:" in info
    wns = float(re.search(r"setup WNS: (-?[\d.]+)", info).group(1))
    whs = float(re.search(r"hold WHS: (-?[\d.]+)", info).group(1))
    notes["setup_wns_ns"], notes["hold_whs_ns"] = wns, whs
    checks["timing met (setup and hold slack >= 0)"] = wns >= 0 and whs >= 0

    # ---- 5: driver / register-map compatibility ----
    mods = h["modules"]
    checks["driver: IP instance 'hdc_bruxism_0' exists (default ip_name)"] = mods.get("hdc_bruxism_0", {}).get("type") == "hdc_bruxism_top"
    checks["driver: IP instance 'axi_dma_0' exists (default dma_name)"] = mods.get("axi_dma_0", {}).get("type") == "axi_dma"
    hp = mods["hdc_bruxism_0"]["params"]
    cfg = HDCConfig(D=int(hp["D"]), W=int(hp["W"]), n_feat=int(hp["N_FEAT"]), n_frames=int(hp["N_FRAMES"]),
                    n_levels=int(hp["N_LEVELS"]), n_class=int(hp["N_CLASS"]), acc_w=int(hp["ACC_W"]))
    notes["accelerator_parameters"] = {k: hp[k] for k in ("D", "W", "N_FEAT", "N_FRAMES", "N_LEVELS", "N_CLASS", "ACC_W")}
    kv = dict(t.split("=") for t in info.split("parameters:")[1].split())
    checks["hwh parameters equal BUILD_INFO parameters"] = all(str(hp[k]) == kv[k] for k in kv)
    rng = next(r for r in h["memranges"] if r["INSTANCE"] == "hdc_bruxism_0")
    base, high = int(rng["BASEVALUE"], 16), int(rng["HIGHVALUE"], 16)
    notes["accelerator_address"] = f"0x{base:08X}-0x{high:08X} via {rng['MASTERBUSINTERFACE']}"
    dma_rng = next(r for r in h["memranges"] if r["INSTANCE"] == "axi_dma_0" and r["SLAVEBUSINTERFACE"] == "S_AXI_LITE")
    notes["dma_address"] = f"{dma_rng['BASEVALUE']}-{dma_rng['HIGHVALUE']}"
    max_off = rm.REG_STG0 + 4 * ((cfg.W * cfg.acc_w + 31) // 32) - 4
    checks["address window covers every register the driver uses"] = high - base >= max_off + 3
    checks["accelerator control bus is 's_axi' on M_AXI_GP0"] = (rng["SLAVEBUSINTERFACE"], rng["MASTERBUSINTERFACE"]) == ("s_axi", "M_AXI_GP0")
    rtl_top = (ROOT / "rtl" / "src" / "hdc_bruxism_top.v").read_text()
    regs = {n: v for n, v in vars(rm).items() if n.startswith("REG_") and isinstance(v, int)}
    in_rtl = {int(x, 16) for x in re.findall(r"12'h([0-9A-Fa-f]{3})", rtl_top)}
    missing = [n for n, v in regs.items() if v not in in_rtl]
    checks["every driver register offset is decoded in the RTL"] = not missing
    if missing:
        notes["registers_missing_in_rtl"] = missing
    dp = mods["axi_dma_0"]["params"]
    checks["DMA: simple mode (no scatter-gather), as pynq.lib.dma expects"] = dp.get("c_include_sg") == "0"
    checks["DMA: 32-bit stream data both directions"] = dp.get("c_m_axis_mm2s_tdata_width") == "32" and dp.get("c_s_axis_s2mm_tdata_width") == "32"
    max_bytes = 256 * rm.beats_per_window(cfg) * 4
    notes["dma_max_transfer_bytes"], notes["driver_max_batch_bytes"] = (1 << int(dp["c_sg_length_width"])) - 1, max_bytes
    checks["DMA: length register wide enough for the driver's largest batch"] = (1 << int(dp["c_sg_length_width"])) > max_bytes
    pp = mods["processing_system7_0"]["params"]
    notes["fclk0_mhz"], notes["ddr_part"] = pp.get("PCW_FPGA0_PERIPHERAL_FREQMHZ"), pp.get("PCW_UIPARAM_DDR_PARTNO")
    checks["PS: FCLK0 = 100 MHz as constrained"] = pp.get("PCW_FPGA0_PERIPHERAL_FREQMHZ") == "100"
    checks["PS: PYNQ-Z2 DDR part and 50 MHz crystal"] = (pp.get("PCW_UIPARAM_DDR_PARTNO") == "MT41J256M16 RE-125"
                                                         and pp.get("PCW_CRYSTAL_PERIPHERAL_FREQMHZ", "").startswith("50"))
    checks["PS: fabric interrupt enabled and concat present"] = pp.get("PCW_USE_FABRIC_INTERRUPT") == "1" and "xlconcat_0" in mods
    model = ROOT / "pynq_deployment" / "data" / f"factory_model_D{cfg.D}.npz"
    checks["demo factory model exists for this bitstream's dimension"] = model.exists()
    nb = (ROOT / "pynq_deployment" / "notebooks" / "01_hardware_self_test.ipynb").read_text()
    checks["notebook emulator fallback uses the same configuration"] = (
        f"D={cfg.D}, n_feat={cfg.n_feat}, n_frames={cfg.n_frames}, n_class={cfg.n_class}" in nb)

    ok = all(checks.values())
    rep = {"what": "static verification of overlay files; not a board test", "bit": b,
           "hwh": {"vivado": h["vivado"], "timestamp": h["timestamp"], "system": s,
                   "instances": {k: v["type"] for k, v in mods.items()}},
           "checks": checks, "notes": notes, "passed": ok}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "overlay_verification.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    for k, v in checks.items():
        print(f"  [{'PASS' if v else 'FAIL'}] {k}")
    for k, v in notes.items():
        print(f"      {k}: {v}")
    print("OVERLAY VERIFICATION", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
