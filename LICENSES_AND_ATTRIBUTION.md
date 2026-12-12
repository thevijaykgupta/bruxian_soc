# Licences and attribution

This is an engineering summary, not legal advice.

## Our code
Everything outside `upstream/` and `datasets/raw/` was written for this project. No licence has been chosen
yet — decide before publishing (note the dependencies below).

## Third-party code

| Source | Licence | What we did | Obligation |
|---|---|---|---|
| 1024-HDC (harsha240yeager) | none stated; all rights reserved by default | Studied and tested; re-implemented algorithms in a new architecture; no file copied | **Obtain the author's permission or a licence before publishing a derivative**, and cite the repository/paper |
| Tinnitus-n-Sleep | MIT | Independent re-implementation of the thresholding/episode idea | Credit given in `preprocessing/emg.py`; include the MIT notice if any original code is ever copied |
| AXI-HDC-Accelerator | Apache-2.0 | Reference only | None for reference use |
| HDC_hardware (LBNL) | BSD-3-style | Concept only | None; cite |
| HDC-EMG | GPLv3 | Dataset used; no code copied | Do not redistribute `dataset.mat` or derivatives outside GPL terms; cite Rahimi et al. 2016 |
| nano_hamming, FPGA-HDC | none stated | Reference only, nothing copied | None |
| RCEHDC | MIT | Reference only | None; cite |

## Data

| Dataset | Licence | Notes |
|---|---|---|
| CAP Sleep Database (PhysioNet) | ODC Attribution 1.0 | Cite Terzano et al. 2001 and Goldberger et al. 2000. Raw files stay in `datasets/raw/` (git-ignored) |
| HDC-EMG `dataset.mat` | GPLv3 (repository licence) | `pynq_deployment/data/` contains features and models **derived** from it: keep local (git-ignored) |
| BruxSense | private laboratory data | Not present. Requires the lab's data-use agreement and ethics approval |

## Citations to include in any publication
* A. Rahimi, S. Benatti, P. Kanerva, L. Benini, J. M. Rabaey, "Hyperdimensional Biosignal Processing: A Case
  Study for EMG-based Hand Gesture Recognition," IEEE ICRC, 2016.
* M. G. Terzano et al., "Atlas, rules, and recording techniques for the scoring of cyclic alternating pattern
  (CAP) in human sleep," Sleep Medicine 2(6):537–553, 2001.
* A. L. Goldberger et al., "PhysioBank, PhysioToolkit, and PhysioNet," Circulation 101(23):e215–e220, 2000.
* The 1024-HDC repository and its associated manuscript.

## Tools
Icarus Verilog (GPL), Verilator (LGPL/Artistic), Yosys (ISC), NumPy/SciPy/scikit-learn/Matplotlib (BSD),
MNE (BSD). Used as tools only.
