# Datasets

Full facts, limitations and the BruxSense requirements list: [../DATASET_INVENTORY.md](../DATASET_INVENTORY.md)
(a copy is kept here as `DATASET_INVENTORY.md`).

| Folder | Contents | Committed? |
|---|---|---|
| `download_scripts/` | `download_capslpdb.py` (resumable, SHA-256 verified) | yes |
| `metadata/` | provenance, official checksums, inspection JSON written by `scripts/inspect_datasets.py` | yes |
| `splits/` | exact subject/trial split manifests used by the experiments | yes |
| `raw/` | downloaded files, unchanged (`capslpdb/`, `bruxsense/`) | **never** |
| `processed/` | reserved for derived arrays; experiments recompute features in memory (seconds), so it is empty | never |

## Acquisition
* CAP Sleep: `python datasets/download_scripts/download_capslpdb.py [--records brux1 brux2 n1 ...]`
  then `--verify-only` to re-check checksums.
* HDC-EMG: `git clone https://github.com/abbas-rahimi/HDC-EMG upstream/HDC-EMG` (dataset.mat is inside).
* BruxSense: private. Place files in `raw/bruxsense/`; `scripts/check_environment.py` reports its presence.

## Rules
Raw data is read-only. Datasets are never pooled. Splits are by subject and by trial, never by random window.
CAP sleep-stage annotations are never used as bruxism labels.
