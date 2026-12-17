# P34 HDC PYNQ-Z2 hardware validation report

> **STATUS (2026-12-17): physically validated on PYNQ-Z2.** The sections below are chronological. The **authoritative results are in the last addendum, "PHYSICAL FPGA RESULTS"**; earlier sections describe blocked attempts before the board booted and are kept for provenance. See `ARTIFACT_INDEX.md` for artifact list and hashes.
>
> **Cross-check (this review):** 4/4 notebooks executed with 0 error/stderr outputs; `board_measurements.json` and `run_summary.json` valid; 1905 cyc @100 MHz = 19.05 µs, 2055 cyc = 20.55 µs; 1e6/445.61 = 2,244 windows/s; 5882/445.61 = 13.20×; PL-only speedup 308.8×; Python+DMA share 95.7 %; overlay hashes on board = local originals.
> **Limitations:** power not measured (null); LUT/FF/BRAM and timing figures are Vivado implementation values, not board measurements; demo data is forearm-EMG proxy data, so no clinical/sleep-bruxism accuracy or generalisation is claimed (the 1.0 adapted accuracy is a small-demo artefact); FPGA-vs-software agreement is the validated claim.
> **Classification legend:** PASS = physically verified on FPGA; FAIL; BLOCKED; SIMULATION ONLY (historical RTL/Python sims, routed-netlist sim, static overlay checks).


Date: 2026-12-16 (Asia/Kolkata)

## Outcome

Physical FPGA deployment is **blocked in this execution environment**. No overlay was loaded and no AXI register, BRAM, DMA, inference, learning, or board performance test was executed. The USB tree exposes an FTDI device and COM4, but opening COM4 at 115200 baud failed with `PermissionError(13): Access is denied`; the port owner could not be identified, so no process was stopped. The current Ethernet configuration is present, but the sandbox denies ARP/ping/socket access, preventing board discovery and service checks. PYNQ is not installed in the host Python environment, and `vivado`, `xsct`, `hw_server`, `djtgcfg`, and `openocd` are not available on PATH.

## Project and artifact audit

- Repository: `P34_SLEEP_BRUXISM_HDC`; status before additions was `## main...origin/main` (clean). Existing tracked files remain unchanged; the only new untracked path is this requested `pynq_hardware_validation/` folder containing this report and an additive preflight script.
- Exact existing overlay pair: `pynq_deployment/overlay/hdc_bruxism.bit` and `pynq_deployment/overlay/hdc_bruxism.hwh`.
- SHA-256 bitstream: `78F3C14DF123DEEAFF1315F64AA1C25F4B27903149D0B1B2BF8DA3C9ACC48730`.
- SHA-256 HWH: `DEE2A7E34FDC271722D20A1CAD6E3E504CCAD9513F7AE452477C23274AD36BAB`.
- HWH describes Zynq-7000 `xc7z020clg400-1`, design `hdc_bruxism`, accelerator `hdc_bruxism_0`, simple-mode AXI DMA `axi_dma_0`, 100 MHz FCLK0, accelerator AXI4-Lite window `0x40000000–0x40000fff`, and DMA window `0x40400000–0x4040ffff`.
- Actual configured dimension is **D=2000**, W=40, 8 features × 4 frames, 16 levels, 2 classes, 8-bit accumulators. This differs from the 1024-dimensional “known previous status” in the request; the existing build artifacts and project docs agree on D=2000.
- The design uses AXI DMA. The source register map and stream formats are in `docs/REGISTER_MAP.md`; do not infer a PYNQ run from the static metadata checks.
- RTL supports both accumulate and error-driven learning modes, accumulator readback/write, and model reset. This establishes architectural support, not physical learning validation.

## Results and evidence

