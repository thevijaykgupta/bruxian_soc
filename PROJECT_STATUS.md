# Project status

Last updated: 13 Nov 2026. Development machine: Windows 11, Python 3.10.11; Icarus Verilog 12.0,
Verilator 5.020 and Yosys 0.33 inside WSL Ubuntu 24.04; **Vivado 2024.1** at `C:\Xilinx\Vivado\2024.1`
(not on PATH; no PYNQ-Z2 board files installed); Questa present but unlicensed; **no PYNQ-Z2 board**.

## Definition of done — with evidence

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Original 1024-HDC inspected and tested | **Done** | `logs/upstream_baseline/`: Python smoke/split/stage-B tests pass, 82/82 paper-number checks, RTL cosim 500/500 for AM, core, bundle, encoder (on an unmodified copy) |
| 2 | Relevant repositories inspected and attributed | **Done** | `REPOSITORY_INVENTORY.md`, `LICENSES_AND_ATTRIBUTION.md`, `logs/upstream_checks/` |
| 3 | Accessible datasets downloaded and validated | **Done** | CAP: brux1, brux2, n1, n2, n3, n5 all SHA-256 verified (12/12 files); HDC-EMG audited; `datasets/metadata/` |
| 4 | Dataset limitations documented | **Done** | `DATASET_INVENTORY.md` (incl. truncated brux1.edf, mixed sampling rates, no bruxism labels) |
| 5 | Python preprocessing pipeline works | **Done** | `tests/test_driver_and_pipeline.py`; `figures/SP_*` |
| 6 | Python HDC reference works | **Done** | `tests/test_hdc_core.py` (25 tests) |
| 7 | LDA and MLP baselines | **Done** (proxy labels) | `results/E5_baseline_comparison.json`, E3 |
| 8 | Online learning in the software reference | **Done** | `HDCModel.step_hv`; unit tests; E3 |
| 9 | RTL compiles and passes testbenches | **Done** (simulation, re-run after the two timing pipeline stages) | `tests/test_rtl_equivalence.py`: 11/11; Verilator lint clean for six D |
| 10 | RTL and Python bit-exact | **Done** (simulation) | same, plus `results/E2_sw_vs_rtl.json` (`all_bit_exact: true`) |
| 11 | FPGA-side online learning implemented and verified in simulation | **Done** (simulation) | E2: accumulators/prototypes change inside the RTL and equal the reference; saturation case `saturate3` |
| 12 | Vivado project scripts prepared | **Done, executed** (Vivado 2024.1) | `rtl/vivado/build.tcl`, `pynq_z2_ps7_preset.tcl`, `rtl/vivado/build_vivado.log` |
| 13 | PYNQ driver and notebooks prepared | **Prepared; run on the emulator only** | `tests/test_notebooks_and_package.py` (4 notebooks) |
| 14 | Real bitstream | **Done** for D = 2000 | `pynq_deployment/overlay/hdc_bruxism.bit` + `.hwh` + `BUILD_INFO.txt`; timing met (WNS +0.445 ns, WHS +0.041 ns at 100 MHz); `docs/VIVADO_BUILD_REPORT.md`; `results/overlay_verification.json` (25/25); post-implementation netlist bit-exact vs software (`results/postimpl_simulation.json`) |
| 15 | Laptop experiments execute reproducibly | **Done** | `scripts/run_all.py`; seeded; `logs/experiments/`, `logs/run_all/` |
| 16 | Results and plots from actual runs | **Done** | `results/*.json`, `figures/*.png` |
| 17 | PYNQ deployment instructions | **Done** (bitstream included; untested on hardware) | `pynq_deployment/START_HERE_PYNQ.md` |
| 18 | Files organised and documented | **Done** | `README.md` |
| 19 | Final audit of remaining board validation | **Done** | `docs/BOARD_VALIDATION_TASKS.md` |

## Blockers

| Blocker | Effect | What is needed |
|---|---|---|
| No PYNQ-Z2 board | the bitstream has never been loaded; no DMA, latency or power validation on hardware | follow `pynq_deployment/START_HERE_PYNQ.md` from step 3 |
| Only D = 2000 implemented | other dimensions have no bitstream and unknown timing | `vivado -mode batch -source build.tcl -tclargs D <n>` (the script rejects failing timing) |
| BruxSense dataset absent | no bruxism detection results | data and the information listed in `DATASET_INVENTORY.md` §A |
| 1024-HDC has no licence | derivative publication needs the author's consent | contact the author |

## Test results (latest full run)

`python -m pytest tests -q` → 61 tests: unit (25), driver + pipeline (18), notebooks + package (6),
RTL equivalence (11, requires a simulator), overlay (3, require the built overlay).
Latest run: `logs/tests_after_vivado.log`.

## Changes made to this machine

* `apt install iverilog verilator yosys` inside the WSL Ubuntu distribution (remove with `apt remove`).
* `pip install mne` in the user Python.
* Vivado build directory `C:\Users\thevi\p34_vivado_build` (about 150 MB; Vivado cannot build in a path with
  spaces). Safe to delete; `build.tcl` recreates it.
* Nothing else outside the project folder. The supplied ZIP is unmodified
  (sha256 `3e63ff8238c3b8c6a7fbb240535a6a7d7ce52b94b2b2fbb113f025224030c2ac`).

## Reproduce

| Result | Command |
|---|---|
| Everything, reduced | `python scripts/run_all.py --quick` |
| Everything | `python scripts/run_all.py` |
| Tests | `python -m pytest tests -q` |
| RTL equivalence only | `python -m pytest tests/test_rtl_equivalence.py -q` |
| Lint | `bash rtl/testbench/run_lint.sh` (WSL/Linux) |
| E1 … E6 | `python scripts/run_all.py --only e1` … `e6` |
| Signal-processing figures | `python scripts/demo_signal_processing.py` |
| Deployment package | `python scripts/build_pynq_package.py` |
| Bitstream (needs Vivado, ~9 min) | `cd rtl/vivado && vivado -mode batch -source build.tcl` |
| Overlay consistency check | `python scripts/verify_overlay.py` |
| Post-implementation netlist simulation (~10 min) | `python scripts/run_postimpl_sim.py` |

## Known issues

* E6 software-latency figures were taken while other jobs were running; treat them as rough.
* Yosys estimates (other dimensions) are about 2× higher in LUTs than Vivado's result at D = 2000.
* Timing margin is small (+0.445 ns); a rebuild with another tool version may need `FCLK_MHZ 50`.
* The rule-based burst detector is deliberately simple and over-triggers on chin EMG.
