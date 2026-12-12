// ============================================================================
// hdc_primitives.v  --  P34 sleep-bruxism HDC accelerator: leaf building blocks
//
//   hdc_lfsr32          32-bit Galois LFSR (item-memory generator)
//   hdc_ram_sdp         inferred simple-dual-port block RAM (sync read)
//   hdc_popcount        W-bit population count (Hamming distance of one word)
//   hdc_bind_permute    binding  ID ^ L_q  of one already-rotated word
//   hdc_bundle_word     W majority counters + threshold (bundling of one word)
//   hdc_learn_word      signed saturating accumulator update for one word
//   hdc_acc_threshold   accumulator word -> binary prototype word
//
// Plain Verilog-2005 (no SystemVerilog) so the same sources run under Icarus
// Verilog, Verilator, Yosys and Vivado (incl. block-design module references).
//
// Design lineage: the algorithms follow the verified 1024-HDC blocks
// (bundle_unit.sv, popcount_am.sv, encoder_top.sv by harsha240yeager), but the
// datapath is re-architected from D-bit-parallel registers to a W-bit
// word-serial BRAM datapath so D = 1000..10000 fits a Zynq-7020.
// Bit-exact software twin: src/p34hdc/hdc/core.py
// ============================================================================
`timescale 1ns / 1ps

// ----------------------------------------------------------------------------
// 32-bit Galois LFSR, right shift, mask 0x80200003 (x^32+x^22+x^2+x+1).
// bit_out is state[0] BEFORE the shift.  A zero seed is replaced by 1.
// ----------------------------------------------------------------------------
module hdc_lfsr32 (
    input  wire        clk,
    input  wire        load,
    input  wire [31:0] seed,
    input  wire        en,
    output wire        bit_out
);
    reg [31:0] state = 32'h1;
    assign bit_out = state[0];
    always @(posedge clk) begin
        if (load)
            state <= (seed == 32'h0) ? 32'h1 : seed;
        else if (en)
            state <= state[0] ? ((state >> 1) ^ 32'h80200003) : (state >> 1);
    end
endmodule

// ----------------------------------------------------------------------------
// Simple dual-port RAM, synchronous read (read-first).  Infers block RAM.
// ----------------------------------------------------------------------------
module hdc_ram_sdp #(
    parameter DW    = 40,
    parameter DEPTH = 256,
    parameter AW    = 8
) (
    input  wire          clk,
    input  wire          we,
    input  wire [AW-1:0] waddr,
    input  wire [DW-1:0] wdata,
    input  wire [AW-1:0] raddr,
    output reg  [DW-1:0] rdata
);
    (* ram_style = "block" *) reg [DW-1:0] mem [0:DEPTH-1];
    integer i;
    initial begin
        for (i = 0; i < DEPTH; i = i + 1) mem[i] = {DW{1'b0}};
        rdata = {DW{1'b0}};
    end
    always @(posedge clk) begin
        if (we) mem[waddr] <= wdata;
        rdata <= mem[raddr];
    end
endmodule

// ----------------------------------------------------------------------------
// Population count of a W-bit word (W <= 64).
// ----------------------------------------------------------------------------
module hdc_popcount #(
    parameter W = 40
) (
    input  wire [W-1:0] in,
    output reg  [6:0]   count
);
    integer b;
    always @(*) begin
        count = 7'd0;
        for (b = 0; b < W; b = b + 1) count = count + in[b];
    end
endmodule

// ----------------------------------------------------------------------------
// Binding of one word:  bound = ID_f[a] ^ L_q[a]
//   L_q[i] = L0[i] ^ (i < q*K)   (thermometer continuous item memory)
// `a` is the (already permuted) source word index, so global bit i = a*W + b.
// The permutation rho^t itself is the address offset a = (w + t) mod NW, which
// is applied by the core when it addresses the item memory.
// ----------------------------------------------------------------------------
module hdc_bind_permute #(
    parameter W       = 40,
    parameter LEVEL_W = 4,
    parameter WA_W    = 8,
    parameter K       = 66
) (
    input  wire [W-1:0]       id_word,
    input  wire [W-1:0]       l0_word,
    input  wire [LEVEL_W-1:0] level,
    input  wire [WA_W-1:0]    a,
    output wire [W-1:0]       bound
);
    wire signed [17:0] bq    = level * K;       // number of flipped leading bits
    wire signed [17:0] abase = a * W;           // global index of bit 0 of word a
    wire signed [17:0] diff  = bq - abase;      // flips remaining inside this word
    genvar b;
    generate
        for (b = 0; b < W; b = b + 1) begin : g_flip
            assign bound[b] = id_word[b] ^ l0_word[b] ^ (diff > b);
        end
    endgenerate
endmodule

// ----------------------------------------------------------------------------
// Bundling of one word: W counters of ones, majority threshold over N_TERMS.
//   out[b] = 1 if 2*cnt > N ; 0 if 2*cnt < N ; b[0] on an exact tie
// (W is even, so global bit parity == in-word bit parity.)
// ----------------------------------------------------------------------------
module hdc_bundle_word #(
    parameter W       = 40,
    parameter N_TERMS = 32,
    parameter CNT_W   = 6
) (
    input  wire         clk,
    input  wire         clear,
    input  wire         add,
    input  wire [W-1:0] in,
    output wire [W-1:0] out
);
    genvar b;
    generate
        for (b = 0; b < W; b = b + 1) begin : g_cnt
            reg  [CNT_W-1:0] cnt = {CNT_W{1'b0}};
            wire [CNT_W:0]   cnt2 = {cnt, 1'b0};
            always @(posedge clk) begin
                if (clear)    cnt <= {CNT_W{1'b0}};
                else if (add) cnt <= cnt + in[b];
            end
            assign out[b] = (cnt2 > N_TERMS) ? 1'b1 :
                            (cnt2 == N_TERMS) ? ((b % 2) == 1) : 1'b0;
        end
    endgenerate
endmodule

// ----------------------------------------------------------------------------
// On-device learning update of one accumulator word (combinational).
//   delta[b] = (q[b] ^ negate) ? +step : -step ,  step = 1 << shift
//   acc'     = clip(acc + delta, -(2^(ACC_W-1)-1), +(2^(ACC_W-1)-1))
// Symmetric saturation = counter overflow protection.
// ----------------------------------------------------------------------------
module hdc_learn_word #(
    parameter W     = 40,
    parameter ACC_W = 8
) (
    input  wire [W*ACC_W-1:0] acc_in,
    input  wire [W-1:0]       q,
    input  wire               negate,
    input  wire [2:0]         shift,
    output wire [W*ACC_W-1:0] acc_out
);
    localparam EW = ACC_W + 10;
    wire signed [EW-1:0] maxp = (1 << (ACC_W - 1)) - 1;
    wire signed [EW-1:0] step = (1 << shift);
    genvar b;
    generate
        for (b = 0; b < W; b = b + 1) begin : g_acc
            wire signed [ACC_W-1:0] a  = acc_in[b*ACC_W +: ACC_W];
            wire signed [EW-1:0]    ae = a;                       // sign-extend
            wire                    up = q[b] ^ negate;
            wire signed [EW-1:0]    s  = up ? (ae + step) : (ae - step);
            wire signed [EW-1:0]    c  = (s > maxp) ? maxp : (s < -maxp) ? -maxp : s;
            assign acc_out[b*ACC_W +: ACC_W] = c[ACC_W-1:0];
        end
    endgenerate
endmodule

// ----------------------------------------------------------------------------
// Prototype thresholding: proto[b] = 1 if acc>0 ; 0 if acc<0 ; b[0] if acc==0
// ----------------------------------------------------------------------------
module hdc_acc_threshold #(
    parameter W     = 40,
    parameter ACC_W = 8
) (
    input  wire [W*ACC_W-1:0] acc,
    output wire [W-1:0]       proto
);
    genvar b;
    generate
        for (b = 0; b < W; b = b + 1) begin : g_thr
            wire [ACC_W-1:0] a = acc[b*ACC_W +: ACC_W];
            assign proto[b] = (a == {ACC_W{1'b0}}) ? ((b % 2) == 1) : ~a[ACC_W-1];
        end
    endgenerate
endmodule
