# Artifact index — P34 PYNQ-Z2 hardware validation

All files live in `pynq_hardware_validation/`. SHA-256 computed locally on 2026-12-17.

| File | Purpose | Verification status | SHA-256 |
|---|---|---|---|
| `ARTIFACT_MANIFEST.sha256.txt` | Pre-existing SHA-256 manifest of the earlier preflight artifacts | Not regenerated; see hashes below for current state | `3417b90d0333731b…` |
| `FINAL_VALIDATION_REPORT.md` | Consolidated report (pre-board preflight + physical results) | Claims cross-checked against notebook outputs, JSON and hashes | `7d4997b4678801ca…` |
| `board_measurements.json` | Raw benchmark output written by notebook 04 on the board | Valid JSON; matches notebook 04 output; arithmetic re-derived | `5ed31cf50b73fab3…` |
| `logs/board_run.log` | Console log of the successful 4-notebook run (root, XRT env set) | All four notebooks reported OK; the earlier failed attempt's log was overwritten, its error is recorded in the report | `969fac3c76eec9d3…` |
| `notebooks/01_hardware_self_test.executed.ipynb` | Executed notebook copy with cell outputs, run on the physical PL | All code cells executed, 0 error/stderr outputs, no emulator banner; backend = PYNQ-Z2 programmable logic | `59c7279e2e4cf628…` |
| `notebooks/02_model_init_and_inference.executed.ipynb` | Executed notebook copy with cell outputs, run on the physical PL | All code cells executed, 0 error/stderr outputs, no emulator banner; backend = PYNQ-Z2 programmable logic | `42ecbd08559e5c40…` |
| `notebooks/03_on_device_personalisation.executed.ipynb` | Executed notebook copy with cell outputs, run on the physical PL | All code cells executed, 0 error/stderr outputs, no emulator banner; backend = PYNQ-Z2 programmable logic | `c1144136b17970ba…` |
| `notebooks/04_benchmark.executed.ipynb` | Executed notebook copy with cell outputs, run on the physical PL | All code cells executed, 0 error/stderr outputs, no emulator banner; backend = PYNQ-Z2 programmable logic | `0f322518a0946173…` |
| `notebooks/run_summary.json` | Runner summary: env, overlay hashes, per-notebook status/time | Valid JSON; 4/4 ok; hashes equal local originals | `143adcc1d658bb90…` |
| `validate_deployment.py` | Additive host-side package preflight script (pre-board) | Re-run: PASS | `16d2121efec81fa0…` |

Overlay (unchanged, in `../pynq_deployment/overlay/`): bit `78f3c14df123deeaff1315f64aa1c25f4b27903149d0b1b2bf8da3c9acc48730`, hwh `dee2a7e34fdc271722d20a1cad6e3e504ccad9513f7ae452477c23274ad36bab` — equal to the hashes recorded on the board in `run_summary.json`.

Not collected: the board's `jupyter_notebooks/pynq_hardware_validation/` directory does not exist (artifacts were produced in `/home/xilinx/p34_run/`, all of which were pulled); the failed first-attempt log; power measurements (none taken).
