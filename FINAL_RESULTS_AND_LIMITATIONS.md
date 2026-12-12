# Final results and limitations

Complete tables, intervals and per-subject values: `docs/RESULTS_AND_LIMITATIONS.md` and `results/*.json`.
Hardware: `FINAL_HARDWARE_REPORT.md`.

## What kind of evidence each result is

| Result | Kind |
|---|---|
| RTL = Python reference | verified by simulation (RTL and routed netlist) |
| Timing, utilisation, bitstream | Vivado 2024.1 post-route, D = 2000 |
| Latency | simulated cycle count × timing-verified clock; not measured |
| Power | Vivado estimate only; not measured |
| Accuracy, personalisation, robustness | measured on a **proxy** dataset: HDC-EMG forearm gestures, 5 subjects |
| Sleep-bruxism detection | **not evaluated** — no labelled masseter data |

## Machine-learning results (proxy data, leave-one-subject-out, D = 2000 unless stated)

Balanced accuracy, mean over 5 subjects. The pipeline stages added for timing do not change any of these:
the hardware remains bit-exact with the model that produced them.

| Experiment | Result |
|---|---|
| E3 personalisation, binary task | factory model 0.741 → on-device error-driven learning 0.922 / 0.949 / 0.974 / 0.985 with 5 / 10 / 20 / 50 labelled examples per class |
| E3, 5-class task | 0.396 → 0.930 / 0.949 / 0.951 / 0.958 |
| E3 versus PC baselines on the same examples | LDA 0.941–0.974 (binary), 0.959–0.980 (5-class); MLP 0.918–0.984 (binary), 0.902–0.966 (5-class): comparable to on-device HDC, not worse |
| E1 dimension sweep (1,000–10,000 bits) | flat: adapted 0.975–0.980 (binary), 0.946–0.961 (5-class) |
| E4 bit errors | HDC loses < 0.01 up to 2 % flipped bits; at 10 % on the 5-class task HDC D=10000 0.947 vs MLP 0.731 vs LDA 0.475 |
| E5 baselines, binary | HDC personalised on-device 0.969; LDA subject-specific 0.981; MLP subject-specific 0.948; factory models 0.741 (HDC), 0.447 (LDA), 0.515 (MLP) |
| E2 software vs hardware design | bit-exact in all four cases, e.g. subject S3 0.365 → 1.000 after learning executed by the RTL |

Statistical weight: n = 5 subjects; binary-task improvements have confidence intervals that include zero
(Wilcoxon p = 0.0625, the minimum attainable); 5-class improvements are significant by paired t-test (p ≈ 0.01).

## Hardware results (Vivado, D = 2000)

Timing met at 100 MHz (setup +0.445 ns, hold +0.041 ns). Accelerator: 3,245 LUT, 1,998 FF, 8.5 block-RAM
tiles, 0 DSP. Inference 1,905 cycles = 19.05 µs; learning window up to 2,205 cycles. Routed netlist bit-exact
against the reference.

## CAP Sleep (demonstration only)

Six recordings (brux1, brux2, n1, n2, n3, n5), chin EMG, no bruxism labels. Rule-based burst candidates:
474, 127, 70, 149, 91, 69 per hour. Control n2 exceeds patient brux2, which shows the rule is not specific.
No detection metric is derived.

## Limitations

1. **No bruxism result.** All supervised numbers are from forearm-gesture EMG, awake, 5 subjects.
2. Hyper-parameters were frozen after a development run on the same five subjects; numbers are optimistic.
3. On-device HDC is not more accurate than a small LDA/MLP fitted to the same examples; its value is that
   the update runs in the accelerator (150 clock cycles per class).
4. Adaptation and test data come from the same session; day-to-day electrode shift is not represented.
5. Proxy false-alarm rates (hundreds per hour) are not meaningful for sleep recordings.
6. **Nothing has run on a PYNQ-Z2.** The bitstream, DMA path and the driver's board back-end are untested on
   hardware.
7. Only D = 2000 is implemented; timing margin is small (+0.445 ns).
8. Power and energy are unmeasured.
9. Feature extraction and quantisation run on the processor, not in the FPGA.
10. Novelty is not established: on-device HDC adaptation for EMG and FPGA-side HDC learning have prior art
    (`docs/NOVELTY_ASSESSMENT.md`); 1024-HDC carries no licence.
