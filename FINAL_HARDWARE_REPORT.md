# Final hardware report

Vivado 2024.1, part `xc7z020clg400-1` (PYNQ-Z2), build of 13 Nov 2026.
Configuration: D = 2000, W = 40, 8 features × 4 frames, 16 levels, 2 classes, 8-bit accumulators.
Sources: `rtl/vivado/reports/*.rpt`, `pynq_deployment/overlay/BUILD_INFO.txt`, `results/*.json`.
**No value in this report was measured on a physical board.** Full build narrative: `docs/VIVADO_BUILD_REPORT.md`.

## 1. Build outputs

| File | SHA-256 (first 16) | Notes |
|---|---|---|
| `pynq_deployment/overlay/hdc_bruxism.bit` (1,283,585 bytes) | `78f3c14df123deea` | identical to the final implementation run's bitstream |
| `pynq_deployment/overlay/hdc_bruxism.hwh` (322,348 bytes) | `dee2a7e34fdc2717` | same run (hand-off 00:45:41, bitstream 00:54:38) |
| `pynq_deployment/overlay/BUILD_INFO.txt` | — | tool, clock, slack, parameters, CRC-32 of the RTL files |

Two earlier bitstreams failed timing (−0.894 ns, −0.080 ns) and were deleted; the build script now refuses to
publish a bitstream with negative setup or hold slack.

## 2. Timing (post-route static timing analysis)

| Item | Value |
|---|---|
| Clock | `clk_fpga_0`, 10.000 ns (100 MHz), from the processor's FCLK0; single clock domain |
| Setup | WNS **+0.445 ns**, TNS 0, 0 failing endpoints of 16,988 |
| Hold | WHS **+0.041 ns**, 0 failing endpoints |
| Pulse width | +3.750 ns |
| Implied frequency of this run | ≈ 104.7 MHz (1 / (10 − 0.445) ns); not a characterised maximum |

Critical setup path (9.381 ns, 9 logic levels): query RAM output → saturating accumulator adder →
`acc_new_r` register (the learning datapath). Tightest hold path is inside Xilinx's AXI interconnect.

## 3. Utilisation (post-route)

| Resource | Accelerator (`hdc_bruxism_0`) | % of XC7Z020 | Whole system | % |
|---|---|---|---|---|
| LUT | 3,245 | 6.10 | 6,105 | 11.48 |
| FF | 1,998 | 1.88 | 5,831 | 5.48 |
| Block RAM | 8 RAMB36 + 1 RAMB18 (8.5 tiles) | 6.07 | 10 RAMB36 + 1 RAMB18 (10.5 tiles) | 7.50 |
| DSP48 | 0 | 0 | 0 | 0 |

Whole system = accelerator + AXI DMA + two AXI interconnects + reset block. All five accelerator memories are
block RAM.

## 4. DRC, methodology, routing

10,894 nets fully routed, 0 routing errors. No DRC errors. Warnings (PDCN-1569 ×3, RTSTAT-10, LUTAR-1 ×3)
are inside Xilinx's AXI protocol-converter FIFO; REQP-181 ×2 is an advisory. None is in the accelerator.

## 5. Latency and throughput

| Quantity | Value | Basis |
|---|---|---|
| Cycles per inference window | **1,905** | RTL simulation (`LAST_CYCLES`) and routed-netlist simulation; formula NW·(N+C+4)+C+3 |
| Cycles per learning window | 2,055 (one update pass), 2,205 (two) | same |
| Inference latency | **19.05 µs** | 1,905 cycles × the 10 ns clock that passes timing analysis |
| Throughput (engine only) | ≈ 52,500 windows/s | 1 / 19.05 µs |
| Item-memory generation after reset | 18,000 cycles (0.18 ms) | (F+1)·D |

These are cycle counts verified in simulation multiplied by the timing-verified clock period. They exclude
DMA and software overhead and are **not board measurements**. Margin against the 100 ms window hop of the
application: about 5,000×.

## 6. Power and energy

Not measured. Vivado `report_power` (vectorless, default activity, "Medium" confidence) estimates 1.468 W total
on-chip (1.331 W dynamic, 0.137 W static), about 0.05 W of it in the accelerator. This is a tool estimate
dominated by the processor; no energy-per-window figure is claimed.

## 7. Verification of the implemented design (no board)

| Check | Result |
|---|---|
| RTL vs Python reference, 11 configurations (Icarus Verilog) | bit-exact |
| RTL vs reference on real EMG-derived windows incl. on-device adaptation, 4 cases (E2) | bit-exact |
| **Routed netlist** of the accelerator vs Python reference (Vivado xsim + unisims, random back-pressure): inference, accumulate and error-driven learning, saturation, model read-back, restore, model reset, re-seeding | **bit-exact: 67 result beats, 626 register reads, 8 update passes** |
| `.bit` / `.hwh` same build, built from current RTL, driver IP names, register offsets, address window, DMA mode and widths, FCLK, DDR part | 25 / 25 checks (`results/overlay_verification.json`) |
| Verilator lint, six dimensions | clean |

Netlist-simulation limits: functional (no SDF delays); accelerator cell only (no DMA, interconnect or
processor model); Vivado's block-RAM power optimisation adds one input (`pwropt`, RAM read-enable, driven by
the reset block in the real design), which the harness ties to `aresetn`.

## 8. AXI interface as built

Accelerator AXI4-Lite `s_axi` at `0x4000_0000`–`0x4000_0FFF` on M_AXI_GP0; AXI DMA at `0x4040_0000`, simple
mode, 32-bit streams, 26-bit length register; interrupts {DMA MM2S, DMA S2MM, accelerator} on IRQ_F2P[2:0].
Register map: `docs/REGISTER_MAP.md`. Every register offset used by the driver is decoded in the RTL.

## 9. Not verified

* Any behaviour on the physical PYNQ-Z2 (configuration, DMA through `pynq.lib.dma`, driver board back-end,
  measured latency, power).
* Dimensions other than D = 2000 (no bitstream; timing unknown; Yosys estimates only).
* Timing simulation with back-annotated delays; full block-design simulation.
