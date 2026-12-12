# Results and limitations (technical report)

Every number below was produced by a script in this repository and is stored in `results/*.json`.
Nothing here is a clinical result, and nothing here was measured on an FPGA board. Vivado implementation
results (bitstream, timing, utilisation) are in `VIVADO_BUILD_REPORT.md`.

## 0. What the evidence is, and is not

| Claim type | Status |
|---|---|
| Bit-exact agreement of RTL and software | **Verified** in RTL simulation (Icarus Verilog) and on the post-implementation netlist (Vivado xsim) |
| On-device learning implemented in programmable logic | **Verified** in RTL simulation; not yet on silicon |
| Accuracy / personalisation / robustness numbers | Measured on a **proxy** dataset (forearm gestures, 5 subjects) |
| Sleep-bruxism detection performance | **Not evaluated**: no labelled masseter bruxism data was available |
| Resource usage, timing closure, bitstream | **Vivado 2024.1 post-route results for D = 2000**; Yosys estimates for the other dimensions |
| Power / energy | **Not measured.** Vivado vectorless estimate only |

## 1. Data

* **BruxSense (intended primary dataset):** not present in the workspace. Not simulated. See `DATASET_INVENTORY.md`.
* **CAP Sleep Database:** brux1, brux2 and controls n1, n2, n3, n5 downloaded and checksum-verified. Chin EMG only, no
  bruxism event labels → used for signal-processing demonstrations only.
* **HDC-EMG (Rahimi et al.):** 5 subjects, 4 forearm channels, labels rest + 4 gestures. Used for all
  supervised experiments as a proxy. 11,520 label-pure windows of 400 ms (100 ms hop).

Proxy tasks: **target** (binary: gesture label 2 vs rest + other gestures; the deployment configuration,
C = 2) and **gesture** (5 classes). Headline metric: balanced accuracy; mean and 95 % Student-t interval over
the 5 held-out subjects (leave-one-subject-out). With n = 5 the intervals are wide and the smallest attainable
two-sided Wilcoxon p-value is 0.0625.

## 2. E2 — software vs FPGA design (RTL simulation)

The RTL executed the whole personalisation flow: factory model restored through AXI-Lite, inference,
labelled windows streamed with learning enabled, inference again, full model read-back.

| D | Subject | Test windows | Update passes in RTL | Prototype bits changed | Bal. acc. before → after | Cycles / window | Bit-exact |
|---|---|---|---|---|---|---|---|
| 2000 | S1 | 200 | 5 | 236 | 0.835 → 0.935 | 1905 | yes |
| 2000 | S3 | 200 | 11 | 441 | 0.365 → 1.000 | 1905 | yes |
| 1000 | S4 | 100 | 20 | 201 | 0.870 → 0.940 | 955 | yes |
| 10000 | S3 | 60 | 6 | 2204 | 0.383 → 0.983 | 9505 | yes |

"Bit-exact" = every result beat, every register read (604–6004 per case, including the complete accumulator
and prototype memories after adaptation) and every prediction identical to the software reference.
Together with the 11-configuration equivalence suite, this is the evidence that the classifier update runs
in the hardware design and matches the specification. (These small balanced subsets are for equivalence, not
for accuracy estimation.)

## 3. E1 — hypervector dimension sweep (3 item-memory seeds)

Balanced accuracy, mean [95 % CI]:

| D | target: factory | target: adapted (k=20) | gesture: factory | gesture: adapted (k=20) |
|---|---|---|---|---|
| 1000 | 0.748 [0.46, 1.00] | 0.976 [0.92, 1.00] | 0.353 [0.19, 0.52] | 0.946 [0.91, 0.98] |
| 2000 | 0.742 [0.46, 1.00] | 0.975 [0.91, 1.00] | 0.371 [0.16, 0.58] | 0.950 [0.89, 1.00] |
| 4000 | 0.739 [0.47, 1.00] | 0.977 [0.92, 1.00] | 0.391 [0.12, 0.66] | 0.959 [0.91, 1.00] |
| 6000 | 0.738 [0.46, 1.00] | 0.979 [0.93, 1.00] | 0.361 [0.15, 0.58] | 0.959 [0.90, 1.00] |
| 8000 | 0.737 [0.46, 1.00] | 0.980 [0.94, 1.00] | 0.364 [0.13, 0.60] | 0.961 [0.91, 1.00] |
| 10000 | 0.738 [0.46, 1.00] | 0.980 [0.93, 1.00] | 0.372 [0.13, 0.61] | 0.955 [0.90, 1.00] |

