# Sleep Bruxism Detection Using Hyperdimensional Computing on PYNQ-Z2

**An FPGA-Accelerated, Adaptive EMG Classification Framework with On-Device Learning**

![Platform](https://img.shields.io/badge/Platform-PYNQ--Z2%20%7C%20Zynq--7020-1f4e79)
![Vivado](https://img.shields.io/badge/Vivado-2024.1-a67c00)
![RTL](https://img.shields.io/badge/RTL-Verilog--2005-39424e)
![HDC](https://img.shields.io/badge/Method-Hyperdimensional%20Computing-5b8c85)
![Validation](https://img.shields.io/badge/Hardware-Simulation%20Only-bd6b73)

## Authors

1. **Vijay Kumar Gupta**

---

## Project Overview

Sleep bruxism is repetitive jaw-muscle activity during sleep, including rhythmic or sustained masseter contraction. Instrumented assessment commonly combines clinical criteria with electromyography (EMG) and, where available, audio, video or actigraphic evidence. Reliable automatic analysis is clinically useful because manual review of overnight recordings is time-consuming, and non-contact or low-burden wearable systems could reduce the burden of repeated sleep studies.

This repository implements and evaluates an edge-oriented binary HDC classifier for EMG windows on a PYNQ-Z2. It uses:

- fixed-width hypervectors;
- an LFSR-generated item memory;
- feature-level binding and temporal permutation;
- majority bundling;
- associative-memory prototypes;
- Hamming-distance classification;
- saturating-accumulator updates executed in the programmable logic.

HDC represents information as distributed binary patterns rather than scalar floating-point features. XOR binding, cyclic permutation and population voting provide a compact, regular compute kernel suitable for FPGA memory and pipeline structures. The Zynq-7020 PS/PL split keeps data acquisition, preprocessing and experiment control in Python while encoding, similarity computation and model updates can execute in programmable logic.

> [!IMPORTANT]
> **Research status:** the HDC implementation, RTL, Vivado overlay and evaluation pipeline are substantially implemented. The present supervised accuracy, robustness and personalisation results use forearm-gesture proxy EMG, not clinical bruxism data. **No labelled masseter sleep-bruxism dataset was available, no PYNQ-Z2 board was used, and no bruxism detection or hardware latency/power claim is supported by this repository alone.**

**Current navigation**

| Need | Document |
|---|---|
| Laptop workflow | [START_HERE.md](START_HERE.md) |
| PYNQ-Z2 deployment | [PYNQ_DEPLOYMENT_GUIDE.md](PYNQ_DEPLOYMENT_GUIDE.md) |
| Project status | [FINAL_PROJECT_STATUS.md](FINAL_PROJECT_STATUS.md) |
| Technical results | [FINAL_RESULTS_AND_LIMITATIONS.md](FINAL_RESULTS_AND_LIMITATIONS.md) |
| Dataset constraints | [DATASET_INVENTORY.md](DATASET_INVENTORY.md) |
| HDC mathematics | [docs/HDC_SPECIFICATION.md](docs/HDC_SPECIFICATION.md) |
| Hardware architecture | [docs/HARDWARE_ARCHITECTURE.md](docs/HARDWARE_ARCHITECTURE.md) |
| Vivado report | [docs/VIVADO_BUILD_REPORT.md](docs/VIVADO_BUILD_REPORT.md) |
| Remaining validation | [docs/BOARD_VALIDATION_TASKS.md](docs/BOARD_VALIDATION_TASKS.md) |

---

## Implementation Status

| Area | Status | Evidence |
|---|---|---|
| Python preprocessing and features | **Implemented** | [src/p34hdc/](src/p34hdc/) |
| HDC reference model | **Implemented** | [src/p34hdc/hdc/core.py](src/p34hdc/hdc/core.py) |
| Temporal HDC encoding | **Implemented** | 4 frames, 8 features, 16 quantisation levels |
| PS-side training and PS-side retraining | **Implemented** | `HDCModel`, `scripts/run_all.py`, E1/E3/E5 |
| FPGA-side on-device update | **Implemented and verified in RTL simulation** | [rtl/src/hdc_bruxism_core.v](rtl/src/hdc_bruxism_core.v), E2 |
| Vivado block design and D=2000 bitstream | **Implemented** | [pynq_deployment/overlay/](pynq_deployment/overlay/) |
| PYNQ driver and notebooks | **Prepared; emulator-tested** | [pynq_deployment/drivers/](pynq_deployment/drivers/) |
| Physical PYNQ-Z2 validation | **Not done** | no board available |
| Labelled masseter bruxism detection | **Not done** | no BruxSense or equivalent labelled dataset |
| Board latency, throughput and power | **Not measured** | cycle estimates and Vivado estimates only |

## Key Features

### Implemented

- Window-based EMG preprocessing and feature extraction.
- MAV and waveform-length features; ZC and slope-sign-change support in the feature module.
- 1st/99th-percentile quantisation to 16 levels.
- LFSR-generated item memory and continuous level hypervectors.
- XOR binding, cyclic word-permutation, majority bundling and Hamming classification.
- Signed, saturating accumulator prototypes with accumulate and error-driven learning modes.
- AXI4-Lite configuration/readback and AXI4-Stream DMA window/result framing.
- A bit-exact Python reference model and RTL register model.
- RTL equivalence tests across dimensions and learning conditions.
- LDA and MLP baseline classifiers.
- Dimension sweep, personalisation, robustness and hardware-analysis experiments.
- A generated PYNQ-Z2 deployment package with overlay and Jupyter notebooks.

### Partial

- PYNQ board integration is packaged but not executed on silicon.
- Live EMG acquisition is not included; preprocessing receives already-acquired samples.
- Vivado implementation exists only for D=2000.
- Yosys resource estimates exist for D=1000, 4000, 6000, 8000 and 10000, but no corresponding bitstreams are published.

### Planned / Not Yet Supported

- Labelled masseter data acquisition and night-wise clinical validation.
- Board DMA, clock, reset and interrupt validation.
- Measured inference latency and external power measurement.
- A timing-clean implementation for additional hypervector dimensions.
- Real-time electrode-to-ADC acquisition and clinical false-alarm analysis.

---

## System Architecture

```mermaid
flowchart LR
    A[EMG acquisition or dataset] --> B[Dataset handling]
    B --> C[Preprocessing<br/>filtering and segmentation]
    C --> D[Feature extraction<br/>MAV / WL / optional ZC]
    D --> E[Quantisation<br/>16 levels]
    E --> F[Temporal encoder<br/>binding and permutation]
    F --> G[Item memory<br/>LFSR hypervectors]
    G --> H[Query hypervector<br/>word majority bundling]
    H --> I[Associative memory<br/>class prototypes]
    I --> J[Hamming similarity<br/>argmin selection]
    J --> K[Bruxism / proxy-class output]

    subgraph PS["Processing System (Zynq Cortex-A9)"]
        P1[Python application]
        P2[Dataset management]
        P3[Preprocessing and feature pipeline]
        P4[Quantisation and model export]
        P5[LDA / MLP baselines]
        P6[AXI-Lite and DMA control]
    end

    subgraph PL["Programmable Logic (XC7Z020)"]
        L1[LFSR item memory]
        L2[Binding and temporal encoding]
        L3[Word-serial bundle engine]
        L4[Associative-memory prototypes]
        L5[Hamming similarity]
        L6[Saturating accumulator updates]
    end

    P1 --> P6
    P6 <-->|AXI4-Lite: 0x40000000<br/>AXI DMA: 0x40400000| PL
    P6 <-->|32-bit AXI4-Stream<br/>S_AXIS levels / M_AXIS result| PL
```

The PS quantises features and sends level values to the PL. The PL performs item-memory lookup, binding, temporal permutation, bundling, Hamming comparison and optional accumulator updates. The top-level interface decodes the register map in [docs/REGISTER_MAP.md](docs/REGISTER_MAP.md).

---

## HDC Architecture

The default design uses:

| Parameter | Default | Meaning |
|---|---:|---|
| D | 2000 | Hypervector dimension |
| W | 40 | Datapath / memory word width |
| NW | 50 | W-bit words per hypervector |
| F | 8 | Features per frame |
| T | 4 | Frames per window |
| N | 32 | Terms per window |
| Q | 16 | Quantisation levels |
| C | 2 | Binary deployment classes |
| ACC_W | 8 | Signed accumulator width |

### Item Memory

A 32-bit Galois LFSR generates the feature and level-base hypervectors. Its reset seed is `0x1D872B41`, and the polynomial is `x^32 + x^22 + x^2 + x + 1`. A 32-bit state of zero is replaced with one.

The item memory contains `F+1` hypervectors:

- `ID_f` for each feature identifier;
- `L0` as the level-memory base.

The FPGA generates item memory after reset or `CMD=IM_INIT`; no precomputed item-memory table is required inside the accelerator.

### Continuous Level and Temporal Encoding

For level `q`, a thermometer flip mask of the base level memory is applied:

```text
Lq[i] = L0[i] XOR (i < q × floor(D / (2 × (Q - 1))))
```

The bound term for feature `f`, level `q` and frame `t` is:

```text
B[f,q,t] = permute_t(ID_f XOR Lq)
```

Permutation is a cyclic word offset: frame `t` points to word `(w+t) mod NW`.

### Bundling and Associative Memory

The 32 terms from four frames are bundled one W-bit word at a time. For each bit, the query is:

```text
1  when 2 × count > N
0  when 2 × count < N
i mod 2 when tied
```

The class prototype is binary, and classification uses minimum Hamming distance. The lowest-index class wins a distance tie.

### On-Device Learning

The hardware stores signed saturating accumulators for every class and hypervector bit. Their prototype bit is derived from accumulator sign:

```text
prototype[i] = 1  if accumulator[i] > 0
prototype[i] = 0  if accumulator[i] < 0
prototype[i] = i mod 2 if accumulator[i] = 0
```

For labelled query `y`, accumulator updates are:

- **Mode 0, accumulate:** add `±step` to the class-y accumulator.
- **Mode 1, error-driven:** update on misclassification, or within a configurable margin.

The update is saturating and is executed in the programmable logic. The host reads or restores accumulator words; it does not directly write prototype words.

```mermaid
flowchart LR
    W[Level window] --> Q[Quantised terms]
    Q --> E[Bind + permute]
    E --> B[Word majority bundle]
    B --> X[Binary query]
    X --> S[XOR + popcount]
    S --> D[Hamming distances]
    D --> P[Predicted class]
    P --> U{Learning enabled?}
    U -->|No| R[Return result]
    U -->|Yes| A[Update accumulator RAM]
    A --> T[Re-threshold prototype]
    T --> R
```

---

## FPGA Implementation

### Platform

- Target: **PYNQ-Z2**
- FPGA: **Xilinx Zynq-7020, XC7Z020CLG400-1**
- Design clock: **100 MHz**
- Tool: **Vivado 2024.1**
- RTL: plain Verilog-2005

The Vivado block design contains the Zynq PS, an accelerator IP, AXI DMA, AXI interconnects and reset logic.

### RTL Modules

| Module | Responsibility |
|---|---|
| [hdc_bruxism_core.v](rtl/src/hdc_bruxism_core.v) | Encoding, bundling, classification, accumulator learning and memories |
| [hdc_bruxism_top.v](rtl/src/hdc_bruxism_top.v) | AXI4-Lite, AXI4-Stream, DMA framing, status and register block |
| [hdc_primitives.v](rtl/src/hdc_primitives.v) | LFSR, RAM, bind/permutation, bundling, popcount and accumulator primitives |
| [tb_hdc_top.v](rtl/testbench/tb_hdc_top.v) | RTL self-test and equivalence stimulus |

### AXI Communication

- Accelerator AXI4-Lite: `0x40000000` / `0x40000000–0x400000FF` in the deployment.
- AXI DMA: `0x40400000`.
- Input: 32-bit AXI4-Stream level words.
- Output: one 32-bit prediction beat per window.
- Default batch: 256 windows.
- DMA mode: simple mode, scatter-gather disabled.

The AXI addresses are declared by the Vivado block design and read from the `.hwh`; the Python driver does not need to hard-code the PYNQ overlay IP addresses.

### Build Status

The only published implementation is D=2000. Vivado 2024.1 post-route timing passed:

| Metric | Value |
|---|---:|
| Setup WNS | +0.445 ns |
| Hold WHS | +0.041 ns |
| Accelerator LUT | 3,245 |
| Accelerator FF | 1,998 |
| Accelerator BRAM | 8.5 tiles |
| Accelerator DSP | 0 |
| Whole-system LUT | 6,105 |
| Whole-system FF | 5,831 |
| Whole-system BRAM | 10.5 tiles |

The implementation is available at [pynq_deployment/overlay/hdc_bruxism.bit](pynq_deployment/overlay/hdc_bruxism.bit) and [pynq_deployment/overlay/hdc_bruxism.hwh](pynq_deployment/overlay/hdc_bruxism.hwh). It has not been loaded onto physical hardware.

---

## Dataset and Signal Processing

### Proxy Supervised Dataset

All accuracy and adaptation experiments use HDC-EMG:

- 5 subjects;
- 4 forearm EMG channels;
- 500 Hz in the publication, not encoded in the `.mat` file;
- already rectified and smoothed;
- 81–85 segments per subject;
- 4-frame windows (400 ms) with a 100 ms hop;
- 11,520 label-pure 400 ms windows.

The signals are voluntary forearm gestures recorded while awake. They are a proxy for the algorithms and hardware contract, not sleep-bruxism recordings.

### CAP Sleep Database

Six CAP records were downloaded and checksum-verified:

| Record | Group label | EMG sampling | Native signal duration |
|---|---|---:|---:|
| brux1 | bruxism patient | 512 Hz | 3.98 h recorded; header declares 8.98 h |
| brux2 | bruxism patient | 256 Hz | 8.70 h |
| n1 | control | 256 Hz | 9.62 h |
| n2 | control | 512 Hz | 12.25 h |
| n3 | control | 512 Hz | 9.18 h |
| n5 | control | 512 Hz | 8.73 h |

The native EMG channel is **chin/submental `EMG1-EMG2`**, not masseter EMG. The EDF annotations contain sleep stages and CAP events, but no bruxism event labels. CAP data is therefore limited to preprocessing and burst-candidate demonstrations.

### Processing

The supervised pipeline uses 100 ms frames and four consecutive frames per 400 ms window. Each channel contributes MAV and waveform length, yielding eight features. Quantisation uses 1st/99th-percentile bounds fitted to training subjects only.

CAP processing preserves native channel rates and uses the EDF header's acquisition filtering: 10–100 Hz and a 50 Hz notch. No software notch is applied. The repository's burst detector is deliberately rule-based and can over-trigger on swallowing, arousals, movement and ECG contamination.

### Missing BruxSense Dataset

No BruxSense or equivalent labelled masseter dataset is present. Required information for future validation includes:

- masseter channel montage and sampling acquisition details;
- subject/night counts and inclusion criteria;
- event-level phasic/tonic/mixed annotations;
- scoring methodology and inter-scorer agreement;
- audio/video or clinical confirmation where available;
- subject-wise and night-wise train/test partitions.

Raw and private data are excluded through [`.gitignore`](.gitignore).

---

## On-Device Learning

### Initialisation

1. Generate item memory in the LFSR.
2. Load factory accumulators through AXI-Lite memory-restore commands.
3. The FPGA derives binary prototypes from accumulator sign.
4. Send labelled or unlabelled windows through AXI4-Stream.

### Incremental Update

For an enabled labelled window, the accelerator first performs prediction, then applies the accumulate or error-driven rule. The prediction remains the pre-update result.

The update state is:

- one C×D×ACC_W accumulator RAM;
- 32 kbit for D=2000, C=2 and ACC_W=8;
- 150 cycles per updated class;
- maximum two passes at the default D=2000 configuration.

The host can read/write accumulators, reset the model, re-seed item memory and save/restore accumulators. The host never writes a prototype directly.

### Difference Between Hardware and Software Retraining

| Operation | Software retraining | FPGA on-device update |
|---|---|---|
| HDC inference | Python reference | RTL accelerator |
| Factory model | NumPy/PC | Accumulator export into AXI-Lite memory |
| Per-sample update | `HDCModel.step_hv` | Saturating accumulator datapath in PL |
| Prototype update | Re-derived from accumulator | Re-derived in PL |
| Conventional baselines | scikit-learn LDA/MLP | Not implemented in FPGA |

On-device learning has been verified in RTL and routed-netlist simulation. It has not been executed on PYNQ-Z2 hardware.

---

## Baseline Classifiers

The experimental baselines are:

| Classifier | Role | Status |
|---|---|---|
| HDC | Hypervector encoding and FPGA-compatible classifier | Implemented |
| LDA | Linear discriminant baseline; shrinkage fit | Implemented |
| MLP | 32-unit ReLU hidden layer | Implemented |

All supervised baselines were run on HDC-EMG proxy data. The repository does not claim that these results generalise to bruxism.

### Binary-Task Personalisation

Balanced accuracy, D=2000, five held-out subjects:

| Method | k=5 | k=10 | k=20 | k=50 |
|---|---:|---:|---:|---:|
| HDC factory | 0.741 | 0.741 | 0.741 | 0.741 |
| HDC on-device, error-driven | **0.922** | **0.949** | **0.974** | **0.985** |
| HDC on-device, accumulate | 0.887 | 0.885 | 0.882 | 0.882 |
| LDA on k examples | 0.941 | 0.957 | 0.966 | 0.974 |
| MLP on k examples | 0.918 | 0.936 | 0.974 | 0.984 |

The on-device HDC implementation is comparable to, not demonstrably more accurate than, small LDA/MLP fits on the same examples. Its contribution is the in-accelerator update path, not a measured accuracy advantage.

---

## Performance Evaluation

### Accuracy Versus HDC Dimension

Balanced accuracy, mean over five subjects:

| D | Target factory | Target adapted k=20 | Gesture factory | Gesture adapted k=20 |
|---:|---:|---:|---:|---:|
| 1000 | 0.748 | 0.976 | 0.353 | 0.946 |
| 2000 | 0.742 | 0.975 | 0.371 | 0.950 |
| 4000 | 0.739 | 0.977 | 0.391 | 0.959 |
| 6000 | 0.738 | 0.979 | 0.361 | 0.959 |
| 8000 | 0.737 | 0.980 | 0.364 | 0.961 |
| 10000 | 0.738 | 0.980 | 0.372 | 0.955 |

Accuracy is flat across dimensions on this proxy. Differences do not justify a universal dimension claim for masseter EMG.

### Baseline Metrics

| Model | Sensitivity | Specificity | Accuracy | Precision | F1 | Balanced accuracy |
|---|---:|---:|---:|---:|---:|---:|
| HDC factory | 0.804 | 0.678 | 0.691 | 0.189 | 0.306 | 0.741 |
| HDC personalised k=20 | 0.998 | 0.940 | 0.945 | 0.741 | 0.819 | 0.969 |
| HDC subject-specific | 1.000 | 0.789 | 0.806 | 0.455 | 0.576 | 0.894 |
| LDA factory | 0.017 | 0.876 | 0.800 | 0.030 | 0.022 | 0.447 |
| LDA personalised k=20 | 0.427 | 0.895 | 0.850 | 0.291 | 0.345 | 0.661 |
| LDA subject-specific | 0.985 | 0.978 | 0.978 | 0.846 | 0.902 | 0.981 |
| MLP factory | 0.149 | 0.882 | 0.819 | 0.136 | 0.142 | 0.515 |
| MLP personalised k=20 | 0.676 | 0.935 | 0.911 | 0.528 | 0.570 | 0.806 |
| MLP subject-specific | 0.912 | 0.985 | 0.978 | 0.863 | 0.874 | 0.948 |

### Latency and Resource Utilisation

| D | Inference cycles | Inference latency at 100 MHz | Cycles worst learning | RAM state |
|---:|---:|---:|---:|---:|
| 1000 | 955 | 9.55 µs | 1105 | 28 kbit |
| 2000 | 1905 | 19.05 µs | 2205 | 56 kbit |
| 4000 | 3805 | 38.05 µs | 4405 | 112 kbit |
| 6000 | 5705 | 57.05 µs | 6605 | 168 kbit |
| 8000 | 7605 | 76.05 µs | 8805 | 224 kbit |
| 10000 | 9505 | 95.05 µs | 11005 | 280 kbit |

These are validated RTL cycle counts multiplied by 10 ns. They are not board-measured end-to-end latencies.

Power and energy have not been measured. Vivado reports a 1.468 W total on-chip vectorless estimate, approximately 0.05 W for the accelerator. No energy-per-window claim is made.

### Bit-Flip Robustness

Balanced accuracy at injected bit-error rates:

| Model/task | 0% | 1% | 2% | 5% | 10% |
|---|---:|---:|---:|---:|---:|
| HDC target D=2000 | 0.894 | 0.896 | 0.896 | 0.905 | 0.908 |
| HDC target D=10000 | 0.880 | 0.880 | 0.881 | 0.881 | 0.880 |
| HDC gesture D=1000 | 0.953 | 0.950 | 0.948 | 0.934 | 0.904 |
| HDC gesture D=2000 | 0.946 | 0.945 | 0.943 | 0.938 | 0.919 |
| HDC gesture D=10000 | 0.952 | 0.953 | 0.952 | 0.950 | 0.947 |
| LDA target | 0.981 | 0.959 | 0.943 | 0.855 | 0.823 |
| MLP target | 0.992 | 0.988 | 0.978 | 0.948 | 0.895 |

The HDC gesture model loses less than 0.01 balanced accuracy at 2% prototype/query flips. Larger dimensions improve robustness on this proxy, but different fault models and no RTL fault injection limit direct generalisation.

### Unmeasured Metrics

The following have **not yet been measured**:

- sensitivity/specificity for clinical sleep bruxism;
- true/false episodes per hour;
- real PYNQ-Z2 end-to-end latency;
- board DMA throughput;
- measured dynamic/static power;
- energy per inference;
- live electrode-to-FPGA acquisition rate.

---

## Figures and Visualisation

### Personalisation Results

![Personalisation binary task](figures/E3_personalisation_target.png)

**Figure:** HDC personalisation on the binary proxy task for 5, 10, 20 and 50 labelled examples per class.

![Personalisation 5-class task](figures/E3_personalisation_gesture.png)

**Figure:** HDC personalisation on the 5-class forearm-gesture proxy task.

### Dimension and Baselines

![Dimension sweep target](figures/E1_dimension_sweep_target.png)

**Figure:** Binary proxy accuracy across hypervector dimensions.

![Baseline comparison](figures/E5_baseline_comparison.png)

**Figure:** HDC, LDA and MLP proxy comparison.

### Fault Robustness and Hardware

![Bit-flip robustness](figures/E4_bitflip_robustness_gesture.png)

**Figure:** 5-class gesture proxy robustness under synthetic bit flips.

![Latency and resource analysis](figures/E6_latency.png)

**Figure:** Cycle-count and Vivado-based hardware analysis.

Additional CAP signal-processing figures are in [figures/](figures/), including `SP_brux1_*`, `SP_brux2_*`, `SP_n1_*`, `SP_n2_*`, `SP_n3_*` and `SP_n5_*`.

---

## Repository Structure

```text
P34_SLEEP_BRUXISM_HDC/
├── README.md
├── START_HERE.md
├── PROJECT_STATUS.md
├── FINAL_PROJECT_STATUS.md
├── DATASET_INVENTORY.md
├── RESEARCH_SCOPE.md
├── FINAL_RESULTS_AND_LIMITATIONS.md
├── PYNQ_DEPLOYMENT_GUIDE.md
├── src/p34hdc/
│   ├── acquisition/
│   ├── preprocessing/
│   ├── features/
│   ├── hdc/
│   ├── learning/
│   ├── classification/
│   └── evaluation/
├── rtl/
│   ├── src/                  # 3 synthesizable Verilog modules
│   ├── testbench/            # RTL testbench and lint runner
│   ├── constraints/
│   └── vivado/               # Vivado and PYNQ-Z2 block-design scripts
├── pynq_deployment/
│   ├── overlay/              # D=2000 bitstream and HWH handoff
│   ├── drivers/
│   ├── python/p34hdc/
│   ├── notebooks/
│   ├── data/
│   └── rtl/
├── experiments/
│   ├── dimension_sweep/
│   ├── adaptation/
│   ├── robustness/
│   ├── baselines/
│   └── hardware_benchmarks/
├── datasets/
│   ├── download_scripts/
│   ├── metadata/
│   ├── raw/                  # ignored by Git
│   ├── processed/            # ignored by Git
│   └── splits/
├── tests/
├── scripts/
├── results/
├── figures/
├── docs/
├── environment/
└── build/                    # generated simulation/build artefacts
```

---

## Installation and Execution

### Laptop Prerequisites

- Python 3.9 or newer; Python 3.10.11 was used for development.
- NumPy, SciPy, scikit-learn, Matplotlib and MNE.
- Optional Icarus Verilog 12, Verilator 5.020 and Yosys 0.33 for RTL checks.
- Vivado 2024.1 only for overlay reconstruction.

### Python Environment

From the project root:

```bash
python -m pip install -r environment/requirements.txt
python scripts/check_environment.py
```

Windows PowerShell setup:

```powershell
.\environment\install.ps1
```

Linux/WSL setup:

```bash
bash environment/install.sh
```

### HDC-EMG Dataset

The upstream HDC-EMG repository is already included in a complete workspace checkout:

```bash
git clone https://github.com/abbas-rahimi/HDC-EMG upstream/HDC-EMG
```

### Optional CAP Download

```bash
python datasets/download_scripts/download_capslpdb.py
```

### Quick and Full Experiments

```bash
python scripts/run_all.py --quick
python scripts/run_all.py
```

Run individual stages:

```bash
python scripts/run_all.py --only e1
python scripts/run_all.py --only e2
python scripts/run_all.py --only e3
python scripts/run_all.py --only e4
python scripts/run_all.py --only e5
python scripts/run_all.py --only e6
```

### Tests

```bash
python -m pytest tests -q
python -m pytest tests/test_rtl_equivalence.py -q
python -m pytest tests/test_notebooks_and_package.py tests/test_overlay.py -q
```

### RTL Simulation and Lint

```bash
python -m pytest tests/test_rtl_equivalence.py -q
bash rtl/testbench/run_lint.sh
```

The lint script is intended for WSL/Linux.

### Vivado Overlay

Build from the project root:

```bash
cd rtl/vivado
vivado -mode batch -source build.tcl
cd ../..
python scripts/verify_overlay.py
python scripts/run_postimpl_sim.py
```

The supplied D=2000 bitstream is already present in [pynq_deployment/overlay/](pynq_deployment/overlay/). Other dimensions can be requested with `-tclargs D <n>`, but only D=2000 has been implemented and timing-verified.

### PYNQ-Z2 Emulator

```python
import sys

sys.path[:0] = ["src", "pynq_deployment/drivers"]

from hdc_bruxism import HdcBruxism
from p34hdc.hdc.core import HDCConfig

hdc = HdcBruxism.emulated(HDCConfig(D=2000, n_feat=8, n_frames=4, n_class=2))
hdc.self_test()
```

### Physical PYNQ-Z2

1. Install PYNQ image v2.7 or v3.0.1 on the PYNQ-Z2 SD card.
2. Copy `pynq_deployment/` to `/home/xilinx/jupyter_notebooks/`.
3. Run `01_hardware_self_test.ipynb`.
4. Run `02_model_init_and_inference.ipynb`.
5. Run `03_on_device_personalisation.ipynb`.
6. Run `04_benchmark.ipynb`.

Follow [PYNQ_DEPLOYMENT_GUIDE.md](PYNQ_DEPLOYMENT_GUIDE.md) and [pynq_deployment/START_HERE_PYNQ.md](pynq_deployment/START_HERE_PYNQ.md). No board or DMA validation has been completed.

---

## Research Contribution

The defensible engineering contribution is a complete word-serial, block-RAM HDC accelerator for Zynq-7020 that:

- keeps logic area nearly independent of D;
- performs encoding, similarity and learning in programmable logic;
- provides signed saturating accumulator updates;
- exports a bit-exact software twin for simulation and PYNQ notebook workflows;
- separates raw accumulator state from host-readable binary prototypes;
- includes a reproducible proxy-evaluation protocol for dimension sweep, adaptation and fault robustness.

The repository does not establish sleep-bruxism detection accuracy or clinical novelty. A HDC implementation for EMG and FPGA-side HDC learning both have prior work.

---

## Limitations and Future Work

### Completed Scope

- HDC reference implementation.
- RTL accelerator and AXI interface.
- FPGA-side update in simulation.
- Vivado synthesis and D=2000 post-route implementation.
- PYNQ package and emulator notebooks.
- Proxy datasets and reproducible experiments.

### Open Work

- Acquire a labelled masseter dataset with event-level annotations.
- Use subject-wise and night-wise splits.
- Re-select quantisation and HDC hyperparameters on development subjects only.
- Implement a live acquisition front-end.
- Validate the overlay, DMA and Python board back-end on PYNQ-Z2.
- Measure latency and energy end-to-end.
- Add SDF and full block-design timing simulation.
- Implement timing-checked bitstreams for other dimensions.
- Perform a systematic clinical prior-art and novelty review.
- Obtain permission/licensing for derivative use of the upstream 1024-HDC sources.

---

## References

1. F. Lobbezoo, J. Ahlberg, A. G. Glaros, T. Kato, K. Koyano, G. J. Lavigne, R. de Leeuw, D. Manfredini, P. Svensson, and E. Winocur, "International consensus on the assessment of bruxism: Report of a work in progress," *J. Oral Rehabil.*, vol. 45, no. 11, pp. 837–844, 2018.

2. G. J. Lavigne, S. Rompré, and J. Y. Montplaisir, "Sleep bruxism: Validity of clinical research diagnostic criteria in a controlled polysomnographic study," *J. Dent. Res.*, vol. 75, no. 1, pp. 546–552, 1996.

3. A. Rahimi, S. Benatti, P. Kanerva, L. Benini, and J. M. Rabaey, "Hyperdimensional Biosignal Processing: A Case Study for EMG-based Hand Gesture Recognition," *IEEE ICRC*, 2016.

4. S. Benatti, F. Montagna, V. Kartsch, A. Rahimi, D. Rossi, and L. Benini, "Online Learning and Classification of EMG-based Gestures for Wearable Low-Power Devices," *IEEE Trans. Biomed. Circuits Syst.*, vol. 13, no. 6, Dec. 2019.

5. P. Kanerva, "Hyperdimensional computing: An introduction to computing in distributed representation with high-dimensional random vectors," *Cogn. Comput.*, vol. 1, no. 2, pp. 139–159, 2009.

6. A. Rahimi, S. Benatti, P. Kanerva, L. Benini, and J. M. Rabaey, "Hyperdimensional Biosignal Processing: A Case Study for EMG-based Hand Gesture Recognition," *IEEE ICRC*, 2016.

7. C.-Y. Chang et al., "Recent Progress and Development of Hyperdimensional Computing for Edge Intelligence," *IEEE J. Emerg. Sel. Topics Circuits Syst.*, 2023.

The repository's project-specific reports and novelty assessment are authoritative for this implementation:

- [docs/RESULTS_AND_LIMITATIONS.md](docs/RESULTS_AND_LIMITATIONS.md)
- [docs/NOVELTY_ASSESSMENT.md](docs/NOVELTY_ASSESSMENT.md)
- [RESEARCH_SCOPE.md](RESEARCH_SCOPE.md)
- [REPOSITORY_INVENTORY.md](REPOSITORY_INVENTORY.md)
- [LICENSES_AND_ATTRIBUTION.md](LICENSES_AND_ATTRIBUTION.md)
