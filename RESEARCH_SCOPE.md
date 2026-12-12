# Research scope

## Objective
A binary HDC accelerator for sleep-bruxism detection from masseter EMG on PYNQ-Z2, with per-user adaptation
performed by the FPGA.

## What this deliverable establishes
1. A specified, bit-exact HDC algorithm (LFSR item memory, bind, permute, bundle, Hamming classify,
   saturating-accumulator learning) in software and RTL.
2. An FPGA design that performs the classifier update itself, verified in simulation.
3. A reproducible evaluation pipeline (E1–E6) with subject-wise splits and honest statistics.
4. A deployment package and driver that run today on an emulator and are prepared for the board.

## What it does not establish
* Any sensitivity/specificity for sleep bruxism. No labelled masseter data was available.
* Any clinical generalisation. CAP Sleep has two bruxism patients, chin EMG, and no event labels.
* Silicon behaviour: timing, utilisation, power, energy.
* Novelty. On-device HDC adaptation for EMG and FPGA-side HDC learning both have prior art
  (`docs/NOVELTY_ASSESSMENT.md`).

## Claims that are safe to make
* "RTL and software agree bit-for-bit across D = 1,000–10,000 in simulation."
* "On a 5-subject forearm-EMG proxy, a few labelled windows processed by the FPGA update rule raise
  balanced accuracy from 0.74 to 0.92–0.99 (binary) and 0.40 to 0.93–0.96 (5-class)."
* "Estimated logic is about 6k LUT independent of D (open-source synthesis)."

## Claims that must not be made from this work
* Bruxism detection accuracy, false alarms per hour for patients, or clinical utility.
* Measured FPGA speed-up, power or energy.
* Superiority over LDA/MLP in accuracy (it is comparable, not better).
* "First" or "novel" without the systematic review.

## Path to the full objective
`docs/BOARD_VALIDATION_TASKS.md`: Vivado build → board self-test → measurements → labelled masseter data.