(upper bounds clipped at 1.0). **Finding:** on this data accuracy is flat in D; differences between
dimensions (≤ 0.015) are comparable to the seed-to-seed standard deviation (0.002–0.015) and far inside the
subject-level intervals. With only 32 terms of 16 levels per window the encoding saturates early, so
D = 1000–2000 is sufficient here. This says nothing about the dimension needed for real masseter data.

## 4. E3 — personalisation with k labelled examples per class (D = 2000, 10 random draws)

**Task "target" (binary), balanced accuracy:**

| Method | k=5 | k=10 | k=20 | k=50 |
|---|---|---|---|---|
| Factory model, no adaptation | 0.741 | 0.741 | 0.741 | 0.741 |
| **On-device, error-driven (proposed)** | **0.922** | **0.949** | **0.974** | **0.985** |
| On-device, accumulate | 0.887 | 0.885 | 0.882 | 0.882 |
| On-device from scratch (k only) | 0.934 | 0.937 | 0.947 | 0.960 |
| LDA on the k examples (PC) | 0.941 | 0.957 | 0.966 | 0.974 |
| MLP on the k examples (PC) | 0.918 | 0.936 | 0.974 | 0.984 |
| LDA retrained on pooled data (PC) | 0.540 | 0.573 | 0.671 | 0.832 |

Improvement of the proposed method over the factory model: +0.18, +0.21, +0.23, +0.24
(95 % CIs all include 0, e.g. k=20: [−0.06, +0.53]; Wilcoxon p = 0.0625, paired t p = 0.09–0.17).
All five subjects improved, but one subject (S3, factory 0.35) dominates the mean.

**Task "gesture" (5 classes):** factory 0.396 → error-driven 0.930 / 0.949 / 0.951 / 0.958 for
k = 5 / 10 / 20 / 50; improvement +0.53 to +0.56 with CIs excluding 0 (e.g. k=20: [+0.21, +0.90]),
paired t p ≈ 0.01, Wilcoxon p = 0.0625. LDA on k examples: 0.959–0.980.

**Honest reading.**
1. Cross-subject (factory) models are poor on this dataset, for HDC and even more for LDA/MLP, so some form
   of per-user adaptation is necessary.
2. A few labelled examples processed entirely by the FPGA update rule recover high accuracy.
3. On-device HDC adaptation is **not more accurate** than simply fitting a small LDA or MLP to the same
   examples on a PC; they are within each other's intervals, and LDA is slightly better on the 5-class task.
   The value of the proposed method is *where* the learning happens (in the accelerator, in ~1 µs per
   update, with no retraining toolchain), not an accuracy advantage.
4. Training from scratch on the device is nearly as good as adapting the factory model at small k and
   worse at k ≥ 20 on the binary task; the factory model is therefore of modest benefit on this proxy.
5. For subject S5 only 46 examples of the event class exist in the adaptation pool, so "k = 50" is 46 there.

## 5. E5 — baseline comparison (task "target", D = 2000)

| Model | Sens. | Spec. | Acc. | Prec. | F1 | Bal. acc. |
|---|---|---|---|---|---|---|
| HDC factory | 0.804 | 0.678 | 0.691 | 0.189 | 0.306 | 0.741 |
| HDC personalised on-device (k=20) | 0.998 | 0.940 | 0.945 | 0.741 | 0.819 | 0.969 |
| HDC subject-specific (on-device, full pool) | 1.000 | 0.789 | 0.806 | 0.455 | 0.576 | 0.894 |
| LDA factory | 0.017 | 0.876 | 0.800 | 0.030 | 0.022 | 0.447 |
| LDA personalised (PC pooled retrain, k=20) | 0.427 | 0.895 | 0.850 | 0.291 | 0.345 | 0.661 |
| LDA subject-specific | 0.985 | 0.978 | 0.978 | 0.846 | 0.902 | 0.981 |
| MLP factory | 0.149 | 0.882 | 0.819 | 0.136 | 0.142 | 0.515 |
| MLP personalised (PC pooled retrain, k=20) | 0.676 | 0.935 | 0.911 | 0.528 | 0.570 | 0.806 |
| MLP subject-specific | 0.912 | 0.985 | 0.978 | 0.863 | 0.874 | 0.948 |
| FPGA HDC (all three regimes) | = software HDC rows (bit-exact RTL) | | | | | |

