`default_nettype none

module tt_um_chongyaoo_crc (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

    // uio_in[0] = start (pulse high for one clock)
    // uio_in[1] = 0: serial engine, 1: parallel engine
    // uio_in[2] = 0: read CRC[7:0], 1: read CRC[15:8]
    // uio_out[3] = busy (serial engine)

    localparam POLY = 16'h1021;
    localparam INIT = 16'hFFFF;

    // serial: 1 bit/clock, 8 clocks per byte
    reg  [15:0] crc_s;
    reg   [7:0] sreg;
    reg   [3:0] bitcnt;
    wire        busy = (bitcnt != 4'd0);
    wire        fb_s = crc_s[15] ^ sreg[7];

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            crc_s  <= INIT;
            sreg   <= 8'd0;
            bitcnt <= 4'd0;
        end else if (!busy && uio_in[0] && !uio_in[1]) begin
            sreg   <= ui_in;
            bitcnt <= 4'd8;
        end else if (busy) begin
            crc_s  <= {crc_s[14:0], 1'b0} ^ (fb_s ? POLY : 16'd0);
            sreg   <= {sreg[6:0], 1'b0};
            bitcnt <= bitcnt - 4'd1;
        end
    end

    // parallel: 8 bits/clock 
    function [15:0] crc8_step;
        input [15:0] c;
        input  [7:0] d;
        integer i;
        reg [15:0] t;
        reg        fb;
        begin
            t = c;
            for (i = 7; i >= 0; i = i - 1) begin
                fb = t[15] ^ d[i];
                t  = {t[14:0], 1'b0} ^ (fb ? POLY : 16'd0);
            end
            crc8_step = t;
        end
    endfunction

    reg [15:0] crc_p;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            crc_p <= INIT;
        else if (uio_in[0] && uio_in[1])
            crc_p <= crc8_step(crc_p, ui_in);
    end

    // output mux 
    wire [15:0] crc_sel = uio_in[1] ? crc_p : crc_s;

    assign uo_out  = uio_in[2] ? crc_sel[15:8] : crc_sel[7:0];
    assign uio_out = {4'b0, busy, 3'b0};
    assign uio_oe  = 8'b0000_1000;

    wire _unused = &{ena, uio_in[7:3], 1'b0};

endmodule