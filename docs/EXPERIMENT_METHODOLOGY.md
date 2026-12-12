# Experiment methodology

## Data and windows
* Dataset: HDC-EMG (5 subjects, 4 channels, 500 Hz per the publication, envelope signals).
* Frame 50 samples (100 ms); features per channel: MAV and waveform length → F = 8.
* Window = T = 4 consecutive frames (400 ms), hop 1 frame (100 ms) → N = 32 terms.
* Only label-pure windows inside one contiguous label segment ("trial") are kept, so windows from different
  trials never share samples.
* Quantisation: 16 levels between the 1st and 99th percentile of `log1p(feature)`, fitted on the
  **training subjects only** of each fold.

## Splits (no window-level random splitting anywhere)
* **Leave-one-subject-out.** Factory model and quantiser come from four subjects; the fifth is the "new user".
* **Within the new user**, trials are split chronologically per class: the earliest half of the trials is the
  adaptation pool, the later half is the test set. The manifest with segment ids is written to
  `datasets/splits/hdc_emg_loso_trial_split.json` and a unit test asserts zero segment overlap.

## Models
* **Factory HDC:** one accumulate pass per class on the PC (class-size normalised), scaled so the largest
  magnitude is `init_mag = 16`, rounded to the 8-bit device accumulators.
* **On-device adaptation:** the bit-exact FPGA rule (`HDCModel.step_hv`), error-driven, shift 2,
  margin 2 % of D, the k·C examples replayed 3 times, classes interleaved.
* **Baselines:** LDA (Ledoit-Wolf shrinkage) and an MLP with one hidden layer of 32 ReLU units, both on the
  standardised 32 un-quantised features.

## Experiments → scripts → outputs
| ID | Script | Output |
|---|---|---|
| E1 | `experiments/dimension_sweep/run.py` | `results/E1_dimension_sweep.json`, `figures/E1_*` |
| E2 | `experiments/hardware_benchmarks/run_sw_vs_rtl.py` | `results/E2_sw_vs_rtl.json` |
| E3 | `experiments/adaptation/run.py` | `results/E3_personalisation.json`, `figures/E3_*` |
| E4 | `experiments/robustness/run.py` | `results/E4_bitflip_robustness.json`, `figures/E4_*` |
| E5 | `experiments/baselines/run.py` | `results/E5_baseline_comparison.json`, `figures/E5_*` |
| E6 | `experiments/hardware_benchmarks/run_hw_analysis.py` | `results/E6_hardware_analysis.json`, `figures/E6_*` |

All randomness is seeded; rerunning reproduces the JSON files except wall-clock timings.

## Statistics
* Per-subject score first (averaged over seeds/draws), then mean and 95 % Student-t interval over subjects.
* Paired comparisons: Wilcoxon signed-rank and paired t-test over the 5 subjects. Minimum Wilcoxon p = 0.0625.
* False alarms per hour: runs of consecutive false-positive windows within a non-event segment count once;
  denominator = hours of non-event test signal.

## Known methodological weaknesses
See `RESULTS_AND_LIMITATIONS.md` §9 — in particular: hyper-parameters were frozen after a development run on
the same five subjects, and the dataset is a proxy.

## What to rerun when real masseter data arrives
1. Add a reader in `src/p34hdc/acquisition/loaders.py` and place files under `datasets/raw/bruxsense/`.
2. Use `PRESET_MASSETER` preprocessing and `RAW_FEATURES`; choose F·T to match the bitstream parameters.
3. Split by subject and by night; never by window.
4. Re-select hyper-parameters on development subjects only, then run E1–E5 unchanged.
