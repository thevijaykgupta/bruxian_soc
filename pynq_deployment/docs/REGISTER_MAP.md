# Register map, stream formats and DMA configuration (`hdc_bruxism_top`)

AXI4-Lite, 32-bit data, 12-bit address. Write strobes are ignored (write full words).
Source of truth: `rtl/src/hdc_bruxism_top.v` and `src/p34hdc/hdc/regmodel.py`.

## Registers

| Offset | Name | Access | Fields |
|---|---|---|---|
| 0x00 | CTRL | RW | [0] `learn_en` · [1] `learn_mode` (0 accumulate, 1 error-driven) · [6:4] `learn_shift` (step = 1<<shift) · [8] `irq_en` |
| 0x04 | STATUS | RO | [0] `ready` · [1] `busy` · [2] `init_done` · [3] `result_pending` · [4] `frame_err` (sticky) · [5] `cmd_err` (sticky) · [9:8] rx state |
| 0x08 | CMD | WO | 1 `IM_INIT` · 2 `MODEL_RESET` · 3 `MEM_READ` · 4 `ACC_WRITE` · 5 `CLEAR_STATS` · 6 `IRQ_ACK` |
| 0x0C | SEED | RW | LFSR seed used by `IM_INIT` (reset: 0x1D872B41) |
| 0x10 | MEM_SEL | RW | [2:0] 0 prototype · 1 accumulator · 2 item ID · 3 item L0 · 4 query |
| 0x14 | MEM_ADDR | RW | [15:0] word address: class·NW + w (proto/acc), feature·NW + w (ID), w (L0/query) |
| 0x18 | MARGIN_THR | RW | [13:0] error-driven mode: also learn when margin < threshold |
| 0x1C | RESULT | RO | last result beat |
| 0x20 | N_WINDOWS | RO | windows processed since `CLEAR_STATS` |
| 0x24 | N_UPDATES | RO | class-accumulator update passes since `CLEAR_STATS` |
| 0x28 | LAST_CYCLES | RO | clock cycles of the last window (latency probe) |
| 0x30 | PARAM0 | RO | [15:0] D · [23:16] W · [31:24] ACC_W |
| 0x34 | PARAM1 | RO | [7:0] N_FEAT · [15:8] N_FRAMES · [20:16] N_CLASS · [28:24] N_LEVELS |
| 0x38 | VERSION | RO | 0x48444331 ("HDC1") |
| 0x40 + 4c | DIST[c] | RO | distance of the last window to class c (c < 8) |
| 0x100 + 4i | STG[i] | RW | staging words, LSW first; ⌈W·ACC_W/32⌉ words (10 by default) |

`ready` = engine idle, item memory initialised, no window in flight, no unread result on M_AXIS.
Core commands (1–4) issued while not ready are dropped and set `cmd_err`.

### Memory access

*Read a word:* write `MEM_SEL`, `MEM_ADDR`, `CMD=3`; read `STG[0…]`. A W-bit word occupies STG[0..1];
an accumulator word packs W signed ACC_W-bit values, bit 0's counter in the least-significant bits.

*Restore an accumulator word:* write `STG[0…9]`, `MEM_SEL=1`, `MEM_ADDR`, `CMD=4`. The FPGA writes the
accumulator word **and** the re-thresholded prototype word. Prototypes are never written by the host.

## AXI4-Stream input (S_AXIS, from DMA MM2S)

One window = 1 + ⌈N / (32/LEVEL_W)⌉ beats (default: 1 + 4 = 5 beats = 20 bytes).

| Beat | Contents |
|---|---|
| 0 | header: [0] `learn`, [11:8] `label` |
| 1… | 8 levels per beat (LEVEL_W = 4), term n = t·F + f at bits [4·(n mod 8) +: 4] of beat 1 + ⌊n/8⌋ |

Window boundaries are counted. TLAST on the final beat of a window is copied to its result beat; TLAST
anywhere else sets `frame_err`. **A batch must therefore be a whole number of windows, TLAST on the last beat.**

## AXI4-Stream output (M_AXIS, to DMA S2MM)

One beat per window: `[31:28]` predicted class · `[27:14]` second-best distance · `[13:0]` best distance.

## DMA configuration (set by `rtl/vivado/build.tcl`)

| Setting | Value | Reason |
|---|---|---|
| Scatter-gather | disabled (simple mode) | matches `pynq.lib.dma` simple transfers |
| Stream / memory-map data width | 32 / 32 | one level beat per word |
| Buffer length register width | 26 bits | up to 64 MB per transfer |
| DRE | off | transfers are word-aligned |

Driver usage: arm `recvchannel.transfer(rx)` with exactly *B* words, then `sendchannel.transfer(tx)` with
5·B words; the receive completes on the TLAST of the last result. Default batch: 256 windows.

## Interrupt

`irq` = `irq_en & result_pending` (level). Cleared by `CMD=6`. Wired to IRQ_F2P[2]; DMA interrupts on
IRQ_F2P[0..1]. The supplied driver polls and does not need interrupts.

## Base addresses

Assigned by Vivado (`assign_bd_address`) and read by PYNQ from the `.hwh`; the driver never hard-codes them.
`build.tcl` prints the address map at the end of block-design creation.
