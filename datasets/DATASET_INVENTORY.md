# Dataset inventory

Facts below were read from the files (`python scripts/inspect_datasets.py` →
`datasets/metadata/*.json`). Raw data is never modified and never committed.

## A. BruxSense laboratory dataset — NOT AVAILABLE

Searched: the workspace contained only `1024-HDC-main.zip`. `datasets/raw/bruxsense/` is empty.
Nothing was simulated or substituted under this name.

**Required from the laboratory before any bruxism claim:**

| Item | Needed |
|---|---|
| Access | data-use agreement, ethics approval, permission to publish derived results |
| Channels | confirmation that EMG is from the masseter (left/right?), reference montage |
| Subjects / nights | counts, patient vs control, inclusion criteria |
| Sampling | frequency, ADC resolution, amplifier band-pass and notch |
| Duration | per recording |
| Labels | **event-level** bruxism annotations with onset/offset; phasic/tonic/mixed; scoring rules (e.g. AASM/Lavigne), audio-video confirmation, number of scorers, agreement |
| Format | EDF/BDF/CSV/MAT, annotation file format, time base |
| Quality | missing segments, artefact marks, electrode-off periods |

Drop the files in `datasets/raw/bruxsense/`, add a reader (`src/p34hdc/acquisition/loaders.py`), then follow
`docs/EXPERIMENT_METHODOLOGY.md` ("What to rerun").

## B. CAP Sleep Database v1.0.0 (PhysioNet, ODC-By 1.0)

Download: `python datasets/download_scripts/download_capslpdb.py` (resumable, SHA-256 verified against
PhysioNet's `SHA256SUMS.txt`; provenance in `datasets/metadata/capslpdb_provenance.json`).

| Record | Group | Channels | EMG channel (native rate, acquisition filter) | Signal present | Scoring rows | Status |
|---|---|---|---|---|---|---|
| brux1 | bruxism patient | 18 | `EMG1-EMG2` 512 Hz, HP 10 / LP 100 Hz, notch 50 | **3.98 h; header declares 8.98 h (file truncated as distributed, checksum matches)** | 1418 (22:18–06:53; EDF starts 21:54:57) | verified |
| brux2 | bruxism patient | 18 | `EMG1-EMG2` 256 Hz, same filter | 8.70 h | 1511 | verified |
| n1 | control | 21 | `EMG1-EMG2` 256 Hz, same filter | 9.62 h | 1677 | verified |
| n2 | control | 15 | `EMG1-EMG2` 512 Hz, same filter | 12.25 h | 1351 | verified |
| n3 | control | 23 | `EMG1-EMG2` 512 Hz, same filter | 9.18 h | 1354 | verified |
| n5 | control | 23 | `EMG1-EMG2` 512 Hz, same filter | 8.73 h | 1553 | verified |

Other EMG-type channels: `DX1-DX2`, `SX1-SX2` (128 Hz, leg EMG) — not used.

**Scientific constraints (enforced in code and reports):**
* `EMG1-EMG2` is **chin/submental** EMG. There is no masseter channel.
* The `.txt` files contain sleep stages (W, S1–S4, REM, MT) and CAP A-phase events only.
  **There are no bruxism event labels**, and none are derived from sleep stages.
* The database has only two bruxism patients: no generalisation claim is possible.
* Mixed sampling rates: generic EDF readers resample to the highest rate. `read_edf_channels` reads each
  channel natively (validated against MNE on a same-rate file: max difference 1e-13 µV).

Valid uses here: filter/envelope/segmentation demonstrations, unsupervised burst-candidate statistics,
feature distributions. Invalid: sensitivity/specificity of bruxism detection, training a bruxism classifier.

## C. HDC-EMG (Rahimi et al. 2016, GPLv3) — proxy for all supervised experiments

`upstream/HDC-EMG/dataset.mat` (19.6 MB, cloned with the repository).

| Subject | Samples | Segments | Samples per label 1..5 |
|---|---|---|---|
| S1 | 148,831 | 81 | 91,018 / 13,897 / 13,940 / 15,878 / 14,098 |
| S2 | 139,135 | 81 | 72,579 / 16,777 / 16,239 / 17,160 / 16,380 |
| S3 | 137,573 | 81 | 84,759 / 12,459 / 13,145 / 14,133 / 13,077 |
| S4 | 134,335 | 85 | 79,029 / 13,912 / 13,780 / 13,835 / 13,779 |
| S5 | 98,130 | 85 | 62,473 / 6,847 / 9,024 / 9,909 / 9,877 |

* 4 forearm channels; 500 Hz is taken from the publication (the file stores no rate).
* Label 1 = rest (lowest mean amplitude in every subject, alternates with gestures). The identity of
  gestures 2–5 is not stored in the file.
* Signals are already rectified and smoothed (non-negative, > 95 % of power below 1 Hz): raw-EMG features do
  not apply.
* No missing values.
* **Forearm, awake, voluntary gestures: not sleep-bruxism data.**

## D. Auxiliary datasets — investigated, not downloaded

| Dataset | Finding | Decision |
|---|---|---|
| Sleep-EDF Expanded (PhysioNet) | General sleep PSG with submental EMG; no masseter, no bruxism labels | Adds nothing beyond CAP; skipped |
| NEMAR nm000111 | Is ISRUC-Sleep: general sleep PSG, chin EMG, sleep-stage labels | Same; skipped |

## Mixing rules followed
Datasets are never pooled. HDC-EMG is the only source of labels; CAP is used only for unlabelled
demonstrations with its own preprocessing preset.
