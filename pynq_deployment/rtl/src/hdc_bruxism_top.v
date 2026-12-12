// ============================================================================
// hdc_bruxism_top.v  --  AXI4-Lite + AXI4-Stream wrapper of the HDC engine
//
//   S_AXI   (AXI4-Lite, 32-bit) : control / status / model read-back + restore
//   S_AXIS  (AXI4-Stream, 32-bit): feature windows from the PS (AXI-DMA MM2S)
//   M_AXIS  (AXI4-Stream, 32-bit): one result beat per window (AXI-DMA S2MM)
//   irq                          : level interrupt, result pending (optional)
//
// ---------------- S_AXIS window format (1 + LVL_BEATS beats) ----------------
//   beat 0 (header) : [0]    learn  (1 = labelled training window)
//                     [11:8] label  (class index, used only when learn = 1)
//   beat 1..        : LPB = 32/LEVEL_W levels per beat, LSB first;
//                     level of term n = t*N_FEAT + f is in beat 1 + n/LPB at
//                     bits [(n%LPB)*LEVEL_W +: LEVEL_W].
//   Window boundaries are counted, not taken from TLAST.  TLAST on the final
//   beat of a window is copied to the TLAST of its result beat, so a batch of
//   B windows sent as one DMA transfer returns as one B-beat DMA transfer.
//
// ---------------- M_AXIS result beat ----------------------------------------
//   [31:28] predicted class   [27:14] second-best distance   [13:0] best distance
//   (prediction is made BEFORE any learning update of the same window)
//
// ---------------- Register map (see docs/REGISTER_MAP.md) -------------------
//   0x00 CTRL       RW  [0] learn_en  [1] learn_mode (0 accumulate, 1 error-driven)
//                       [6:4] learn_shift (step = 1<<shift)  [8] irq_en
//   0x04 STATUS     RO  [0] ready [1] busy [2] init_done [3] result_pending
//                       [4] frame_err (sticky) [5] cmd_err (sticky) [9:8] rx_state
//   0x08 CMD        WO  1 IM_INIT  2 MODEL_RESET  3 MEM_READ  4 ACC_WRITE
//                       5 CLEAR_STATS  6 IRQ_ACK
//   0x0C SEED       RW  LFSR seed used by IM_INIT (reset value = DEFAULT_SEED)
//   0x10 MEM_SEL    RW  [2:0] 0 proto 1 acc 2 item-ID 3 item-L0 4 query
//   0x14 MEM_ADDR   RW  [15:0] word address (class*NW + w, or feature*NW + w)
//   0x18 MARGIN_THR RW  [13:0] error-driven mode: also learn if margin < thr
//   0x1C RESULT     RO  last result beat
//   0x20 N_WINDOWS  RO  windows processed since CLEAR_STATS
//   0x24 N_UPDATES  RO  class-accumulator update passes since CLEAR_STATS
//   0x28 LAST_CYCLES RO clock cycles spent on the last window (latency probe)
//   0x30 PARAM0     RO  [15:0] D  [23:16] W  [31:24] ACC_W
//   0x34 PARAM1     RO  [7:0] N_FEAT [15:8] N_FRAMES [20:16] N_CLASS [28:24] N_LEVELS
//   0x38 VERSION    RO  0x48444331 ("HDC1")
//   0x40+4c DIST[c] RO  Hamming distance of the last window to class c (c < 8)
//   0x100+4i STG[i] RW  staging words for MEM_READ / ACC_WRITE (LSW first)
// ============================================================================
`timescale 1ns / 1ps

module hdc_bruxism_top #(
    parameter D            = 2000,
    parameter W            = 40,
    parameter N_FEAT       = 8,
    parameter N_FRAMES     = 4,
    parameter N_LEVELS     = 16,
    parameter N_CLASS      = 2,
    parameter ACC_W        = 8,
    parameter DEFAULT_SEED = 32'h1D872B41
) (
    // Vivado IP-integrator interface hints (ignored by simulators)
    (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 aclk CLK" *)
    (* X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF s_axi:s_axis:m_axis, ASSOCIATED_RESET aresetn" *)
    input  wire        aclk,
    (* X_INTERFACE_INFO = "xilinx.com:signal:reset:1.0 aresetn RST" *)
    (* X_INTERFACE_PARAMETER = "POLARITY ACTIVE_LOW" *)
    input  wire        aresetn,

    // AXI4-Lite slave
    input  wire [11:0] s_axi_awaddr,
    input  wire        s_axi_awvalid,
    output reg         s_axi_awready,
    input  wire [31:0] s_axi_wdata,
    input  wire [3:0]  s_axi_wstrb,
    input  wire        s_axi_wvalid,
    output reg         s_axi_wready,
    output wire [1:0]  s_axi_bresp,
    output reg         s_axi_bvalid,
    input  wire        s_axi_bready,
    input  wire [11:0] s_axi_araddr,
    input  wire        s_axi_arvalid,
    output reg         s_axi_arready,
    output reg  [31:0] s_axi_rdata,
    output wire [1:0]  s_axi_rresp,
    output reg         s_axi_rvalid,
    input  wire        s_axi_rready,

    // AXI4-Stream slave: windows in
    input  wire [31:0] s_axis_tdata,
    input  wire        s_axis_tvalid,
    output wire        s_axis_tready,
    input  wire        s_axis_tlast,

    // AXI4-Stream master: results out
    output reg  [31:0] m_axis_tdata,
    output reg         m_axis_tvalid,
    input  wire        m_axis_tready,
    output reg         m_axis_tlast,

    (* X_INTERFACE_INFO = "xilinx.com:signal:interrupt:1.0 irq INTERRUPT" *)
    (* X_INTERFACE_PARAMETER = "SENSITIVITY LEVEL_HIGH" *)
    output wire        irq
);
    localparam N_TERMS   = N_FEAT * N_FRAMES;
    localparam LEVEL_W   = $clog2(N_LEVELS);
    localparam LPB       = 32 / LEVEL_W;
    localparam LVL_BEATS = (N_TERMS + LPB - 1) / LPB;
    localparam STG_W     = W * ACC_W;
    localparam STG_WORDS = (STG_W + 31) / 32;
    localparam NW        = D / W;

    assign s_axi_bresp = 2'b00;
    assign s_axi_rresp = 2'b00;

    // ------------------------------------------------------------------
    // Registers
    // ------------------------------------------------------------------
    reg         learn_en;
    reg         learn_mode;
    reg  [2:0]  learn_shift;
    reg         irq_en;
    reg  [31:0] seed;
    reg  [2:0]  mem_sel;
    reg  [15:0] mem_addr;
    reg  [13:0] margin_thr;
    reg  [31:0] result;
    reg  [31:0] n_windows;
    reg  [31:0] n_updates;
    reg         result_pending;
    reg         frame_err;
    reg         cmd_err;
    reg  [STG_WORDS*32-1:0] stg;

    reg         cmd_valid;
    reg  [2:0]  cmd_op;

    // ------------------------------------------------------------------
    // Core
    // ------------------------------------------------------------------
    reg  [N_TERMS*LEVEL_W-1:0] levels_flat;
    reg         hdr_learn;
    reg  [3:0]  hdr_label;
    wire        core_start_ready, core_cmd_ready, core_idle, core_init_done, core_done, core_upd;
    wire [3:0]  core_class;
    wire [13:0] core_best, core_second;
    wire [N_CLASS*14-1:0] core_dist;
    wire [STG_W-1:0] core_stg_rdata;
    wire        core_stg_rvalid;
    wire [31:0] core_cycles;

    localparam [1:0] R_HDR = 2'd0, R_LVL = 2'd1, R_START = 2'd2, R_RUN = 2'd3;
    reg  [1:0]  rx_state;
    wire        core_start = (rx_state == R_START);

    hdc_bruxism_core #(
        .D(D), .W(W), .N_FEAT(N_FEAT), .N_FRAMES(N_FRAMES),
        .N_LEVELS(N_LEVELS), .N_CLASS(N_CLASS), .ACC_W(ACC_W)
    ) u_core (
        .clk(aclk), .rst_n(aresetn),
        .levels_flat(levels_flat),
        .start(core_start), .start_ready(core_start_ready),
        .start_learn(hdr_learn & learn_en), .start_label(hdr_label),
        .cfg_mode(learn_mode), .cfg_shift(learn_shift), .cfg_margin(margin_thr), .cfg_seed(seed),
        .cmd_valid(cmd_valid), .cmd_ready(core_cmd_ready), .cmd_op(cmd_op),
        .cmd_sel(mem_sel), .cmd_addr(mem_addr),
        .stg_wdata(stg[STG_W-1:0]), .stg_rdata(core_stg_rdata), .stg_rvalid(core_stg_rvalid),
        .idle(core_idle), .init_done(core_init_done),
        .done(core_done), .res_class(core_class), .res_best(core_best), .res_second(core_second),
        .dist_flat(core_dist), .upd_pulse(core_upd), .last_cycles(core_cycles)
    );

    wire ready = core_idle & core_init_done & (rx_state == R_HDR) & ~m_axis_tvalid;
    assign irq = irq_en & result_pending;

    // ------------------------------------------------------------------
    // Stream receive / result transmit
    // ------------------------------------------------------------------
    reg [15:0] beat;
    reg        last_r;
    assign s_axis_tready = core_init_done &&
                           (((rx_state == R_HDR) && !m_axis_tvalid) || (rx_state == R_LVL));
    wire rx_fire = s_axis_tvalid & s_axis_tready;
    integer j;

    // ------------------------------------------------------------------
    // AXI4-Lite
    // ------------------------------------------------------------------
    wire wr_fire = s_axi_awvalid & s_axi_wvalid & s_axi_awready & s_axi_wready;
    wire rd_fire = s_axi_arvalid & s_axi_arready;
    wire [11:0] wa = {s_axi_awaddr[11:2], 2'b00};
    wire [11:0] ra = {s_axi_araddr[11:2], 2'b00};
    wire [9:0]  stg_widx = (wa - 12'h100) >> 2;
    wire [9:0]  stg_ridx = (ra - 12'h100) >> 2;
    wire [9:0]  dist_idx = (ra - 12'h040) >> 2;

    reg [31:0] rd_mux;
    always @(*) begin
        rd_mux = 32'd0;
        if (ra >= 12'h100) begin
            if (stg_ridx < STG_WORDS) rd_mux = stg[stg_ridx*32 +: 32];
        end else if (ra >= 12'h040 && ra < 12'h060) begin
            if (dist_idx < N_CLASS) rd_mux = {18'd0, core_dist[dist_idx*14 +: 14]};
        end else begin
            case (ra)
                12'h000: rd_mux = {23'd0, irq_en, 1'b0, learn_shift, 2'b00, learn_mode, learn_en};
                12'h004: rd_mux = {22'd0, rx_state, 2'b00, cmd_err, frame_err, result_pending,
                                   core_init_done, ~core_idle, ready};
                12'h00C: rd_mux = seed;
                12'h010: rd_mux = {29'd0, mem_sel};
                12'h014: rd_mux = {16'd0, mem_addr};
                12'h018: rd_mux = {18'd0, margin_thr};
                12'h01C: rd_mux = result;
                12'h020: rd_mux = n_windows;
                12'h024: rd_mux = n_updates;
                12'h028: rd_mux = core_cycles;
                12'h030: rd_mux = (ACC_W << 24) | (W << 16) | D;
                12'h034: rd_mux = (N_LEVELS << 24) | (N_CLASS << 16) | (N_FRAMES << 8) | N_FEAT;
                12'h038: rd_mux = 32'h48444331;
                default: rd_mux = 32'd0;
            endcase
        end
    end

    always @(posedge aclk) begin
        if (!aresetn) begin
            s_axi_awready <= 1'b0; s_axi_wready <= 1'b0; s_axi_bvalid <= 1'b0;
            s_axi_arready <= 1'b0; s_axi_rvalid <= 1'b0; s_axi_rdata <= 32'd0;
            learn_en <= 1'b0; learn_mode <= 1'b0; learn_shift <= 3'd0; irq_en <= 1'b0;
            seed <= DEFAULT_SEED; mem_sel <= 3'd0; mem_addr <= 16'd0; margin_thr <= 14'd0;
            result <= 32'd0; n_windows <= 32'd0; n_updates <= 32'd0;
            result_pending <= 1'b0; frame_err <= 1'b0; cmd_err <= 1'b0;
            stg <= {(STG_WORDS*32){1'b0}};
            cmd_valid <= 1'b0; cmd_op <= 3'd0;
            rx_state <= R_HDR; beat <= 16'd0; last_r <= 1'b0;
            hdr_learn <= 1'b0; hdr_label <= 4'd0; levels_flat <= {(N_TERMS*LEVEL_W){1'b0}};
            m_axis_tvalid <= 1'b0; m_axis_tdata <= 32'd0; m_axis_tlast <= 1'b0;
        end else begin
            cmd_valid <= 1'b0;

            // ---------------- write channel ----------------
            if (s_axi_awvalid && s_axi_wvalid && !s_axi_awready && !s_axi_bvalid) begin
                s_axi_awready <= 1'b1; s_axi_wready <= 1'b1;
            end else begin
                s_axi_awready <= 1'b0; s_axi_wready <= 1'b0;
            end
            if (wr_fire) s_axi_bvalid <= 1'b1;
            else if (s_axi_bvalid && s_axi_bready) s_axi_bvalid <= 1'b0;

            // ---------------- read channel -----------------
            if (s_axi_arvalid && !s_axi_arready && !s_axi_rvalid) s_axi_arready <= 1'b1;
            else s_axi_arready <= 1'b0;
            if (rd_fire) begin s_axi_rdata <= rd_mux; s_axi_rvalid <= 1'b1; end
            else if (s_axi_rvalid && s_axi_rready) s_axi_rvalid <= 1'b0;

            // ---------------- core -> registers ------------
            if (core_stg_rvalid) begin
                stg <= {(STG_WORDS*32){1'b0}};
                stg[STG_W-1:0] <= core_stg_rdata;
            end
            if (core_upd) n_updates <= n_updates + 32'd1;

            // ---------------- register writes --------------
            if (wr_fire) begin
                if (wa >= 12'h100) begin
                    if (stg_widx < STG_WORDS) stg[stg_widx*32 +: 32] <= s_axi_wdata;
                end else begin
                    case (wa)
                        12'h000: begin
                            learn_en    <= s_axi_wdata[0];
                            learn_mode  <= s_axi_wdata[1];
                            learn_shift <= s_axi_wdata[6:4];
                            irq_en      <= s_axi_wdata[8];
                        end
                        12'h008: begin
                            case (s_axi_wdata[2:0])
                                3'd1, 3'd2, 3'd3, 3'd4: begin
                                    // core commands need an idle engine and no window in flight
                                    if (core_cmd_ready && (rx_state == R_HDR || rx_state == R_LVL)) begin
                                        cmd_valid <= 1'b1; cmd_op <= s_axi_wdata[2:0];
                                    end else cmd_err <= 1'b1;
                                end
                                3'd5: begin
                                    n_windows <= 32'd0; n_updates <= 32'd0;
                                    frame_err <= 1'b0;  cmd_err <= 1'b0;
                                end
                                3'd6: result_pending <= 1'b0;
                                default: ;
                            endcase
                        end
                        12'h00C: seed       <= s_axi_wdata;
                        12'h010: mem_sel    <= s_axi_wdata[2:0];
                        12'h014: mem_addr   <= s_axi_wdata[15:0];
                        12'h018: margin_thr <= s_axi_wdata[13:0];
                        default: ;
                    endcase
                end
            end

            // ---------------- stream FSM -------------------
            case (rx_state)
                R_HDR: if (rx_fire) begin
                    hdr_learn <= s_axis_tdata[0];
                    hdr_label <= s_axis_tdata[11:8];
                    beat      <= 16'd0;
                    if (s_axis_tlast) frame_err <= 1'b1;        // TLAST before the levels
                    rx_state  <= R_LVL;
                end
                R_LVL: if (rx_fire) begin
                    for (j = 0; j < LPB; j = j + 1)
                        if (beat * LPB + j < N_TERMS)
                            levels_flat[(beat*LPB + j)*LEVEL_W +: LEVEL_W] <= s_axis_tdata[j*LEVEL_W +: LEVEL_W];
                    if (beat == LVL_BEATS - 1) begin
                        last_r   <= s_axis_tlast;
                        rx_state <= R_START;
                    end else begin
                        if (s_axis_tlast) frame_err <= 1'b1;    // TLAST inside a window
                        beat <= beat + 16'd1;
                    end
                end
                R_START: if (core_start_ready) rx_state <= R_RUN;   // start accepted this cycle
                R_RUN: if (core_done) begin
                    m_axis_tdata   <= {core_class, core_second, core_best};
                    m_axis_tlast   <= last_r;
                    m_axis_tvalid  <= 1'b1;
                    result         <= {core_class, core_second, core_best};
                    n_windows      <= n_windows + 32'd1;
                    result_pending <= 1'b1;
                    rx_state       <= R_HDR;
                end
                default: rx_state <= R_HDR;
            endcase

            if (m_axis_tvalid && m_axis_tready) begin
                m_axis_tvalid <= 1'b0;
                m_axis_tlast  <= 1'b0;
            end
        end
    end
endmodule
