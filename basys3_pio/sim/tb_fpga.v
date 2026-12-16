// Testbench wrapper for basys3_pio_top: models the board around the FPGA.
//   - pull-up resistors on JB (as the .xdc sets)
//   - loopback jumper: JC pin 1 (uo[0], UART TX) -> JXADC pin 1 (ui[3], UART RX)
//   - other JXADC pins pulled high
`default_nettype none
`timescale 1ns / 1ps

module tb_fpga ();
    initial begin
        $dumpfile("tb_fpga.fst");
        $dumpvars(0, tb_fpga);
    end

    reg        clk;
    reg        btnC;
    reg        JA_CS_N, JA_SCK, JA_MOSI;
    wire       JA_MISO;
    wire [7:0] JB;
    wire [6:0] JC;
    wire [4:0] JXADC;
    wire [15:0] led;
    reg         RsRx;          // laptop -> FPGA (logic analyzer commands)
    wire        RsTx;          // FPGA -> laptop (recording)
    initial RsRx = 1'b1;

    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : g_pu
            pullup (JB[i]);
        end
    endgenerate

    // loopback = 1: jumper JC pin 1 -> JXADC pin 1.
    // loopback = 0: an outside UART (the test drives ext_rx, like the ESP32's UART TX).
    reg loopback, ext_rx;
    reg echo;               // HC-SR04 ECHO (after the 5 V -> 3.3 V divider) on JXADC pin 2
    initial begin loopback = 1'b1; ext_rx = 1'b1; echo = 1'b0; end
    assign JXADC = {3'b111, echo, loopback ? JC[0] : ext_rx};

    // Small analyzer memory (64 samples) so the simulation stays fast
    basys3_pio_top #(.LA_DEPTH_LOG2(6)) dut (
        .clk(clk), .btnC(btnC),
        .JA_CS_N(JA_CS_N), .JA_SCK(JA_SCK), .JA_MOSI(JA_MOSI), .JA_MISO(JA_MISO),
        .JB(JB), .JC(JC), .JXADC(JXADC), .RsRx(RsRx), .RsTx(RsTx), .led(led)
    );
endmodule
