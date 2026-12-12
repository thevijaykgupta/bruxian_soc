# P34 — HDC accelerator with on-device learning for sleep-bruxism detection (PYNQ-Z2)

A binary hyperdimensional-computing (HDC) classifier for EMG windows, implemented as a word-serial
block-RAM accelerator for the Zynq-7020, whose class model is **updated inside the programmable logic** from a
few labelled windows — no PC-side retraining for per-user adaptation.

> **Read this first.**
> * A real bitstream exists (`pynq_deployment/overlay/hdc_bruxism.bit`, Vivado 2024.1, timing met at
>   100 MHz) and its placed-and-routed netlist matches the Python reference bit-for-bit in simulation.
>   **Nothing has run on a physical board yet.**
> * **No labelled masseter sleep-bruxism data was available.** All accuracy numbers come from a proxy
>   dataset (forearm gestures, 5 subjects). They verify the algorithms; they are not bruxism results.
> * Power and energy have not been measured; only a Vivado estimate exists.

## Where to go

| You want to… | Open |
|---|---|
| Run everything on the laptop | [START_HERE.md](START_HERE.md) |
| Put it on the PYNQ-Z2 | [pynq_deployment/START_HERE_PYNQ.md](pynq_deployment/START_HERE_PYNQ.md) |
| See what is done / not done, with evidence | [PROJECT_STATUS.md](PROJECT_STATUS.md) |
| Read the results and their limits | [docs/RESULTS_AND_LIMITATIONS.md](docs/RESULTS_AND_LIMITATIONS.md) |
| Understand the algorithm and the SW/HW contract | [docs/HDC_SPECIFICATION.md](docs/HDC_SPECIFICATION.md) |
| Understand the hardware | [docs/HARDWARE_ARCHITECTURE.md](docs/HARDWARE_ARCHITECTURE.md), [docs/REGISTER_MAP.md](docs/REGISTER_MAP.md) |
| Know what the data can and cannot support | [DATASET_INVENTORY.md](DATASET_INVENTORY.md), [RESEARCH_SCOPE.md](RESEARCH_SCOPE.md) |
| Check reuse and licences | [REPOSITORY_INVENTORY.md](REPOSITORY_INVENTORY.md), [LICENSES_AND_ATTRIBUTION.md](LICENSES_AND_ATTRIBUTION.md) |
| Judge novelty | [docs/NOVELTY_ASSESSMENT.md](docs/NOVELTY_ASSESSMENT.md) |
| Read the Vivado build results | [docs/VIVADO_BUILD_REPORT.md](docs/VIVADO_BUILD_REPORT.md) |
| See what still needs the board / data | [docs/BOARD_VALIDATION_TASKS.md](docs/BOARD_VALIDATION_TASKS.md) |
| Fix a problem | [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |

## Headline results (proxy data; details and caveats in the report)

| Result | Value |
|---|---|
| RTL vs software | bit-exact in 11 configurations (D = 1,000–10,000) and on 4 real-window adaptation runs |
| Personalisation, binary proxy task, D = 2000 | balanced accuracy 0.74 (factory) → 0.92 / 0.95 / 0.97 / 0.99 with 5 / 10 / 20 / 50 labelled examples per class, learned by the FPGA update rule |
| Same, versus PC baselines | comparable to an LDA or MLP fitted to the same examples; not better |
| Dimension | accuracy flat from 1,000 to 10,000 bits on this data |
| Bit errors | < 0.01 loss up to 2 % flipped bits; larger D more robust; LDA/MLP degrade faster |
| Latency | 1,905 clock cycles per window at D = 2000 = 19.05 µs at the 100 MHz clock the design meets in Vivado (not measured on a board) |
| Area (Vivado, post-route, D = 2000) | accelerator 3,245 LUT, 1,998 FF, 8.5 BRAM tiles, 0 DSP (6 % / 2 % / 6 % of the XC7Z020); whole system 6,105 LUT |
| Timing (Vivado) | setup slack +0.445 ns, hold slack +0.041 ns at 100 MHz |

## Layout

```
upstream/            untouched third-party repositories (1024-HDC from the supplied ZIP + 7 clones)
src/p34hdc/          Python package: acquisition, preprocessing, features, hdc, learning, classification, evaluation
rtl/                 src (3 Verilog files), testbench, constraints, vivado (build.tcl, Yosys estimate)
experiments/         E1 dimension sweep, E2 SW-vs-RTL, E3 adaptation, E4 robustness, E5 baselines, E6 hardware
tests/               58 automated tests (unit, driver, notebooks, RTL equivalence)
scripts/             check_environment, inspect_datasets, demo_signal_processing, run_all, build_pynq_package, make_notebooks
datasets/            download scripts, metadata, splits; raw/ and processed/ are git-ignored
pynq_deployment/     self-contained board package (RTL, Vivado script, driver, notebooks, demo data, docs)
results/ figures/ logs/   outputs of actual runs
docs/                specification, architecture, methodology, report, novelty, troubleshooting, validation tasks
environment/         requirements.txt, install scripts
build/               scratch (simulation, Yosys); safe to delete
```

Two deviations from the suggested layout: the Python sub-packages sit under `src/p34hdc/` so they are
importable as one namespace, and `experiments/hardware_benchmarks/` holds both E2 and E6.