Recall equals sensitivity. Per-subject values and intervals are in `results/E5_baseline_comparison.json`.

* The best single row is **subject-specific LDA** (0.981). Plain accumulate-only HDC trained on the whole
  adaptation pool (0.894) is clearly worse: it over-predicts the event class (specificity 0.79).
  Error-driven on-device adaptation with only 20 examples per class (0.969) is the best HDC variant.
* **False alarms per hour** on this proxy are meaningless as clinical figures: the "non-event" class is
  dominated by other deliberate gestures every few seconds, giving 150–1300 event-level false alarms per
  hour for every model (HDC personalised 572/h, LDA subject-specific 158/h). The metric and its code path
  are in place for real overnight data; the proxy values must not be quoted.
* Model size: HDC 4,000 prototype bits (+32,000 accumulator bits for learning); LDA 33 parameters;
  MLP 1,089 parameters. HDC is not the smallest model.
* Software timing (laptop, batched NumPy/scikit-learn, measured while other jobs were running):
  HDC ≈ 350 µs/window, LDA ≈ 2.5 µs, MLP ≈ 3.5 µs. In software, HDC is two orders of magnitude slower than
  the baselines — which is the motivation for hardware, where the same operation takes 1,904 clock cycles.

## 6. E4 — bit-error robustness (subject-specific models, 20 trials per rate)

Balanced accuracy at bit-error rates 0 % → 10 %:

| Model | 0 % | 1 % | 2 % | 5 % | 10 % |
|---|---|---|---|---|---|
| target: HDC D=2000 (prototype + query flips) | 0.894 | 0.896 | 0.896 | 0.905 | 0.908 |
| target: HDC D=10000 | 0.880 | 0.880 | 0.881 | 0.881 | 0.880 |
| target: LDA, int8 parameters | 0.981 | 0.959 | 0.943 | 0.855 | 0.823 |
| target: MLP, int8 parameters | 0.992 | 0.988 | 0.978 | 0.948 | 0.895 |
| gesture: HDC D=1000 | 0.953 | 0.950 | 0.948 | 0.934 | 0.904 |
| gesture: HDC D=2000 | 0.946 | 0.945 | 0.943 | 0.938 | 0.919 |
| gesture: HDC D=10000 | 0.952 | 0.953 | 0.952 | 0.950 | 0.947 |
| gesture: LDA, int8 parameters | 0.984 | 0.818 | 0.720 | 0.548 | 0.475 |
| gesture: MLP, int8 parameters | 0.982 | 0.963 | 0.962 | 0.865 | 0.731 |

* HDC degrades by < 0.01 up to 2 % errors at every dimension, and larger D is more robust (5-class, 10 %:
  −0.049 at D = 1000, −0.005 at D = 10000). This is the one place where a large D pays off on this data.
* LDA and MLP start higher but lose accuracy much faster; above ≈ 5 % errors HDC is the most accurate model
  on the 5-class task (LDA falls to 0.48 at 10 %). On the binary task the baselines stay ahead of HDC up to
  2 % (LDA) and 5 % (MLP) because they start from a much higher clean accuracy.
* The slight *increase* for binary HDC at D ≤ 2000 under noise (0.894 → 0.908) is within noise of a biased
  classifier: random flips pull the two distances together and shift the decision threshold of a model that
  over-predicts the event class. It is not a benefit.
* Caveat: the fault models differ (HDC: prototype and query bits; LDA/MLP: 8-bit weights). Accumulator
  faults and item-memory faults were not injected separately, and no fault injection was run in RTL.

## 7. E6 — hardware analysis

**Implemented design (Vivado 2024.1, post-route, D = 2000):** accelerator 3,245 LUT, 1,998 FF, 8 RAMB36 +
1 RAMB18, 0 DSP; whole system (with AXI DMA and interconnects) 6,105 LUT, 5,831 FF, 10.5 BRAM tiles.
Timing met at 100 MHz: setup slack +0.445 ns, hold slack +0.041 ns. Details: `VIVADO_BUILD_REPORT.md`.

