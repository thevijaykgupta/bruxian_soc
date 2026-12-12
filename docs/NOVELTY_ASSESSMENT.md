# Research contribution and novelty assessment

**Scope of this review.** A bounded web search (four queries, November 2026) plus inspection of the eight
repositories. It is a starting point, not a systematic literature review; a proper search of IEEE Xplore,
ACM DL, PubMed and Scopus is required before any novelty claim is made in a paper.

## What already exists (so must not be claimed)

| Topic | Prior work found | Consequence |
|---|---|---|
| HDC for EMG | Rahimi et al., ICRC 2016 (the HDC-EMG dataset) | HDC-on-EMG is established |
| Online / adaptive HDC for EMG on embedded hardware | Benatti et al., IEEE TBioCAS 2019 (online learning on a PULP microcontroller); Moin et al., Nature Electronics 2021 (wearable with in-sensor adaptive learning, model updates without an external device) | **On-device HDC personalisation for EMG is not new** |
| HDC training/learning in FPGA logic | EdgeHD (pipelined online training on FPGA nodes); HyDRAF, ICCD 2022 (online HD regression with model update on FPGA); ImageHD, 2026 (continual learning with a dedicated learning unit on a ZCU104); `mihelog/HDC_hardware` (confidence-gated online learning in Verilog) | **FPGA-side HDC model update is not new** |
| HDC accelerators on Zynq / PYNQ | `1024-HDC` (ZedBoard), `AXI-HDC-Accelerator`, `RCEHDC` (PYNQ-Z2 flow) | Platform is not new |
| Bruxism detection from EMG with ML | e.g. Sensors 2024 (masseter/temporalis, six classifiers); IEEE Access 2025 (wearable, RNN) | Application is established with conventional ML |

## What the search did not find

* Any hyperdimensional-computing approach to bruxism detection.
* Any FPGA implementation of a bruxism detector with per-user adaptation in the logic.

Absence from four queries is weak evidence.

## Defensible statement of contribution

> A word-serial, block-RAM binary HDC accelerator for Zynq-7020 whose class model is updated in programmable
> logic from labelled windows (signed saturating accumulators, accumulate and error-driven/margin modes),
> verified bit-exact against a software reference for D = 1,000–10,000, together with an evaluation protocol
> for few-example personalisation — proposed for, but not yet validated on, sleep-bruxism detection.

Engineering contributions that are concrete and verified here:
1. Logic area nearly independent of D (≈ 6.1k LUT estimated for 1k–10k bits) through word-serial BRAM
   processing, versus the D-proportional parallel datapath of the upstream design.
2. A complete, register-level bit-exact software twin, so driver and experiments run without hardware.
3. Model save/restore where the host handles only accumulators and the logic derives prototypes.

## What would be needed to claim application novelty

1. Labelled masseter sleep data (BruxSense or equivalent) and results on it.
2. A real bitstream with timing, utilisation and measured power.
3. A systematic prior-art search, in particular for 2023–2026 HDC biosignal accelerators.
4. Comparison against Moin et al. / Benatti et al. style adaptive HDC as the direct baseline, not only LDA/MLP.

## Sources consulted

* [ImageHD (arXiv 2604.21280)](https://arxiv.org/pdf/2604.21280)
* [HyDRAF: Full Stack Parallel Online Hyperdimensional Regression on FPGA](https://www.aminer.cn/pub/63be445690e50fcafd7180e3/full-stack-parallel-online-hyperdimensional-regression-on-fpga)
* [Benatti et al., Online learning and classification of EMG-based gestures (TBioCAS 2019)](https://research-collection.ethz.ch/bitstream/handle/20.500.11850/347187.1/1/TBioCAS19_online_HD.pdf)
* [Moin et al., Adaptive EMG-based hand gesture recognition using HD computing (arXiv 1901.00234)](https://arxiv.org/abs/1901.00234v1)
* [Moin et al., wearable biosensing system with in-sensor adaptive machine learning](https://bwrc.berkeley.edu/node/259)
* [Advanced Sensing System for Sleep Bruxism via EMG and Machine Learning (Sensors 2024)](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11358964/)
* [Wearable Regionally Trained AI-Enabled Bruxism-Detection System (IEEE Access 2025)](https://doaj.org/article/e04f9ff66ea94939ba64a1d5a3b2868f)
* [Masseter muscle activities during sleep using EMG and accelerometer systems](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC2654433/)
