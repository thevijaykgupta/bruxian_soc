// ============================================================================
// tb_hdc_top.v  --  stimulus-file driven testbench for hdc_bruxism_top
//
// The Python side (src/p34hdc/hdc/rtl_sim.py) writes a stimulus script, runs
// this bench, and compares the transcript with the register-level software
// emulator (src/p34hdc/hdc/regmodel.py).  The bench itself is tool-agnostic.
//
// Stimulus file, one operation per line:
//   W <addr_hex> <data_hex>   AXI4-Lite write
//   R <addr_hex>              AXI4-Lite read      -> transcript "R <addr> <data>"
//   S <data_hex> <last>       AXI4-Stream beat on S_AXIS
//   Q                         wait until STATUS.ready (engine idle, no window in flight)
//   N <count>                 wait until <count> result beats have been received
//   E                         end of test
// Every M_AXIS beat is logged as "O <data_hex> <tlast>".
//
// Plusargs: +STIM=<file> +OUT=<file> +BP=1 (random back-pressure / valid gaps)
// ============================================================================
`timescale 1ns / 1ps

module tb_hdc_top;
    parameter D        = 2000;
    parameter W        = 40;
    parameter N_FEAT   = 8;
    parameter N_FRAMES = 4;
    parameter N_LEVELS = 16;
    parameter N_CLASS  = 2;
    parameter ACC_W    = 8;

    reg         clk = 1'b0;
    reg         rstn = 1'b0;
    always #5 clk = ~clk;                      // 100 MHz

    reg  [11:0] awaddr = 0;  reg awvalid = 0;  wire awready;
    reg  [31:0] wdata = 0;   reg wvalid = 0;   wire wready;
    wire [1:0]  bresp;       wire bvalid;      reg  bready = 0;
    reg  [11:0] araddr = 0;  reg arvalid = 0;  wire arready;
    wire [31:0] rdata;       wire [1:0] rresp; wire rvalid; reg rready = 0;
    reg  [31:0] s_tdata = 0; reg s_tvalid = 0; wire s_tready; reg s_tlast = 0;
    wire [31:0] m_tdata;     wire m_tvalid;    reg  m_tready = 1; wire m_tlast;
    wire        irq;

    hdc_bruxism_top #(
        .D(D), .W(W), .N_FEAT(N_FEAT), .N_FRAMES(N_FRAMES),
        .N_LEVELS(N_LEVELS), .N_CLASS(N_CLASS), .ACC_W(ACC_W)
    ) dut (
        .aclk(clk), .aresetn(rstn),
        .s_axi_awaddr(awaddr), .s_axi_awvalid(awvalid), .s_axi_awready(awready),
        .s_axi_wdata(wdata), .s_axi_wstrb(4'hF), .s_axi_wvalid(wvalid), .s_axi_wready(wready),
        .s_axi_bresp(bresp), .s_axi_bvalid(bvalid), .s_axi_bready(bready),
        .s_axi_araddr(araddr), .s_axi_arvalid(arvalid), .s_axi_arready(arready),
        .s_axi_rdata(rdata), .s_axi_rresp(rresp), .s_axi_rvalid(rvalid), .s_axi_rready(rready),
        .s_axis_tdata(s_tdata), .s_axis_tvalid(s_tvalid), .s_axis_tready(s_tready), .s_axis_tlast(s_tlast),
        .m_axis_tdata(m_tdata), .m_axis_tvalid(m_tvalid), .m_axis_tready(m_tready), .m_axis_tlast(m_tlast),
        .irq(irq)
    );

    integer fd_in, fd_out, r, bp, out_count, n_target, last_i;
    reg [8*8-1:0]    op;
    reg [8*512-1:0]  stim_file, out_file;
    reg [31:0]       a, dval, rd;
    reg [31:0]       prng = 32'hACE1F00D;

    // ---- pseudo-random back-pressure ----
    always @(posedge clk) begin
        prng <= {prng[30:0], prng[31] ^ prng[21] ^ prng[1] ^ prng[0]};
        m_tready <= bp ? (prng[3:0] != 4'h0 ? prng[5] | prng[9] : 1'b0) : 1'b1;
    end

    // ---- result monitor ----
    always @(posedge clk) begin
        if (rstn && m_tvalid && m_tready) begin
            $fdisplay(fd_out, "O %08h %0d", m_tdata, m_tlast);
            out_count = out_count + 1;
        end
    end

    task axi_write(input [11:0] addr, input [31:0] data);
        begin
            @(negedge clk);
            awaddr = addr; wdata = data; awvalid = 1'b1; wvalid = 1'b1; bready = 1'b1;
            @(posedge clk);
            while (!(awready && wready)) @(posedge clk);
            @(negedge clk);
            awvalid = 1'b0; wvalid = 1'b0;
            while (!bvalid) @(posedge clk);
            @(negedge clk);
            bready = 1'b0;
        end
    endtask

    task axi_read(input [11:0] addr, output [31:0] data);
        begin
            @(negedge clk);
            araddr = addr; arvalid = 1'b1; rready = 1'b1;
            @(posedge clk);
            while (!arready) @(posedge clk);
            @(negedge clk);
            arvalid = 1'b0;
            while (!rvalid) @(posedge clk);
            data = rdata;
            @(negedge clk);
            rready = 1'b0;
        end
    endtask

    task axis_send(input [31:0] data, input last);
        begin
            if (bp) repeat (prng[2:0]) @(posedge clk);
            @(negedge clk);
            s_tdata = data; s_tlast = last; s_tvalid = 1'b1;
            @(posedge clk);
            while (!s_tready) @(posedge clk);
            @(negedge clk);
            s_tvalid = 1'b0; s_tlast = 1'b0;
        end
    endtask

    initial begin
        bp = 0; out_count = 0;
        if (!$value$plusargs("STIM=%s", stim_file)) stim_file = "stim.txt";
        if (!$value$plusargs("OUT=%s", out_file))   out_file  = "out.txt";
        if (!$value$plusargs("BP=%d", bp))          bp = 0;
        fd_in  = $fopen(stim_file, "r");
        fd_out = $fopen(out_file, "w");
        if (fd_in == 0 || fd_out == 0) begin $display("TB ERROR: cannot open stimulus/output file"); $finish; end

        repeat (32) @(posedge clk);          // > 100 ns: outlasts the global set/reset of netlist simulation
        rstn = 1'b1;
        repeat (4) @(posedge clk);

        r = $fscanf(fd_in, "%s", op);
        while (r == 1 && op != "E") begin
            if (op == "W") begin
                r = $fscanf(fd_in, "%h %h", a, dval);
                axi_write(a[11:0], dval);
            end else if (op == "R") begin
                r = $fscanf(fd_in, "%h", a);
                axi_read(a[11:0], rd);
                $fdisplay(fd_out, "R %03h %08h", a[11:0], rd);
            end else if (op == "S") begin
                r = $fscanf(fd_in, "%h %d", dval, last_i);
                axis_send(dval, last_i[0]);
            end else if (op == "Q") begin
                rd = 32'd0;
                while (!rd[0]) axi_read(12'h004, rd);
            end else if (op == "N") begin
                r = $fscanf(fd_in, "%d", n_target);
                while (out_count < n_target) @(posedge clk);
            end else begin
                $display("TB ERROR: unknown op '%0s'", op);
                $finish;
            end
            r = $fscanf(fd_in, "%s", op);
        end
        repeat (4) @(posedge clk);
        $fdisplay(fd_out, "DONE %0d", out_count);
        $fclose(fd_out);
        $display("TB: completed, %0d result beats", out_count);
        $finish;
    end

    // ---- watchdog ----
    initial begin
        #2000000000;        // 2 s of simulated time
        $display("TB ERROR: watchdog timeout");
        $fdisplay(fd_out, "TIMEOUT");
        $fclose(fd_out);
        $finish;
    end
endmodule
