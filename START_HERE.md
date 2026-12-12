# START HERE — laptop workflow (no board, no Vivado needed)

All commands run from the project root (`P34_SLEEP_BRUXISM_HDC`).

## 1. Install

Python ≥ 3.9 (developed on 3.10.11, Windows 11).

```bash
python -m pip install -r environment/requirements.txt
```
Or an isolated environment: `.\environment\install.ps1` (Windows) / `bash environment/install.sh`.

## 2. Check what this machine has

```bash
python scripts/check_environment.py
```
Reports packages, RTL simulator, Vivado, datasets and the bitstream. Missing optional tools are listed with
what they disable. On the development laptop: Icarus/Verilator/Yosys inside WSL Ubuntu; Vivado 2024.1
installed but not on PATH;
Questa present but unlicensed.

**RTL simulation is optional.** Without Icarus Verilog the RTL tests and E2 are skipped (and say so); every
software experiment still runs. To enable: `sudo apt install iverilog verilator yosys` in WSL/Linux.

## 3. Get the data

```bash
git clone https://github.com/abbas-rahimi/HDC-EMG upstream/HDC-EMG
```
Required for experiments (already present if you received this folder complete).

```bash
python datasets/download_scripts/download_capslpdb.py
```
Optional, ~3 GB, slow; only for the CAP signal-processing figures. Resumable.

## 4. Quick run (about 5 minutes)

```bash
python scripts/run_all.py --quick
```
Environment check, dataset inspection, signal-processing figures, software tests, reduced E1/E3/E4, E5,
one RTL case (if a simulator exists), E6 without Yosys, deployment package. Logs: `logs/run_all/`.
Quick runs write `*_quick.json` and do not overwrite the full results.

## 5. Full run (about 1.5 hours with RTL simulation and Yosys)

```bash
python scripts/run_all.py
```

Individual pieces:

```bash
python -m pytest tests -q
```
58 tests (≈ 3 min with RTL simulation).

```bash
python scripts/run_all.py --only e3
```
Any of: `env inspect demo tests lint e1 e2 e3 e4 e5 e6 package`.

## 6. Try the accelerator without hardware

```python
import sys; sys.path[:0] = ["src", "pynq_deployment/drivers"]
from hdc_bruxism import HdcBruxism
from p34hdc.hdc.core import HDCConfig
hdc = HdcBruxism.emulated(HDCConfig(D=2000, n_feat=8, n_frames=4, n_class=2))
hdc.self_test()
```
The same driver object drives the real board through `HdcBruxism.from_overlay(...)`.

## 7. Next: the board

[pynq_deployment/START_HERE_PYNQ.md](pynq_deployment/START_HERE_PYNQ.md). A bitstream for D = 2000 is already built;
rebuilding or changing the dimension needs Vivado (`docs/VIVADO_BUILD_REPORT.md`).