| D | Cycles: infer / learn (worst) | Latency at 100 MHz | Windows/s | RAM bits |
|---|---|---|---|---|
| 1000 | 955 / 1105 | 9.55 µs | 104,700 | 28,000 |
| 2000 | 1905 / 2205 | 19.05 µs | 52,500 | 56,000 |
| 4000 | 3805 / 4405 | 38.05 µs | 26,300 | 112,000 |
| 6000 | 5705 / 6605 | 57.05 µs | 17,500 | 168,000 |
| 8000 | 7605 / 8805 | 76.05 µs | 13,100 | 224,000 |
| 10000 | 9505 / 11005 | 95.05 µs | 10,500 | 280,000 |

Yosys estimates for all six dimensions (flat, about 6k LUT; pessimistic by ~2× against Vivado at D = 2000)
are in `results/E6_hardware_analysis.json`.

* **Cycles and RAM bits are exact** (RTL cycle model validated against simulation).
* **Latency = exact cycle count × the 100 MHz clock.** 100 MHz is timing-clean in Vivado for D = 2000 only;
  the other dimensions were not implemented and may need a slower clock. No latency was measured on a board.
* Item-memory generation takes (F+1)·D cycles (0.18 ms at D = 2000) once after reset.
* **Power and energy: not measured.** Vivado's vectorless estimate is 1.47 W total on-chip, about 0.05 W of
  it in the accelerator; this is a tool estimate dominated by the processor, not an energy-per-window result.
  The notebook to measure on the board is prepared (`pynq_deployment/notebooks/04_benchmark.ipynb`).
* Reference only: the Python model takes 0.2–3 ms per window on the laptop CPU (noisy, concurrent load).
  This is not a Cortex-A9 measurement and must not be used as a speed-up claim.

## 8. Signal-processing demonstration on CAP Sleep (no supervised metrics)

Chin EMG `EMG1-EMG2`, hardware pre-filter 10–100 Hz with 50 Hz notch (from the EDF header), so no software
notch was applied (measured mains peak ratio ≤ 3). Rule-based adaptive-threshold burst candidates:

| Record | Group (database label) | EMG fs | Signal hours | Burst candidates / h | Episode candidates (phasic / tonic / mixed) |
|---|---|---|---|---|---|
| brux1 | bruxism patient | 512 Hz | 3.98 (file truncated; header says 8.98) | 474 | 273 / 9 / 11 |
| brux2 | bruxism patient | 256 Hz | 8.70 | 127 | 84 / 44 / 18 |
| n1 | control | 256 Hz | 9.62 | 70 | 45 / 48 / 15 |
| n2 | control | 512 Hz | 12.25 | 149 | 148 / 39 / 32 |
| n3 | control | 512 Hz | 9.18 | 91 | 72 / 43 / 18 |
| n5 | control | 512 Hz | 8.73 | 69 | 41 / 35 / 17 |

These are **not** bruxism events: the channel is submental, there is no masseter, audio or video channel to
confirm anything, and the threshold rule also fires on arousals, swallowing, movement and ECG contamination
(brux1's candidates concentrate in wake/S1/movement epochs). Control n2 shows more candidates per hour
than bruxism patient brux2, which illustrates that the rule is not specific to bruxism. Six recordings
with two patients support no group comparison.
Figures: `figures/SP_*`.

## 9. Limitations (complete list)

1. No bruxism-labelled masseter data: detection performance for the stated application is unknown.
2. Proxy dataset is small (5 subjects), a different muscle group, awake, envelope-only signals, and
   voluntary gestures. Raw-EMG features (ZC, SSC, MNF) are implemented and unit-tested but unused in the
   supervised experiments because the proxy data is pre-smoothed.
3. Hyper-parameters (`init_mag = 16`, shift 2, margin 2 % of D, 3 passes, feature set, window length) were
   chosen in a development run on the same five subjects and then frozen. There is no untouched test
   population; reported numbers are optimistic to an unknown degree.
4. Confidence intervals are over 5 subjects; most binary-task improvements are not statistically significant.
5. The adaptation and test trials come from the same recording session; day-to-day electrode shift, the
   realistic bruxism scenario, is not represented.
6. Labels for adaptation are assumed correct; label noise was not studied.
7. No board run and no power measurement. Only D = 2000 has been implemented in Vivado.
8. The PYNQ back-end of the driver (`PynqBus`) and the notebooks' hardware path have never been executed
   against real hardware. The netlist simulation covers the accelerator only, not the DMA or processor.
9. Feature extraction and quantisation run on the processor, not in the FPGA.
10. Only six CAP records (2 bruxism patients, 4 controls) were processed; the database has 16 controls.
