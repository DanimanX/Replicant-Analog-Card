// Board-side functional test. One aligned four-word region per chip.
// Exercises DQM through A[12:11], complementary CS and CL2 read alignment.
`timescale 1ps/1ps
module tb_sdram;
    bit clk, reset_n, wr_req;
    logic ready, cs, ras, cas, we, cke, oe, wr_ack;
    logic [1:0] wr_be;
    logic [12:0] addr;
    logic [25:0] wr_addr;
    logic [15:0] wr_data, q, d;
    logic [7:0] req, ack;
    logic [7:0][25:0] rd_addr;
    logic [7:0][63:0] data;
    logic [15:0] mem [0:1][0:3];
    logic [1:0] valid;
    logic [15:0] pipe [0:1];
    int delay_ps;
    int refresh [0:1];

    always #6250 clk = ~clk;
    m2_sdram #(.NP(8), .DUAL(1), .COL_BITS(10), .ROW_BITS(13), .BA_BITS(2),
        .INIT_NOP(16000), .T_REFI(550), .MASK_ON_A(1)) dut (
        .clk(clk), .rst_n(reset_n), .ready(ready), .rd_lat_sel(3'd3),
        .sd_cke(cke), .sd_cs_n(cs), .sd_ras_n(ras), .sd_cas_n(cas),
        .sd_we_n(we), .sd_a(addr), .sd_ba(), .sd_dqm(), .sd_dq_oe(oe),
        .sd_dq_o(q), .sd_dq_i(d), .wr_req(wr_req), .wr_addr(wr_addr),
        .wr_din(wr_data), .wr_be(wr_be), .wr_ack(wr_ack), .p_req(req),
        .p_we('0), .p_addr(rd_addr), .p_din('0), .p_be('0), .p_dout(data),
        .p_ack(ack), .p_long('0), .p_lo(), .dbg_req(), .dbg_grant());

    // Sample commands on the forwarded edge. The delay includes clock and
    // data propagation, SDRAM access and the FPGA input path.
    always @(posedge clk) begin
        #8281;
        d <= #(delay_ps) valid[1] ? pipe[1] : 16'hdead;
        pipe[1] <= pipe[0];
        valid <= {valid[0],1'b0};
        if (cke) case ({ras,cas,we})
            3'b001: refresh[cs]++;
            3'b100: begin
                if (!oe) $fatal(1, "WRITE without DQ enable");
                if (!addr[11]) mem[cs][addr[1:0]][7:0] = q[7:0];
                if (!addr[12]) mem[cs][addr[1:0]][15:8] = q[15:8];
            end
            3'b101: begin
                if (addr[12:11] != 0 || oe) $fatal(1, "masked or contended READ");
                pipe[0] <= mem[cs][addr[1:0]];
                valid[0] <= 1;
            end
            default: ;
        endcase
    end

    task automatic write_word(input bit chip, input logic [1:0] col,
                              input logic [15:0] word, input logic [1:0] mask);
        @(negedge clk);
        wr_data = word;
        wr_be = mask;
        wr_addr = {chip,23'b0,col};
        wr_req = 1;
        @(negedge clk);
        wr_req = 0;
        wait (wr_ack);
        wait (!wr_ack);
    endtask

    task automatic read_four(input bit chip, input logic [63:0] expected);
        @(negedge clk);
        rd_addr[0] = {chip,25'b0};
        req[0] = 1;
        @(negedge clk);
        req = 0;
        wait (ack[0]);
        if (data[0] !== expected) $fatal(1,"chip %b got %h expected %h",chip,data[0],expected);
        wait (!ack[0]);
    endtask

    initial begin
        if (!$value$plusargs("delay=%d",delay_ps)) delay_ps = 11000;
        repeat (8) @(negedge clk);
        reset_n = 1;
        wait (ready);
        for (int i=0; i<4; i++) begin
            write_word(0,i[1:0],16'h1200+i[15:0],3);
            write_word(1,i[1:0],16'h3400+i[15:0],3);
        end
        write_word(0,1,16'ha5bc,1);
        write_word(1,2,16'hdeaf,2);
        refresh[0] = 0;
        refresh[1] = 0;
        repeat (1200) @(negedge clk);
        if (refresh[0]<2 || refresh[1]<2) $fatal(1,"refresh missing");
        read_four(0,64'h1203120212bc1200);
        read_four(1,64'h3403de0234013400);
        $display("PASS: dual SDRAM, byte masks, refresh, burst alignment, delay=%0d ps",delay_ps);
        $finish;
    end
    initial #400000000 $fatal(1,"timeout");
endmodule
