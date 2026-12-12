# Troubleshooting

## Laptop

| Symptom | Cause / fix |
|---|---|
| `ModuleNotFoundError: p34hdc` | Run from the project root; scripts add `src/` themselves. For ad-hoc use: `set PYTHONPATH=src` |
| RTL tests are *skipped* | No simulator found. Install Icarus Verilog (`sudo apt install iverilog` in WSL, or add `iverilog`/`vvp` to PATH). `python scripts/check_environment.py` shows what was detected |
| `wsl` found but simulator not detected | The distro must be listed by `wsl -l -q` and have `iverilog` on its PATH |
| Questa/ModelSim: "Unable to checkout a license" | The installed Questa starter edition has no licence configured. Not needed: Icarus is used |
| Yosys step slow / missing | Optional (E6 estimate only). `sudo apt install yosys`; about 1.5 min per dimension |
| CAP download fails with `getaddrinfo failed` | Network/DNS dropout. Rerun `python datasets/download_scripts/download_capslpdb.py`; it resumes `.part` files and re-verifies checksums |
| Experiments fail with `dataset.mat not found` | `git clone https://github.com/abbas-rahimi/HDC-EMG upstream/HDC-EMG` |
| A path error mentioning `/mnt/c/My` | A tool was given an absolute path containing a space. The project scripts use relative paths for this reason; run them through the provided wrappers |
| Verilog syntax error near `dist` in your own edits | `dist` is a SystemVerilog keyword; avoid it as an identifier |

## Vivado (script verified with 2024.1; see `VIVADO_BUILD_REPORT.md` for the issues already fixed)

| Symptom | Fix |
|---|---|
| `vivado` not recognised | Not on PATH. Run `C:\Xilinx\Vivado\2024.1\settings64.bat` first, or call `C:\Xilinx\Vivado\2024.1\bin\vivado.bat` directly |
| `couldn't read file "utils.tcl"` / `invalid command name "bd::utils::…"` | Vivado working-directory race; handled in `build.tcl` (design created before sources are added). If it reappears, simply rerun |
| `TIMING NOT MET … No overlay was published` | Intended: the script never publishes a failing bitstream. Read `reports/timing_summary_impl.rpt` for the path; rebuild with `-tclargs FCLK_MHZ 50` or add a pipeline stage |
| Build directory | The Vivado project lives in `<home>/p34_vivado_build` when the checkout path contains spaces; delete it freely |
| `create_bd_cell -type module -reference` fails | The three RTL files must be in the project and free of syntax errors: check `update_compile_order` messages. Vivado ≥ 2018.3 is required for module references |
| Interface `s_axi` / `s_axis` / `m_axis` not found | Open the BD, inspect the pins of `hdc_bruxism_0`; if Vivado inferred different interface names, adjust the three `get_bd_intf_pins hdc_bruxism_0/...` lines in `build.tcl` |
| `apply_bd_automation` option error | Rule options differ slightly between versions; open the GUI, click "Run Connection Automation", and copy the generated Tcl |
| Timing not met at 100 MHz | `vivado -mode batch -source build.tcl -tclargs FCLK_MHZ 50`. Likely critical path: BRAM → bind → bundle counters, or accumulator read → saturating add → write |
| `.hwh` not copied | Search the project for `hdc_bruxism.hwh` and copy it next to the `.bit` with the same base name |
| Memory not inferred as block RAM | Check the synthesis log for `hdc_ram_sdp`; the `ram_style = "block"` attribute and the synchronous read are the inference template |

## PYNQ board

| Symptom | Cause / fix |
|---|---|
| Notebook prints `NO BOARD … SOFTWARE EMULATOR` | `overlay/hdc_bruxism.bit` missing, or not running on the board's Jupyter |
| `VERSION register reads 0x00000000` | Wrong bitstream/hwh pair, or the IP is not named `hdc_bruxism_0`: print `overlay.ip_dict.keys()` and pass `ip_name=`/`dma_name=` to `HdcBruxism.from_overlay` |
| `accelerator not ready` | `init_done` never set: reset or clock missing. Check `Clocks.fclk0_mhz` and that `aresetn` is driven by the processor-system reset block |
| DMA transfer hangs (`TimeoutError`) | (1) batch is not a whole number of windows; (2) TLAST missing — the driver sets it on the last beat; (3) DMA buffer-length width too small for the batch (the script sets 26 bits); (4) a previous aborted transfer left the DMA busy → reload the overlay. Read `hdc.status()`: `frame_err` means a framing problem |
| `cmd_err` set | A command was written while the engine was busy; call `hdc.wait_ready()` first, clear with `hdc.clear_stats()` |
| Self-test fails only on `scenario_registers_match` at `0x028` | `LAST_CYCLES` differs: the RTL was modified; update `window_cycles()` in `regmodel.py` |
| Self-test fails on item memory | Bitstream built from different RTL than the package's software model; rebuild both from the same commit |
| `load_model` raises "model/bitstream mismatch" | The `.npz` was made for another D or shape; use `data/factory_model_D<D>.npz` matching the bitstream |
| Predictions all one class with your own data | Quantiser not fitted to your signal (levels all 0 or 15). Fit `Quantizer` on calibration data from the same electrodes; then adapt on-device |