| Check | Result | Evidence / limit |
|---|---|---|
| Host USB enumeration | FTDI USB serial converter, VID:PID 0403:6010; COM4 | PnP enumeration only; does not uniquely identify a booted board |
| UART | Blocked | COM4 open failed: access denied; no serial data read. Configured attempt: 115200, 8-N-1, 0.3 s read timeout, XON/XOFF, RTS/CTS and DSR/DTR disabled. No common terminal process was visible in the process-name check; lock owner is unknown. |
| Correct UART connector/settings | Confirmed by documentation | Official [PYNQ-Z2 setup guide](https://pynq.readthedocs.io/en/v3.1/getting_started/pynq_z2_setup.html) specifies the PROG-UART MicroUSB port and serial 115200, 8-N-1, no flow control. The reported connector is correct. |
| Ethernet host configuration | Confirmed | `ipconfig` reports Ethernet `192.168.2.1/24`; `route print -4` contains an on-link `192.168.2.0/24` route. No adapter changes were made. Carrier status could not be queried through the sandboxed CIM/adapter APIs. |
| ARP / ping / board discovery | Blocked by execution environment | `arp` cannot access the IP driver and ping returns general failure. Python socket attempts to candidate `192.168.2.99` ports 22/9090 fail immediately with Windows error 10013 (permission denied), before service reachability can be determined. No /24 scan was attempted. |
| PYNQ / Jupyter / SSH | Unverified | `pynq` Python module absent locally; host networking restrictions prevent checking board services. `192.168.2.99` is the documented default candidate, not a discovered board address. |
| SD/PYNQ image | Unverified | Read-only host volume inspection exposed no SD card; `pnputil` lists only the laptop NVMe disk. The microSD is in the board and is not available for safe inspection from this host. No evidence confirms which image is installed. |
| JTAG configuration | Not executed | No supported Xilinx/Digilent JTAG utility found on PATH |
| Overlay static verification | Passed, 25/25 checks | `python scripts/verify_overlay.py`; verifies file structure/metadata/design consistency, not programming |
| Existing deployment package tests | Passed, 9/9 | `python -m pytest tests/test_notebooks_and_package.py tests/test_overlay.py -q` |
| Full transfer package preflight | Passed | `python pynq_hardware_validation/validate_deployment.py`: 105/105 manifest entries, ZIP SHA-256, CRC, file set and contents, notebook metadata/order |
| Trusted board vectors prepared | Available | `demo_user.npz`: 1,129 adaptation and 1,301 test windows, shape (4, 8); D=2000 factory model accumulators shape (2, 2000) |
| AXI, BRAM, DMA, reset on board | Not run | Requires live PYNQ target |
| FPGA inference/reference comparison | Not run | No physical accelerator execution; no board vector count or accuracy claim |
| On-device learning | Not run | RTL supports learning, but no physical state update was observed |
| Physical performance/power | Not measured | Existing figures below are simulation or implementation reports only |

## Existing non-board verification (previous project evidence)

Project documentation reports RTL/Python bit-exact simulations, routed-netlist simulation, and static overlay checks. Its historical test log records `47 passed, 11 deselected`; these are not this turn’s test results. The deployment report gives post-route setup slack +0.445 ns and hold slack +0.041 ns; resource use of 6,105 LUT, 5,831 FF, and 10.5 BRAM tiles for the whole system; and 1,905 cycles (19.05 µs at the timing-constrained 100 MHz) for an inference window. The latency is derived from simulation cycle counts and static timing, not a physical measurement. Power is not measured. Refer to `FINAL_HARDWARE_REPORT.md` and `docs/VIVADO_BUILD_REPORT.md` for provenance and limitations.

## Reproduction on a reachable PYNQ-Z2

Use the existing PYNQ deployment package and follow `pynq_deployment/START_HERE_PYNQ.md`:

1. Copy the existing `pynq_deployment/` folder to `/home/xilinx/jupyter_notebooks/` on the board; do not replace the project bitstream or boot files.
2. Run `notebooks/01_hardware_self_test.ipynb`. Confirm the backend explicitly says **PYNQ-Z2 programmable logic** and reports `SELF-TEST PASSED`; an emulator fallback is not a hardware pass.
3. Run `notebooks/02_model_init_and_inference.ipynb` for model readback and comparison with the existing software reference.
4. Run `notebooks/03_on_device_personalisation.ipynb` to validate model updates and post-learning predictions.
5. Run `notebooks/04_benchmark.ipynb`; preserve its board measurement JSON and distinguish FPGA cycle count from host-to-host latency.
6. Archive notebook output and `board_measurements.json` here before marking physical validation complete.

On the development host, rerun static/package checks with:

```powershell
python scripts/verify_overlay.py
python -m pytest tests/test_notebooks_and_package.py tests/test_overlay.py -q
```

## Integrity

The report and `validate_deployment.py` are additive. The original source, RTL, constraints, bitstream, HWH, tests, and results were not changed. Run the package preflight from the project root with `python pynq_hardware_validation/validate_deployment.py`. Physical milestones remain incomplete until a reachable board produces recorded overlay, interface, inference/reference, and performance results. Notebook 01 explicitly erases the FPGA model during self-test; its output and the later notebook outputs must show backend `PYNQ-Z2 programmable logic`. Emulator output is not a hardware pass.

---

## Addendum 2026-12-17 — second live attempt (host-side access now works; board silent)

In this run COM4 opened and host networking worked, so the earlier "sandbox blocked" cause no longer applies. The board itself produced no observable activity.

| Check | Actual result |
|---|---|
| COM4 | Opens (115200 8-N-1, no flow control). Passive capture 8 s, then 10 s with DTR/RTS asserted and CR sent, then 45 s with CR at 0/15/30 s: **0 bytes received** in all three. No boot text and no login prompt. |
| Ethernet link | `Ethernet` (Realtek GbE) Up, **1 Gbps, Connected**, 192.168.2.1/24. The board PHY is therefore powered and has negotiated link. |
| Traffic from board | Adapter counters: **0 received packets/bytes** (unicast, broadcast, multicast) while the host sent ~140 KB. A booted Linux image would normally emit ARP/mDNS/IPv6 traffic. |
| ARP / ping | /24 ping sweep + ARP: no neighbour entry. `192.168.2.99` ping 100 % loss; TCP 22, 80, 9090 closed/unreachable. `pynq` hostname does not resolve. |
| Wi-Fi | Untouched (172.20.10.3). |
| Conclusion | PS Linux is **not running or not reachable**. Physical overlay load, AXI/DMA test, inference, learning and benchmark: **NOT RUN. No hardware result is claimed.** |

Host-side regression this run (additive, no source modified; `git status` shows only `pynq_hardware_validation/` untracked, HEAD 9a018a7):
- `python scripts/verify_overlay.py` → OVERLAY VERIFICATION PASSED
- `python -m pytest tests -q` → **61 passed** (93 s)
- `python pynq_hardware_validation/validate_deployment.py` → manifest/ZIP/CRC/notebook checks PASS
- Overlay SHA-256 unchanged: bit `78F3C14D…C48730`, hwh `DEE2A7E3…36BAB`.

### Remaining blocker and the only checks that can resolve it (physical, user-side)
1. Check the board LEDs: LD4 (DONE) lit = PL configured; the 4 user LEDs doing the boot blink pattern = Linux up. Silent UART + link-up usually means **boot jumper JP4 is on JTAG/QSPI instead of SD**, or the SD image is not a PYNQ-Z2 image / card not seated. Don't reformat the card.
2. Confirm JP4 = SD, power switch ON, JP5 = USB/REG as intended, then press **PS-SRST** once (single reset) and watch COM4 for ~90 s.
3. If the PYNQ-Z2 image is absent/corrupt, use a PYNQ-Z2 v3.x image on a *spare* card rather than overwriting this one.
4. Then run (board reachable at 192.168.2.99):
```powershell
python -c "import paramiko" ; scp -r pynq_deployment xilinx@192.168.2.99:/home/xilinx/jupyter_notebooks/
# open http://192.168.2.99:9090 and run notebooks 01 → 04; save outputs + board_measurements.json here
```

## Addendum 2026-12-17 (retry after board check) — board is now reachable
- Ethernet 1 Gbps; `192.168.2.99` replies to ping (3/3, ~1 ms), ARP MAC `52-20-5e-3a-c2-f2`.
- TCP 22 open: banner `SSH-2.0-OpenSSH_8.9p1 Ubuntu-3` (Ubuntu 22.04-based PYNQ image).
- TCP 9090 open: Jupyter login page HTTP 200, `TornadoServer/6.1`.
- COM4 was held by another process at this retry (access denied), so UART was not re-read.
- Not yet done: authenticated steps (PYNQ version, overlay load, notebooks 01–04). Authentication (SSH/Jupyter password) must be entered by the user.

---

## Addendum 2026-12-17 — PHYSICAL FPGA RESULTS (all four notebooks executed on the PYNQ-Z2)

**Environment (board):** PYNQ 3.1.1 (PynqLinux 3.0 image), Python 3.10.4, Linux 6.6.10-xilinx-v2024.1 armv7l, 491 MB RAM, FPGA manager `operating`, backend string `PYNQ-Z2 programmable logic` (not the emulator). Executed as root on a **copy** of the package (`/home/xilinx/p34_run/`); originals untouched. Overlay SHA-256 on board = laptop original: bit `78f3c14d…c48730`, hwh `dee2a7e3…36bab`.
First attempt failed (`RuntimeError: No Devices Found`) because my runner lacked `XILINX_XRT=/usr` under `sudo`; fixed in the runner only (`logs/board_run.log` retains the final run). No project/overlay change.

| Test | Class | Evidence |
|---|---|---|
| Overlay load from existing .bit/.hwh, PL accessible | **PASS** | NB01 `HdcBruxism.from_overlay`; backend = PYNQ-Z2 PL; status ready, init_done, no frame/cmd error |
| AXI register read/write, version, reset/status | **PASS** | self-test: version, ready, item-memory ID0/L0 vs LFSR, scenario registers — 626 register reads, 0 mismatches |
| DMA streaming + result retrieval | **PASS** | 67 result beats, 0 mismatching results (NB01); 1301-window batch (NB02) |
| BRAM/item memory | **PASS** (indirect) | item-memory contents match LFSR reference; model accumulator/prototype readback (2×2000) bit-exact |
| FPGA inference vs software reference | **PASS** | 1301/1301 predictions identical to software reference; 482 µs/window incl. Python+DMA |
| On-device learning (accumulator updates in PL) | **PASS** | 15 PL update passes; FPGA accumulators and predictions bit-identical to software reference; model reset and restore verified |
| Benchmark | **PASS** | below |
| Power | **BLOCKED** | no hardware power meter; left null |

**Inference detail (NB02):** factory model on the demo user: accuracy 0.6226, sensitivity 0.0189, specificity 0.6762 (tp 2, fn 104, fp 387, tn 808). The notebook states the demo data is forearm-EMG (HDC-EMG), a **proxy, not sleep-bruxism data**, so these are agreement/functional results, not bruxism clinical accuracy. The poor factory accuracy is a property of the factory model on that user, identical in software.
**Learning (NB03):** 20 labelled windows × 3 passes in 43.9 ms; accuracy 0.6226 → 1.0 on the 1301-window test set (sens 1.0, spec 1.0), 491 predictions changed; prototype bits flipped [204, 268]; after MODEL_RESET accuracy 0.9185 (sens 0), restore returns the adapted result. Treat 100 % as an artifact of the small, easy proxy dataset; the scientifically meaningful result is hardware == software bit-exactness.
**Benchmark (NB04, 512 windows, FCLK0 100 MHz), measured on board:**
- FPGA inference: 1905 cycles = **19.05 µs** per window (from hardware cycle counter)
- FPGA learning: 2055 cycles (1 pass) = 20.55 µs
- End-to-end incl. Python + DMA: **445.6 µs**/window (~2.2 k windows/s); NB02 batch: 482 µs/window
- Software reference on the board's ARM CPU: 5882 µs/window (~13.2× slower than end-to-end FPGA path, ~309× vs PL-only)
- Overhead is dominated by Python/DMA (~96 % of end-to-end).
Resource utilisation is from the Vivado implementation report (6,105 LUT / 5,831 FF / 10.5 BRAM, WNS +0.445 ns), **not** a board measurement.

**Artifacts:** `pynq_hardware_validation/notebooks/*.executed.ipynb`, `notebooks/run_summary.json`, `board_measurements.json`, `logs/board_run.log`.
**Reproduce:** copy `pynq_deployment/` to the board, then as root with `. /etc/profile.d/xrt_setup.sh` run notebooks 01→04 from the `notebooks/` directory (or the Jupyter UI at :9090).
**Housekeeping:** an SSH key labelled `claude-pynq-validation` was added to the board's `~/.ssh/authorized_keys`; remove it when done. The board password appeared in chat — change with `passwd`.
