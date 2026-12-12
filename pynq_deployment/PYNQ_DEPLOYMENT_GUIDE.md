# PYNQ-Z2 deployment guide

Package: `P34_PYNQ2_FINAL_DEPLOYMENT.zip` (= the `pynq_deployment/` folder). Checksum: `P34_PYNQ2_FINAL_DEPLOYMENT.zip.sha256`.
The bitstream is built and verified in simulation. **It has never been loaded on a board.**

## Contents

| Path | Purpose |
|---|---|
| `overlay/hdc_bruxism.bit`, `.hwh`, `BUILD_INFO.txt` | overlay: D = 2000, 8 features × 4 frames, 2 classes, 100 MHz, Vivado 2024.1 |
| `drivers/hdc_bruxism.py` | Python driver (board back-end and laptop emulator) |
| `python/p34hdc/` | feature extraction, quantiser, bit-exact reference model |
| `notebooks/01…04` | self-test, model load + inference, on-device learning, benchmark |
| `data/` | factory models, quantiser, demo windows (forearm-EMG proxy, not bruxism data) |
| `docs/` | register map, HDC specification, troubleshooting, validation checklist |
| `rtl/` | RTL, constraints, testbench, Vivado build script (only needed to rebuild) |
| `MANIFEST.json` | SHA-256 of every file |
| `START_HERE_PYNQ.md` | the same steps in more detail |

## Steps on the board

1. **Prepare the board.** PYNQ image v2.7 or v3.0.1 on a micro-SD card; boot jumper on SD; power on; open
   `http://pynq:9090` (password `xilinx`).
2. **Copy.** Unzip and copy `pynq_deployment/` to `/home/xilinx/jupyter_notebooks/`.
3. **Self-test.** Run `notebooks/01_hardware_self_test.ipynb`. Expected: `backend : PYNQ-Z2 programmable
   logic`, six `[PASS]` lines, `SELF-TEST PASSED … (67 windows, 626 register reads)`.
   If it prints `NO BOARD … SOFTWARE EMULATOR`, the overlay was not loaded and nothing was tested.
4. **Model and inference.** Run `02_model_init_and_inference.ipynb`: loads the factory model, reads it back,
   turns a raw EMG snippet into levels, streams windows, checks every prediction against the reference.
5. **On-device learning.** Run `03_on_device_personalisation.ipynb`. Expected with the demo data: balanced
   accuracy 0.35 → 1.00 on 1,301 test windows, 15 update passes, 204 + 268 prototype bits changed, model
   identical to the software reference, then save / reset / restore.
6. **Benchmark.** Run `04_benchmark.ipynb`; expected `cycles_inference` = 1905. Copy `board_measurements.json`
   back to `results/` on the laptop. Power needs an external meter (two manual fields).

## Facts the driver relies on

Accelerator `hdc_bruxism_0` at `0x4000_0000`, DMA `axi_dma_0` at `0x4040_0000` (read from the `.hwh`);
window = 5 stream words (1 header + 4 level words), result = 1 word; batches of up to 256 windows per
transfer, TLAST on the last word. Full register map: `docs/REGISTER_MAP.md`.

## If something fails

`docs/TROUBLESHOOTING.md` (wrong IP name, DMA timeout, `frame_err`, `cmd_err`, model/bitstream mismatch).
First things to check: `hdc.status()`, `overlay.ip_dict.keys()`, `pynq.Clocks.fclk0_mhz` (must be 100).

## Check the package before copying (laptop)

```bash
python scripts/verify_overlay.py
```
```bash
python -m pytest tests/test_notebooks_and_package.py tests/test_overlay.py -q
```

## Rebuild (optional, needs Vivado)

`rtl\vivado\build.bat` (about 9 minutes). The script does not publish a bitstream that fails timing.
