# START HERE — PYNQ-Z2 deployment

**Status of this package:** complete, including the overlay (`overlay/hdc_bruxism.bit` + `.hwh`, Vivado
2024.1, D = 2000, timing met at 100 MHz). The placed-and-routed accelerator has been simulated and matches
the software model bit-for-bit, and the overlay files have been checked against the driver.
**Nothing has been run on a physical board yet**: loading the bitstream, the DMA path and the driver's
board back-end (`PynqBus`) are untested.

| Step | Needs Vivado | Needs the board |
|---|---|---|
| 1. Check the package on a laptop | no | no |
| 2. Rebuild the overlay (optional; already built) | **yes** | no |
| 3. Set up the board | no | **yes** |
| 4. Copy the package | no | **yes** |
| 5–9. Notebooks | no | **yes** |

## Folder contents

```
pynq_deployment/
  START_HERE_PYNQ.md       this file
  MANIFEST.json            sha256 of every file; says whether the overlay is present
  overlay/                 hdc_bruxism.bit / .hwh / BUILD_INFO.txt  (built 13 Nov 2026, Vivado 2024.1)
  rtl/src                  final synthesizable RTL (3 Verilog files)
  rtl/constraints          pynq_z2.xdc
  rtl/vivado               build.tcl, build.bat, build.sh
  rtl/testbench            simulation testbench
  drivers/hdc_bruxism.py   Python driver (board back-end + emulator back-end)
  python/p34hdc/           feature extraction, quantiser, bit-exact reference model
  data/                    factory models (D = 1000…10000), quantizer.json, demo_user.npz
  notebooks/               01 self-test, 02 inference, 03 personalisation, 04 benchmark
  docs/                    register map, HDC specification, troubleshooting, validation checklist
```
Register map, stream format and DMA settings: `docs/REGISTER_MAP.md`.
Problems: `docs/TROUBLESHOOTING.md`.

## Step 1 — check on the laptop (no hardware)

```bash
python -m pytest tests/test_notebooks_and_package.py -q
```
Runs all four notebooks against the emulator and confirms the package matches the sources.

## Step 2 — rebuild the overlay (optional)

The supplied overlay is ready to use. Rebuild only to change parameters or after editing the RTL.
No board files are needed: the script applies the official PYNQ-Z2 processor preset itself.

```bash
cd pynq_deployment/rtl/vivado
vivado -mode batch -source build.tcl
```
Takes about 9 minutes. Other dimensions: append `-tclargs D 4000` (1000, 2000, 4000, 6000, 8000 or 10000).
The script prints `RESULT: setup WNS = … ns, hold WHS = … ns` and **does not write an overlay if timing
fails**; in that case rebuild with `-tclargs FCLK_MHZ 50`. Only D = 2000 has been built and checked.
The `.bit` and `.hwh` must keep the same base name. Afterwards run `python scripts/verify_overlay.py`
from the project root.

The supplied bitstream is D = 2000, 8 features × 4 frames, 2 classes, 8-bit accumulators, 100 MHz;
accelerator at `0x4000_0000`, AXI DMA at `0x4040_0000` (PYNQ reads these from the `.hwh`).

## Step 3 — set up the PYNQ-Z2

1. Write the PYNQ image (v2.7 or v3.0.1 for PYNQ-Z2) to a micro-SD card (≥ 8 GB).
2. Boot jumper to **SD**; power jumper to **USB** or **REG** (12 V supply).
3. Insert the card, connect Ethernet (router, or directly to the PC), power on. Wait for the four LEDs to
   flash and the "DONE" LED.
4. Open `http://pynq:9090` (or `http://192.168.2.99:9090` on a direct cable with the PC set to
   192.168.2.1). Password: `xilinx`.

## Step 4 — copy the package

Copy the whole `pynq_deployment` folder to `/home/xilinx/jupyter_notebooks/` (Samba share
`\\pynq\xilinx`, or `scp -r pynq_deployment xilinx@pynq:/home/xilinx/jupyter_notebooks/`).
Only NumPy and SciPy are needed on the board; both are in the PYNQ image.

## Step 5 — load the overlay and run the hardware self-test

Open `notebooks/01_hardware_self_test.ipynb`, run all cells.
Expected: `backend : PYNQ-Z2 programmable logic`, six `[PASS]` lines, `SELF-TEST PASSED`.
The test compares 67 windows and 626 register reads with the software model, covering the LFSR item
memory, inference, both learning modes, saturation, read-back, restore, reset and re-seeding.
If the first cell prints `NO BOARD … SOFTWARE EMULATOR`, the overlay was not found or `pynq` is not
importable — you are not testing hardware.

## Step 6 — load the model

`notebooks/02_model_init_and_inference.ipynb`, section 1: `hdc.load_model("../data/factory_model_D2000.npz")`
writes the accumulators; the FPGA derives the prototypes; the notebook reads both back and checks them.

## Step 7 — send EMG windows, Step 8 — obtain predictions

Same notebook, sections 2–4: raw snippet → frames → features → `quantizer.json` → levels →
`hdc.infer(levels)` → class, best distance, runner-up distance. Every prediction is compared with the
software reference.

## Step 9 — on-device personalisation and verification

`notebooks/03_on_device_personalisation.ipynb`: predictions before, `hdc.set_learning(True, mode=1, shift=2,
margin_thr=40)`, `hdc.learn(levels, labels, epochs=3)`, predictions after, prototype bits changed, bit-exact
comparison with the reference, then save → reset → restore.
Expected with the demo data (emulator run): balanced accuracy rises from 0.35 to 1.00 on the 1,301 test windows,
with 15 accumulator update passes and 204 + 268 prototype bits flipped. The board must reproduce exactly these numbers.

## Step 10 — benchmark (optional)

`notebooks/04_benchmark.ipynb` writes `board_measurements.json` (cycles per window, real FCLK, end-to-end
throughput, ARM software reference). Copy it to `results/board_measurements.json` on the laptop.
Power needs an external meter; the notebook has two fields for manual entry.

## Using your own EMG

```python
from p34hdc.features.emg_features import Quantizer, make_windows, RAW_FEATURES
ws = make_windows(emg_uV, None, fs, frame_len=int(0.25*fs), n_frames=4, kinds=("rms","mav","wl","zc"),
                  ch_names=["masseter_L", "masseter_R"])      # 2 channels x 4 features = 8 = N_FEAT
qz = Quantizer(16).fit(ws.X)          # fit once on calibration data, then qz.save("quantizer.json")
pred, best, second = hdc.infer(qz.transform(ws.X))
```
`n_channels × n_feature_kinds` must equal the bitstream's `N_FEAT` and `n_frames` its `N_FRAMES`.
The demo data is forearm-gesture EMG used as a stand-in; it is not bruxism data.
