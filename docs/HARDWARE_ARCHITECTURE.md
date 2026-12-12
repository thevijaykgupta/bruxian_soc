# Hardware architecture and RTL module documentation

Target: PYNQ-Z2, Zynq-7020 (`xc7z020clg400-1`). All RTL is plain Verilog-2005 in `rtl/src/`.

## 1. Why the upstream datapath was re-architected

`1024-HDC` keeps every hypervector in D-bit registers and bundles with D parallel counters. That is fast
(4.6 µs/window) but costs 35.2k LUT at D = 1024 on its ZedBoard build — two thirds of a Zynq-7020 — and
scales linearly with D, so 10,000 bits cannot fit. It also has no learning path and targets a different board.

This design keeps upstream's verified *algorithms and interface style* (XOR bind, permute, majority bundle,
Hamming argmin with lowest-index tie-break, AXI4-Stream windows + AXI4-Lite configuration, Python golden
model co-simulation) and replaces the datapath by a **W-bit word-serial engine on block RAM**. Logic size is
then almost independent of D (3,245 LUT at D = 2000 after place-and-route; Yosys estimates are flat from
1,000 to 10,000 bits); only RAM depth and
latency grow.

## 2. System (block design created by `rtl/vivado/build.tcl`)

```
            Zynq PS (Cortex-A9, PYNQ Linux)
   M_AXI_GP0 |                        ^ S_AXI_HP0            ^ IRQ_F2P[2:0]
             v                        |                      |
      AXI interconnect          AXI interconnect         xlconcat
        |          |                  ^                 ^   ^   ^
        v          v                  |                 |   |   |
   axi_dma_0   hdc_bruxism_0     axi_dma_0 (MM2S/S2MM)  |   |   +-- hdc irq
   S_AXI_LITE    s_axi                                  +---+------ dma irqs
                 s_axis <--- M_AXIS_MM2S   (windows: header + level beats)
                 m_axis ---> S_AXIS_S2MM   (one result beat per window)
```

Single clock domain: FCLK_CLK0, 100 MHz; timing met in Vivado 2024.1 (setup slack +0.445 ns).

## 3. Engine (`hdc_bruxism_core.v`)

```
 levels_flat --> level mux --+
                             v
 id_ram[f*NW + a] --+--> bind/permute --> bundle (W counters) --> threshold --> query word
 l0_ram[a] ---------+     a = (w+t) mod NW                                        |      |
                                                                                 v      v
                                              proto_ram[c*NW+w] --> XOR --> popcount   q_ram[w]
                                                                             |           |
                                                                dist[c] accumulate       |
                                                                             v           |
                                                              argmin + runner-up         |
                                                                             v           v
                                    learn decision --> acc_ram[y*NW+w] --> saturating add --> acc_ram, proto_ram
```

Per window, for each word w: clear counters (1 cycle), N term reads/adds (pipelined, 1 cycle each),
flush (1), threshold + store (1), C+1 cycles of distance accumulation (popcount registered, so the last
add lands one cycle later). Then 1 wait, C cycles argmin, 1 decision, optional update passes of 3 cycles per
word (read, registered saturating add, write), 1 done.

### FSM states

`BOOT → IM (LFSR fill) → MRESET → IDLE`; window: `ECLR → ERD×N → EFL → ETHR → AM` per word, then
`AMW → ARG → DEC → [URD/UCA/UWR per word, up to two passes] → DONE`. Commands are accepted only in `IDLE`.

### Memories (inferred block RAM, `hdc_ram_sdp`)

| RAM | Depth × width | Bits at D=2000 | Purpose |
|---|---|---|---|
| `u_id_ram` | F·NW × W | 16,000 | feature ID hypervectors (LFSR) |
| `u_l0_ram` | NW × W | 2,000 | level base hypervector (LFSR) |
| `u_q_ram` | NW × W | 2,000 | last query (reused by the learning pass) |
| `u_proto_ram` | C·NW × W | 4,000 | binary prototypes |
| `u_acc_ram` | C·NW × W·ACC_W | 32,000 | learning state |

Total 56 kbit at D = 2000, 280 kbit at D = 10000 (5.5 % of the device's 5.04 Mbit of block RAM).

## 4. Module reference

| Module (file) | Requirement it implements | Function |
|---|---|---|
| `hdc_lfsr32` (primitives) | LFSR item memory | Galois LFSR, loadable seed |
| `hdc_ram_sdp` (primitives) | BRAM prototype / learning state | simple dual-port RAM, sync read |
| `hdc_bind_permute` (primitives) | binding unit, permutation unit | `ID ⊕ L0 ⊕ flipmask(level, a)`; permutation = address offset |
| `hdc_bundle_word` (primitives) | bundling unit | W counters, majority threshold, tie-break |
| `hdc_popcount` (primitives) | XOR distance / population count | W-bit popcount |
| `hdc_learn_word` (primitives) | learning/update engine | signed saturating add of ±(1<<shift) |
| `hdc_acc_threshold` (primitives) | prototype thresholding | accumulator sign → prototype bit |
| `hdc_bruxism_core` | encoder, class memory, decision logic, learning control | engine FSM + memories |
| `hdc_bruxism_top` | feature input interface, AXI interface, CSRs, DMA streams, interrupt | AXI4-Lite slave, stream framing, staging registers |

`hdc_popcount` is functionally the same primitive as `nano_hamming` (XOR + loop popcount of one word); it was
re-written rather than copied because `nano_hamming` carries no licence and uses a signal name (`dist`) that
is reserved in SystemVerilog.

## 5. Parallelism and memory bandwidth

One W = 40-bit word per clock. The critical loop is BRAM → XOR → 40 small incrementers. Wider words (W = 64)
cut latency by 1.6× at the cost of a wider accumulator RAM (512 bits) and a larger popcount; the parameter
is exposed but only W = 40 and W = 32 were verified. At the default configuration a window takes 19 µs at
100 MHz against a 100 ms window hop — about 5,000× real-time margin — so more parallelism is not
needed for this application; the margin could instead be spent on a slower, lower-power clock.

## 6. Verification status

| Check | Tool | Result |
|---|---|---|
| RTL vs software, 11 configurations (all six D, back-pressure, saturation, 5-class, W=32, 1-class) | Icarus Verilog 12 | pass, bit-exact |
| Real EMG-derived windows incl. on-device adaptation, 4 cases | Icarus Verilog 12 | pass, bit-exact (E2) |
| Lint, six dimensions | Verilator 5.020 | clean (width/unused warnings waived) |
| Vivado synthesis, place-and-route, timing (D = 2000) | Vivado 2024.1 | timing met, bitstream generated — see `VIVADO_BUILD_REPORT.md` |
| Post-implementation netlist vs software | Vivado xsim | pass, bit-exact (67 windows, 626 register reads) |
| `.bit` / `.hwh` / driver consistency | `scripts/verify_overlay.py` | 25/25 checks |
| Bitstream on PYNQ-Z2 | board | **not done (no board)** |

## 7. Known limitations

* AXI4-Lite write strobes are ignored; narrow writes are not supported.
* `LAST_CYCLES` excludes stream framing (5 input beats, 1 output beat).
* The three small multipliers (`level·K`, `a·W`, `class·NW`) may map to DSP48 or LUTs; both are fine.
* Timing margin at 100 MHz is small (+0.445 ns) and only D = 2000 was implemented; for other dimensions the
  build script refuses to publish a failing bitstream — rebuild with `-tclargs FCLK_MHZ 50` if needed.
