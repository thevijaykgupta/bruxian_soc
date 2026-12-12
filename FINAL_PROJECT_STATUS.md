# Final project status (13 Nov 2026)

Everything that can be done on this laptop is done. What remains needs the physical PYNQ-Z2 or the BruxSense data.

## Complete, with evidence

| Item | Evidence |
|---|---|
| Upstream 1024-HDC reproduced unmodified | `logs/upstream_baseline/` (4 co-simulations 500/500, 82/82 paper checks) |
| Seven reference repositories inspected, licences recorded | `REPOSITORY_INVENTORY.md`, `LICENSES_AND_ATTRIBUTION.md` |
| Datasets acquired and audited | CAP Sleep 12/12 files SHA-256 verified; HDC-EMG audited; `DATASET_INVENTORY.md` |
| Preprocessing, features, HDC reference, baselines, on-device learning model | `src/p34hdc/`, unit tests |
| RTL with FPGA-side learning, bit-exact with the reference | `tests/test_rtl_equivalence.py` (11 configurations), E2 |
| Experiments E1–E6 on proxy data | `results/`, `figures/`, `FINAL_RESULTS_AND_LIMITATIONS.md` |
| Vivado synthesis, implementation, bitstream, hand-off (D = 2000) | `pynq_deployment/overlay/`, `rtl/vivado/reports/`, `FINAL_HARDWARE_REPORT.md` |
| Timing closure at 100 MHz | setup +0.445 ns, hold +0.041 ns |
| Routed-netlist simulation bit-exact (inference, learning, reset, read-back) | `results/postimpl_simulation.json` |
| Overlay consistency and driver compatibility | `results/overlay_verification.json` (25/25) |
| PYNQ driver, four notebooks, deployment package and ZIP | `P34_PYNQ2_FINAL_DEPLOYMENT.zip`, `PYNQ_DEPLOYMENT_GUIDE.md` |
| Automated tests | `logs/tests_after_vivado.log` |

## Requires the physical PYNQ-Z2 (not done)

1. Load the overlay; read `VERSION`/`PARAM`.
2. Hardware self-test (notebook 01) — expected 67 windows, 626 register reads, bit-exact.
3. DMA transfers through `pynq.lib.dma`, batches of 1, 2, 256 and more windows.
4. Factory-model restore, inference, on-device learning, save/reset/restore (notebooks 02, 03).
5. Measured latency (`LAST_CYCLES` × real FCLK), end-to-end throughput, ARM software reference (notebook 04).
6. Power and energy with an external meter.
7. Long-run stability; interrupt path if wanted.

## Requires BruxSense or another labelled masseter dataset (not done)

1. Data access, ethics, channel/label facts (`DATASET_INVENTORY.md` §A).
2. Reader for the lab format; masseter preprocessing preset; raw-EMG features.
3. Rerun E1–E5 with subject-wise and night-wise splits; hyper-parameters chosen on development subjects only.
4. Only then: any sensitivity, specificity or false-alarm claim for sleep bruxism.

## Other open items

| Item | Note |
|---|---|
| Dimensions other than 2000 | no bitstream; `build.tcl -tclargs D <n>` (rejects failing timing) |
| Timing margin | +0.445 ns; another tool version or seed may need `FCLK_MHZ 50` |
| Licence of 1024-HDC | none stated; author's permission needed before publishing a derivative |
| Novelty | systematic prior-art review still required |
| Live acquisition front-end | outside this project |

## Machine state

Vivado 2024.1 at `C:\Xilinx\Vivado\2024.1` (not on PATH; scripts locate it). Vivado build directory
`C:\Users\thevi\p34_vivado_build` (space-free path; deletable). Icarus/Verilator/Yosys in WSL Ubuntu.
The supplied `1024-HDC-main.zip` is unmodified (sha256 `3e63ff82…30c2ac`).

## Reproduce the final checks

```bash
python -m pytest tests -q
```
```bash
python scripts/verify_overlay.py
```
```bash
python scripts/run_postimpl_sim.py
```
