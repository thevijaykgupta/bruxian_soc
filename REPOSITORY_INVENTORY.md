# Repository inventory

All repositories are kept **unmodified** under `upstream/` (shallow clones, 12 Nov 2026). Our code lives only in
`src/`, `rtl/`, `experiments/`, `scripts/`, `tests/`, `pynq_deployment/`. No upstream file was copied into
our source tree; reuse is at the level of algorithms, interfaces and verification method, as stated per row.
Build logs: `logs/upstream_baseline/`, `logs/upstream_checks/`.

| Repository | Commit | Licence | Language / target | Build & test result here | Used for |
|---|---|---|---|---|---|
| [harsha240yeager/1024-HDC](https://github.com/harsha240yeager/1024-HDC) (ZIP, sha256 `3e63ff82…30c2ac`, archive comment `4c75923f`) | `4c75923` | **No licence file.** README: "original work" | SystemVerilog + Python + C; ZedBoard `xc7z020clg484-1`, Vivado 2024.2 | Python: smoke test, split tests, stage-B tests, leakage audit pass; 82/82 paper-number checks pass. RTL (unmodified copy): AM and core cosim 500/500 under Icarus; bundle and encoder cosim 500/500 under Verilator (Icarus lacks `break`) | **Primary foundation**: encoding/bundling/AM algorithms, stream + AXI-Lite structure, golden-model cosim method |
| [lkorczowski/Tinnitus-n-Sleep](https://github.com/lkorczowski/Tinnitus-n-Sleep) | `f23ba87` | MIT (© 2020 SIOPI SAS) | Python (mne, old scikit-learn) | Not executed (needs its private clinical data and a 2020 environment) | Concept of adaptive amplitude thresholding + burst→episode scoring, re-implemented in `preprocessing/emg.py` |
| [RoMartino/AXI-HDC-Accelerator](https://github.com/RoMartino/AXI-HDC-Accelerator) | `22372be` | Apache-2.0 | VHDL + C++; Zybo Z7-20 (`xc7z020clg400-1`), PetaLinux | Not simulated (no VHDL simulator installed) | Reference for AXI-Lite + AXI-DMA partitioning; its Tcl confirmed the DDR part string shared with PYNQ-Z2 |
| [mihelog/HDC_hardware](https://github.com/mihelog/HDC_hardware) | `3861d95` | BSD-3-style (LBNL) | Verilog + Python (CNN-HDC images) | Does not compile stand-alone (generated include `verilog_params/weight_widths.vh` absent) | Design concept: confidence/margin-gated online learning → our error-driven + margin mode |
| [abbas-rahimi/HDC-EMG](https://github.com/abbas-rahimi/HDC-EMG) | `0b51ae2` | GPLv3 | MATLAB + `dataset.mat` | MATLAB code not run; dataset loaded and audited in Python | **Dataset only** (proxy experiments). No code reused |
| [sequint/nano_hamming](https://github.com/sequint/nano_hamming) | `841d5b6` | **No licence file** | Verilog | RTL compiles as Verilog-2005 only (uses `dist`, a SystemVerilog keyword); its testbench needs SystemVerilog `$fatal` → cannot run both in Icarus | Reference only; equivalent popcount written independently (`hdc_popcount`) |
| [rayogunjimi/FPGA-HDC](https://github.com/rayogunjimi/FPGA-HDC) | `cab09cb` | **No licence file** | Verilog + Python (text spam) | Compiles under Icarus; not run (needs generated memory files) | Reference only; nothing reused |
| [m-spr/RCEHDC](https://github.com/m-spr/RCEHDC) | `2c1a14a` | MIT | VHDL + Python; PYNQ-Z2 | Not simulated (VHDL) | PYNQ deployment pattern (overlay + DMA + notebook), LFSR-generated base vectors as a design idea |

## Integration decisions

1. **1024-HDC is the foundation but its RTL is not instantiated.** Its datapath is D-bit parallel
   (35.2k LUT at D = 1024), has no learning path, and targets ZedBoard. A word-serial BRAM design was written
   instead (`docs/HARDWARE_ARCHITECTURE.md` §1). Differences from upstream semantics, all deliberate:
   item memory from an on-chip LFSR instead of `$readmemh` files; thermometer level memory; permutation by
   time index instead of feature index; unbiased majority tie-break (upstream: `cnt >= floor(n/2)`).
2. **Board compatibility.** ZedBoard (`clg484`) bitstreams and the Zybo block design are not usable on
   PYNQ-Z2 (`clg400`, different PS configuration). A new block-design script was written.
3. **Licence-driven choices.** Code from repositories without a licence was not copied. GPLv3 code was not
   copied. See `LICENSES_AND_ATTRIBUTION.md`.
4. **Upstream prebuilt binaries** (`*.bit`, `*.elf`, `*.xsa` inside 1024-HDC) were not executed or used.

## Reproduce the upstream baseline

```bash
# Python checks (from upstream/1024-HDC/1024-HDC-main)
python python_ref/run_smoke_test.py
python scripts/check_paper_numbers.py
# RTL cosim on a copy (WSL / Linux with iverilog + verilator)
bash build/upstream_baseline/run_wsl.sh
bash build/upstream_baseline/run_wsl_verilator.sh
```
