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

    // uio_in[0]   = start (pulse high for one clock)
    // uio_in[1]   = 0: serial engine, 1: parallel engine
    // uio_in[2]   = BYTE_SEL[0]
    // uio_in[4]   = 0: CRC-16/CCITT-FALSE, 1: CRC-32/MPEG-2
    // uio_in[5]   = BYTE_SEL[1] (CRC-32 mode only)
    // uio_out[3]  = busy (serial engine)
    //
    // CRC-16 mode: BYTE_SEL[0] selects CRC[7:0] (0) or CRC[15:8] (1); BYTE_SEL[1] unused.
    // CRC-32 mode: {BYTE_SEL[1],BYTE_SEL[0]} selects which of the 4 CRC bytes, LSB-first
    //              (00=CRC[7:0], 01=CRC[15:8], 10=CRC[23:16], 11=CRC[31:24]).

    localparam POLY16 = 16'h1021;
    localparam INIT16 = 16'hFFFF;
    localparam POLY32 = 32'h04C11DB7;
    localparam INIT32 = 32'hFFFFFFFF;

    wire width_sel = uio_in[4]; // 0=CRC16, 1=CRC32 -- only sampled at start, see width_s latch below

    // serial: 1 bit/clock, 8 clocks per byte, shared between both widths
    reg  [15:0] crc16_s;
    reg  [31:0] crc32_s;
    reg   [7:0] sreg;
    reg   [3:0] bitcnt;
    reg         width_s;   // latched width_sel for the in-flight byte, so a width change
                            // mid-byte can't corrupt one accumulator with the other's data
    wire        busy = (bitcnt != 4'd0);
    wire        fb16_s = crc16_s[15] ^ sreg[7];
    wire        fb32_s = crc32_s[31] ^ sreg[7];

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            crc16_s <= INIT16;
            crc32_s <= INIT32;
            sreg    <= 8'd0;
            bitcnt  <= 4'd0;
            width_s <= 1'b0;
        end else if (!busy && uio_in[0] && !uio_in[1]) begin
            sreg    <= ui_in;
            bitcnt  <= 4'd8;
            width_s <= width_sel;
        end else if (busy) begin
            if (!width_s)
                crc16_s <= {crc16_s[14:0], 1'b0} ^ (fb16_s ? POLY16 : 16'd0);
            else
                crc32_s <= {crc32_s[30:0], 1'b0} ^ (fb32_s ? POLY32 : 32'd0);
            sreg   <= {sreg[6:0], 1'b0};
            bitcnt <= bitcnt - 4'd1;
        end
    end

    // parallel: 8 bits/clock, one engine per width (single-cycle, no latch needed --
    // width_sel is consumed in the same cycle it's sampled)
    function [15:0] crc16_step;
        input [15:0] c;
        input  [7:0] d;
        integer i;
        reg [15:0] t;
        reg        fb;
        begin
            t = c;
            for (i = 7; i >= 0; i = i - 1) begin
                fb = t[15] ^ d[i];
                t  = {t[14:0], 1'b0} ^ (fb ? POLY16 : 16'd0);
            end
            crc16_step = t;
        end
    endfunction

    function [31:0] crc32_step;
        input [31:0] c;
        input  [7:0] d;
        integer i;
        reg [31:0] t;
        reg        fb;
        begin
            t = c;
            for (i = 7; i >= 0; i = i - 1) begin
                fb = t[31] ^ d[i];
                t  = {t[30:0], 1'b0} ^ (fb ? POLY32 : 32'd0);
            end
            crc32_step = t;
        end
    endfunction

    reg [15:0] crc16_p;
    reg [31:0] crc32_p;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            crc16_p <= INIT16;
            crc32_p <= INIT32;
        end else if (uio_in[0] && uio_in[1]) begin
            if (!width_sel)
                crc16_p <= crc16_step(crc16_p, ui_in);
            else
                crc32_p <= crc32_step(crc32_p, ui_in);
        end
    end

    // output mux
    wire [15:0] crc16_sel = uio_in[1] ? crc16_p : crc16_s;
    wire [31:0] crc32_sel = uio_in[1] ? crc32_p : crc32_s;
    wire  [1:0] byte_sel  = {uio_in[5], uio_in[2]};

    reg [7:0] uo_out_r;
    always @(*) begin
        if (!uio_in[4]) begin
            uo_out_r = byte_sel[0] ? crc16_sel[15:8] : crc16_sel[7:0];
        end else begin
            case (byte_sel)
                2'b00:   uo_out_r = crc32_sel[7:0];
                2'b01:   uo_out_r = crc32_sel[15:8];
                2'b10:   uo_out_r = crc32_sel[23:16];
                default: uo_out_r = crc32_sel[31:24];
            endcase
        end
    end
    assign uo_out = uo_out_r;

    assign uio_out = {4'b0, busy, 3'b0};
    assign uio_oe  = 8'b0000_1000;

    wire _unused = &{ena, uio_in[7:6], 1'b0};

endmodule
