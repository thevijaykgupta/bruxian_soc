# Remaining validation tasks (final audit)

Everything in this list is **not done**. Each item states what proves it.

## A. Vivado work — done for D = 2000 (see `VIVADO_BUILD_REPORT.md`)
| # | Task | Status |
|---|---|---|
| A1 | Run `rtl/vivado/build.tcl` | done, Vivado 2024.1 |
| A2 | Block RAM inference for the five memories | done: 8 RAMB36 + 1 RAMB18 |
| A3 | Timing closure at 100 MHz | done: WNS +0.445 ns, WHS +0.041 ns |
| A4 | Post-route utilisation | done: accelerator 3,245 LUT / 1,998 FF / 8.5 BRAM / 0 DSP |
| A5 | Vendor power estimate | done (estimate only): 1.47 W total, ~0.05 W accelerator |
| A6 | Post-implementation netlist simulation | done: bit-exact vs software |
| A7 | **Still open:** implement D = 1000, 4000, 6000, 8000, 10000 and check timing | not done |
| A8 | **Still open:** timing simulation with SDF, and simulation of the whole block design with a processor bus model | not done |

## B. Requires the PYNQ-Z2
| # | Task | Evidence |
|---|---|---|
| B1 | Overlay loads; `VERSION`/`PARAM` readable | notebook 01, first cells |
| B2 | Hardware self-test passes (bit-exact vs software) | notebook 01: `SELF-TEST PASSED` on backend "PYNQ-Z2 programmable logic" |
| B3 | DMA batches of 1, 2, 256 and >256 windows | notebook 02 |
| B4 | Factory model restore and read-back | notebook 02 §1 |
| B5 | On-device personalisation changes the model and matches the reference | notebook 03 |
| B6 | Save / reset / restore | notebook 03, last section |
| B7 | Measured latency: `LAST_CYCLES` × real FCLK; end-to-end throughput; ARM software reference | notebook 04 → `results/board_measurements.json` |
| B8 | Power and energy per window with an external meter (idle vs active), several repetitions | manual entries in notebook 04; document the instrument |
| B9 | Long-run stability (≥ 1 h continuous windows, no `frame_err`/`cmd_err`) | status log |
| B10 | Interrupt path (`irq_en`) if interrupts are wanted | not exercised by the driver |

## C. Requires data
| # | Task |
|---|---|
| C1 | Obtain BruxSense (or another labelled masseter dataset); complete the checklist in `DATASET_INVENTORY.md` §A |
| C2 | Rerun E1–E5 on it with subject-wise and night-wise splits |
| C3 | Live acquisition chain (electrodes → ADC → PS) — no acquisition front-end is part of this project |
| C4 | Optional: download more CAP controls (`--records n4 n6 …`) if the demonstrations are to cover more |

## D. Research
| # | Task |
|---|---|
| D1 | Systematic prior-art search before any novelty claim (`docs/NOVELTY_ASSESSMENT.md`) |
| D2 | Permission/licence from the 1024-HDC author for derivative publication |
| D3 | Independent hyper-parameter selection on development subjects |
