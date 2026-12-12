// ============================================================================
// hdc_bruxism_core.v  --  word-serial binary HDC engine with on-device learning
//
// One window = N_FRAMES x N_FEAT quantised feature levels.  For every W-bit
// word w of the D-bit hypervector the engine
//   1. ENCODE  : for each term (t,f): read ID_f[a] and L0[a], a=(w+t) mod NW
//                (permutation rho^t = word rotation), bind with the level,
//                and add into W majority counters           (hdc_bundle_word)
//   2. THRESH  : majority -> query word, stored in the query RAM
//   3. AM      : for each class c: cdist[c] += popcount(query ^ proto[c][w])
// then
//   4. ARGMIN  : pred = argmin dist (lowest index wins), second-best distance
//   5. LEARN   : (optional, in programmable logic, 3 cycles per word) update the signed saturating
//                class accumulators with the stored query and re-threshold the
//                binary prototype                      (hdc_learn_word)
//
// Memories (all inferred BRAM):
//   id_ram    N_FEAT*NW  x W          LFSR-generated feature ID hypervectors
//   l0_ram    NW         x W          LFSR-generated level base hypervector
//   q_ram     NW         x W          last query hypervector
//   proto_ram N_CLASS*NW x W          binary class prototypes (= sign(acc))
//   acc_ram   N_CLASS*NW x W*ACC_W    signed saturating class accumulators
//
// Bit-exact software twin: src/p34hdc/hdc/core.py (HDCModel.step).
// ============================================================================
`timescale 1ns / 1ps

module hdc_bruxism_core #(
    parameter D        = 2000,
    parameter W        = 40,            // must be even and divide D
    parameter N_FEAT   = 8,
    parameter N_FRAMES = 4,
    parameter N_LEVELS = 16,
    parameter N_CLASS  = 2,
    parameter ACC_W    = 8,
    // ---- derived (do not override) ----
    parameter N_TERMS  = N_FEAT * N_FRAMES,
    parameter LEVEL_W  = $clog2(N_LEVELS),
    parameter STG_W    = W * ACC_W
) (
    input  wire                        clk,
    input  wire                        rst_n,

    // window
    input  wire [N_TERMS*LEVEL_W-1:0]  levels_flat,   // term n = t*N_FEAT + f
    input  wire                        start,
    output wire                        start_ready,
    input  wire                        start_learn,
    input  wire [3:0]                  start_label,

    // configuration
    input  wire                        cfg_mode,      // 0 accumulate, 1 error-driven
    input  wire [2:0]                  cfg_shift,     // learning step = 1 << shift
    input  wire [13:0]                 cfg_margin,
    input  wire [31:0]                 cfg_seed,

    // host commands (accepted only when cmd_ready)
    input  wire                        cmd_valid,
    output wire                        cmd_ready,
    input  wire [2:0]                  cmd_op,        // 1 IM_INIT 2 MODEL_RESET 3 MEM_READ 4 ACC_WRITE
    input  wire [2:0]                  cmd_sel,       // 0 proto 1 acc 2 id 3 l0 4 query
    input  wire [15:0]                 cmd_addr,
    input  wire [STG_W-1:0]            stg_wdata,
    output reg  [STG_W-1:0]            stg_rdata,
    output reg                         stg_rvalid,

    // status / result
    output wire                        idle,
    output reg                         init_done,
    output reg                         done,
    output reg  [3:0]                  res_class,
    output reg  [13:0]                 res_best,
    output reg  [13:0]                 res_second,
    output wire [N_CLASS*14-1:0]       dist_flat,
    output reg                         upd_pulse,     // one class-accumulator pass finished
    output reg  [31:0]                 last_cycles
);
    // ------------------------------------------------------------------
    // Derived constants
    // ------------------------------------------------------------------
    localparam NW     = D / W;
    localparam K      = D / (2 * (N_LEVELS - 1));
    localparam CNT_W  = $clog2(N_TERMS + 1);
    localparam WA_W   = (NW > 1) ? $clog2(NW) : 1;
    localparam ID_AW  = $clog2(N_FEAT * NW);
    localparam PA_W   = (N_CLASS * NW > 1) ? $clog2(N_CLASS * NW) : 1;
    localparam TRM_W  = (N_TERMS > 1) ? $clog2(N_TERMS) : 1;
    localparam BIT_W  = $clog2(W);

    localparam [2:0] OP_IM_INIT = 3'd1, OP_MODEL_RESET = 3'd2, OP_MEM_READ = 3'd3, OP_ACC_WRITE = 3'd4;

    localparam [4:0]
        S_BOOT = 5'd0,  S_IM   = 5'd1,  S_MRESET = 5'd2, S_IDLE = 5'd3, S_MRD  = 5'd4,
        S_ECLR = 5'd5,  S_ERD  = 5'd6,  S_EFL    = 5'd7, S_ETHR = 5'd8, S_AM   = 5'd9,
        S_ARG  = 5'd10, S_DEC  = 5'd11, S_URD    = 5'd12, S_UWR = 5'd13, S_DONE = 5'd14,
        S_UCA  = 5'd15, S_AMW  = 5'd16;

    // synthesis translate_off
    initial begin
        if (D % W != 0)      begin $display("ERROR: D must be a multiple of W");   $finish; end
        if (W % 2 != 0)      begin $display("ERROR: W must be even");             $finish; end
        if (W > 64)          begin $display("ERROR: W must be <= 64");            $finish; end
        if (D > 16380)       begin $display("ERROR: D must be <= 16380");         $finish; end
        if (N_FRAMES > NW)   begin $display("ERROR: N_FRAMES must be <= D/W");    $finish; end
        if (N_CLASS > 16)    begin $display("ERROR: N_CLASS must be <= 16");      $finish; end
    end
    // synthesis translate_on

    reg [4:0] state;
    assign idle        = (state == S_IDLE);
    assign cmd_ready   = (state == S_IDLE);
    assign start_ready = (state == S_IDLE) && !cmd_valid;

    // ------------------------------------------------------------------
    // Registers
    // ------------------------------------------------------------------
    reg                 boot;           // 1 during the automatic power-up sequence
    // item-memory init
    reg                 lfsr_load;
    reg  [W-1:0]        im_sh;
    reg  [BIT_W:0]      im_bit;
    reg  [WA_W-1:0]     im_word;
    reg  [15:0]         im_entry;
    reg  [ID_AW-1:0]    im_addr;
    // model reset sweep
    reg  [PA_W:0]       mr_addr;
    // window context
    reg                 learn_r;
    reg  [3:0]          label_r;
    reg  [31:0]         cyc;
    reg  [WA_W-1:0]     w;
    // encode
    reg  [TRM_W:0]      n;
    reg  [15:0]         t;
    reg  [15:0]         f;
    reg  [ID_AW-1:0]    f_base;
    reg                 s1_valid;
    reg  [LEVEL_W-1:0]  s1_q;
    reg  [WA_W-1:0]     s1_a;
    reg  [W-1:0]        qword_r;
    // associative memory
    reg  [4:0]          c;
    reg  [PA_W-1:0]     c_base;
    reg                 am_valid;
    reg  [3:0]          am_c;
    reg  [13:0]         cdist [0:N_CLASS-1];
    // argmin
    reg  [4:0]          arg_k;
    reg  [13:0]         best, second;
    reg  [3:0]          best_idx;
    // learning
    reg                 pass_b;
    reg  [3:0]          upd_cls;
    reg                 upd_neg;
    reg  [2:0]          sel_r;
    reg  [STG_W-1:0]    acc_new_r;      // pipeline register of the learning datapath
    reg  [6:0]          pop_r;          // pipeline register of the popcount (distance path)
    reg                 pop_valid;
    reg  [3:0]          pop_c;

    genvar gi;
    generate
        for (gi = 0; gi < N_CLASS; gi = gi + 1) begin : g_dist
            assign dist_flat[gi*14 +: 14] = cdist[gi];
        end
    endgenerate

    // ------------------------------------------------------------------
    // LFSR
    // ------------------------------------------------------------------
    wire lfsr_bit;
    hdc_lfsr32 u_lfsr (.clk(clk), .load(lfsr_load), .seed(cfg_seed),
                       .en(state == S_IM), .bit_out(lfsr_bit));
    wire [W-1:0] im_wdata   = {lfsr_bit, im_sh[W-1:1]};
    wire         im_word_we = (state == S_IM) && (im_bit == W - 1);

    // ------------------------------------------------------------------
    // Address generation
    // ------------------------------------------------------------------
    wire [WA_W:0]    wt_sum = w + t[WA_W-1:0];
    wire [WA_W-1:0]  a_idx  = (wt_sum >= NW) ? (wt_sum - NW) : wt_sum[WA_W-1:0];   // (w + t) mod NW
    wire [PA_W-1:0]  upd_base = upd_cls * NW;
    wire [PA_W-1:0]  upd_addr = upd_base + w;

    wire in_idle = (state == S_IDLE);

    wire [ID_AW-1:0] id_raddr    = in_idle ? cmd_addr[ID_AW-1:0] : (f_base + a_idx);
    wire [WA_W-1:0]  l0_raddr    = in_idle ? cmd_addr[WA_W-1:0]  : a_idx;
    wire [WA_W-1:0]  q_raddr     = in_idle ? cmd_addr[WA_W-1:0]  : w;
    wire [PA_W-1:0]  proto_raddr = in_idle ? cmd_addr[PA_W-1:0]  : (c_base + w);
    wire [PA_W-1:0]  acc_raddr   = in_idle ? cmd_addr[PA_W-1:0]  : upd_addr;

    wire [W-1:0]     id_rdata, l0_rdata, q_rdata, proto_rdata;
    wire [STG_W-1:0] acc_rdata;

    // ------------------------------------------------------------------
    // Datapath
    // ------------------------------------------------------------------
    wire [W-1:0] bound;
    hdc_bind_permute #(.W(W), .LEVEL_W(LEVEL_W), .WA_W(WA_W), .K(K)) u_bind (
        .id_word(id_rdata), .l0_word(l0_rdata), .level(s1_q), .a(s1_a), .bound(bound));

    wire [W-1:0] q_word;
    hdc_bundle_word #(.W(W), .N_TERMS(N_TERMS), .CNT_W(CNT_W)) u_bundle (
        .clk(clk), .clear(state == S_ECLR), .add(s1_valid), .in(bound), .out(q_word));

    wire [6:0] pop;
    hdc_popcount #(.W(W)) u_pop (.in(qword_r ^ proto_rdata), .count(pop));

    wire [STG_W-1:0] acc_new;
    hdc_learn_word #(.W(W), .ACC_W(ACC_W)) u_learn (
        .acc_in(acc_rdata), .q(q_rdata), .negate(upd_neg), .shift(cfg_shift), .acc_out(acc_new));

    wire             host_acc_wr = in_idle && cmd_valid && (cmd_op == OP_ACC_WRITE);
    wire [STG_W-1:0] thr_in = in_idle ? stg_wdata : acc_new_r;
    wire [W-1:0]     thr_out;
    hdc_acc_threshold #(.W(W), .ACC_W(ACC_W)) u_thr (.acc(thr_in), .proto(thr_out));

    wire [W-1:0] tie_word;
    hdc_acc_threshold #(.W(W), .ACC_W(ACC_W)) u_tie (.acc({STG_W{1'b0}}), .proto(tie_word));

    // ------------------------------------------------------------------
    // Memories
    // ------------------------------------------------------------------
    wire in_mreset = (state == S_MRESET);
    wire in_uwr    = (state == S_UWR);

    hdc_ram_sdp #(.DW(W), .DEPTH(N_FEAT*NW), .AW(ID_AW)) u_id_ram (
        .clk(clk), .we(im_word_we && (im_entry < N_FEAT)), .waddr(im_addr), .wdata(im_wdata),
        .raddr(id_raddr), .rdata(id_rdata));

    hdc_ram_sdp #(.DW(W), .DEPTH(NW), .AW(WA_W)) u_l0_ram (
        .clk(clk), .we(im_word_we && (im_entry == N_FEAT)), .waddr(im_word), .wdata(im_wdata),
        .raddr(l0_raddr), .rdata(l0_rdata));

    hdc_ram_sdp #(.DW(W), .DEPTH(NW), .AW(WA_W)) u_q_ram (
        .clk(clk), .we(state == S_ETHR), .waddr(w), .wdata(q_word),
        .raddr(q_raddr), .rdata(q_rdata));

    wire             model_we    = in_mreset | in_uwr | host_acc_wr;
    wire [PA_W-1:0]  model_waddr = in_mreset ? mr_addr[PA_W-1:0] : in_uwr ? upd_addr : cmd_addr[PA_W-1:0];
    wire [STG_W-1:0] acc_wdata   = in_mreset ? {STG_W{1'b0}} : in_uwr ? acc_new_r : stg_wdata;
    wire [W-1:0]     proto_wdata = in_mreset ? tie_word : thr_out;

    hdc_ram_sdp #(.DW(STG_W), .DEPTH(N_CLASS*NW), .AW(PA_W)) u_acc_ram (
        .clk(clk), .we(model_we), .waddr(model_waddr), .wdata(acc_wdata),
        .raddr(acc_raddr), .rdata(acc_rdata));

    hdc_ram_sdp #(.DW(W), .DEPTH(N_CLASS*NW), .AW(PA_W)) u_proto_ram (
        .clk(clk), .we(model_we), .waddr(model_waddr), .wdata(proto_wdata),
        .raddr(proto_raddr), .rdata(proto_rdata));

    // ------------------------------------------------------------------
    // Control FSM
    // ------------------------------------------------------------------
    wire [13:0]      margin   = second - best;
    wire             label_ok = (label_r < N_CLASS);
    wire [13:0]      d_k      = cdist[arg_k[3:0]];
    integer i;

    always @(posedge clk) begin
        if (!rst_n) begin
            state <= S_BOOT;   boot <= 1'b1;      init_done <= 1'b0;  lfsr_load <= 1'b0;
            done <= 1'b0;      upd_pulse <= 1'b0; stg_rvalid <= 1'b0; stg_rdata <= {STG_W{1'b0}};
            s1_valid <= 1'b0;  am_valid <= 1'b0;  last_cycles <= 32'd0; cyc <= 32'd0;
            res_class <= 4'd0; res_best <= 14'd0; res_second <= 14'd0;
            im_sh <= {W{1'b0}}; im_bit <= 0; im_word <= 0; im_entry <= 0; im_addr <= 0;
            mr_addr <= 0; learn_r <= 1'b0; label_r <= 4'd0; w <= 0; n <= 0; t <= 0; f <= 0;
            f_base <= 0; s1_q <= 0; s1_a <= 0; qword_r <= 0; c <= 0; c_base <= 0; am_c <= 0;
            arg_k <= 0; best <= 14'h3FFF; second <= 14'h3FFF; best_idx <= 0;
            pass_b <= 1'b0; upd_cls <= 0; upd_neg <= 1'b0; sel_r <= 0; acc_new_r <= {STG_W{1'b0}};
            pop_r <= 7'd0; pop_valid <= 1'b0; pop_c <= 4'd0;
            for (i = 0; i < N_CLASS; i = i + 1) cdist[i] <= 14'd0;
        end else begin
            done       <= 1'b0;
            upd_pulse  <= 1'b0;
            stg_rvalid <= 1'b0;
            lfsr_load  <= 1'b0;
            cyc        <= cyc + 32'd1;

            // distance accumulation, one pipeline stage after the popcount:
            // RAM -> XOR -> popcount | register | -> adder (the unregistered path missed 100 MHz)
            pop_valid <= (state == S_AM) && am_valid;
            pop_r     <= pop;
            pop_c     <= am_c;
            if (pop_valid) cdist[pop_c] <= cdist[pop_c] + pop_r;

            case (state)
                // ---------------- power-up: item memory then model reset ----
                S_BOOT: begin
                    if (!lfsr_load) lfsr_load <= 1'b1;        // one-cycle load pulse
                    else begin
                        im_bit <= 0; im_word <= 0; im_entry <= 0; im_addr <= 0;
                        state  <= S_IM;
                    end
                end

                // ---------------- LFSR -> item memory (1 bit / clock) -------
                S_IM: begin
                    im_sh <= im_wdata;
                    if (im_bit == W - 1) begin
                        im_bit  <= 0;
                        im_addr <= im_addr + 1'b1;
                        if (im_word == NW - 1) begin
                            im_word  <= 0;
                            im_entry <= im_entry + 1'b1;
                            if (im_entry == N_FEAT) begin
                                if (boot) begin mr_addr <= 0; state <= S_MRESET; end
                                else state <= S_IDLE;
                            end
                        end else im_word <= im_word + 1'b1;
                    end else im_bit <= im_bit + 1'b1;
                end

                // ---------------- clear accumulators + prototypes ----------
                S_MRESET: begin
                    if (mr_addr == N_CLASS * NW - 1) begin
                        boot <= 1'b0; init_done <= 1'b1; state <= S_IDLE;
                    end
                    mr_addr <= mr_addr + 1'b1;
                end

                // ---------------- idle: commands or a new window -----------
                S_IDLE: begin
                    if (cmd_valid) begin
                        case (cmd_op)
                            OP_IM_INIT: begin
                                lfsr_load <= 1'b1;
                                im_bit <= 0; im_word <= 0; im_entry <= 0; im_addr <= 0;
                                state <= S_BOOT;              // boot==0: returns to IDLE after S_IM
                            end
                            OP_MODEL_RESET: begin mr_addr <= 0; state <= S_MRESET; end
                            OP_MEM_READ:    begin sel_r <= cmd_sel; state <= S_MRD; end
                            default: ;                         // OP_ACC_WRITE is combinational
                        endcase
                    end else if (start) begin
                        learn_r <= start_learn;
                        label_r <= start_label;
                        cyc     <= 32'd1;
                        w       <= 0;
                        for (i = 0; i < N_CLASS; i = i + 1) cdist[i] <= 14'd0;
                        state   <= S_ECLR;
                    end
                end

                S_MRD: begin
                    case (sel_r)
                        3'd0:    stg_rdata <= {{(STG_W-W){1'b0}}, proto_rdata};
                        3'd1:    stg_rdata <= acc_rdata;
                        3'd2:    stg_rdata <= {{(STG_W-W){1'b0}}, id_rdata};
                        3'd3:    stg_rdata <= {{(STG_W-W){1'b0}}, l0_rdata};
                        default: stg_rdata <= {{(STG_W-W){1'b0}}, q_rdata};
                    endcase
                    stg_rvalid <= 1'b1;
                    state      <= S_IDLE;
                end

                // ---------------- encode one word --------------------------
                S_ECLR: begin
                    n <= 0; t <= 0; f <= 0; f_base <= 0; s1_valid <= 1'b0;
                    state <= S_ERD;
                end

                S_ERD: begin                                   // issue item-memory reads
                    s1_valid <= 1'b1;
                    s1_q     <= levels_flat[n[TRM_W-1:0]*LEVEL_W +: LEVEL_W];
                    s1_a     <= a_idx;
                    n        <= n + 1'b1;
                    if (f == N_FEAT - 1) begin f <= 0; f_base <= 0; t <= t + 1'b1; end
                    else begin f <= f + 1'b1; f_base <= f_base + NW; end
                    if (n == N_TERMS - 1) state <= S_EFL;
                end

                S_EFL: begin                                   // last term is being added
                    s1_valid <= 1'b0;
                    state    <= S_ETHR;
                end

                S_ETHR: begin                                  // majority -> query word
                    qword_r  <= q_word;
                    c        <= 0;
                    c_base   <= 0;
                    am_valid <= 1'b0;
                    state    <= S_AM;
                end

                // ---------------- Hamming distance of this word ------------
                S_AM: begin
                    if (c != N_CLASS) begin
                        am_valid <= 1'b1;
                        am_c     <= c[3:0];
                        c        <= c + 1'b1;
                        c_base   <= c_base + NW;
                    end else begin
                        am_valid <= 1'b0;
                        if (w == NW - 1) begin
                            arg_k <= 0; best <= 14'h3FFF; second <= 14'h3FFF; best_idx <= 0;
                            state <= S_AMW;
                        end else begin
                            w     <= w + 1'b1;
                            state <= S_ECLR;
                        end
                    end
                end

                S_AMW: state <= S_ARG;                         // last registered popcount lands in cdist

                // ---------------- argmin + runner-up ------------------------
                S_ARG: begin
                    if (d_k < best) begin
                        second <= best; best <= d_k; best_idx <= arg_k[3:0];
                    end else if (d_k < second) begin
                        second <= d_k;
                    end
                    if (arg_k == N_CLASS - 1) state <= S_DEC;
                    arg_k <= arg_k + 1'b1;
                end

                // ---------------- decide whether / what to learn ------------
                S_DEC: begin
                    res_class  <= best_idx;
                    res_best   <= best;
                    res_second <= (N_CLASS == 1) ? best : second;
                    if (N_CLASS == 1) second <= best;
                    w       <= 0;
                    upd_cls <= label_r;
                    upd_neg <= 1'b0;
                    pass_b  <= 1'b0;
                    if (learn_r && label_ok) begin
                        if (!cfg_mode) state <= S_URD;                         // accumulate
                        else if (best_idx != label_r) begin                    // misprediction
                            pass_b <= 1'b1; state <= S_URD;
                        end else if ((N_CLASS == 1 ? 14'd0 : margin) < cfg_margin)
                            state <= S_URD;                                    // low-margin correct
                        else state <= S_DONE;
                    end else state <= S_DONE;
                end

                // ---------------- accumulator update pass -------------------
                // 3 cycles per word: read (URD) -> saturating add, registered (UCA) -> write (UWR).
                // The register splits RAM -> adder -> threshold -> RAM, which missed 100 MHz timing.
                S_URD: state <= S_UCA;                         // acc/q read data valid next cycle

                S_UCA: begin
                    acc_new_r <= acc_new;
                    state     <= S_UWR;
                end

                S_UWR: begin                                   // write acc + re-thresholded proto
                    if (w == NW - 1) begin
                        upd_pulse <= 1'b1;
                        w         <= 0;
                        if (pass_b) begin
                            pass_b  <= 1'b0;
                            upd_cls <= res_class;
                            upd_neg <= 1'b1;
                            state   <= S_URD;
                        end else state <= S_DONE;
                    end else begin
                        w     <= w + 1'b1;
                        state <= S_URD;
                    end
                end

                S_DONE: begin
                    done        <= 1'b1;
                    last_cycles <= cyc;
                    state       <= S_IDLE;
                end

                default: state <= S_IDLE;
            endcase
        end
    end
endmodule
