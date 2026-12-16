// basys3_board_test.v
// A quick self-test for the Digilent Basys 3 (Artix-7 XC7A35T).
//
// What you should see after programming:
//   - LED 0..14 follow switches 0..14.
//   - LED 15 blinks once per second (the 100 MHz clock works).
//   - The 7-segment display counts up in hex, 10 steps per second.
//   - Hold btnU (up):     all segments and dots light ("8.8.8.8."), display test.
//   - Hold btnD (down):   the counter freezes.
//   - Press btnC (centre): the counter goes back to 0000.

`default_nettype none

// FPGA style: registers get their start value from the bitstream ("reg x = 0;"),
// so no reset is needed here. (The ASIC design must use a real reset instead.)
/* verilator lint_off PROCASSINIT */

module basys3_board_test (
    input  wire        clk,      // 100 MHz
    input  wire [15:0] sw,
    input  wire        btnC,
    input  wire        btnU,
    input  wire        btnD,
    output wire [15:0] led,
    output reg  [6:0]  seg,      // active low, seg[0] = segment A ... seg[6] = segment G
    output wire        dp,       // active low
    output reg  [3:0]  an        // active low digit enables, an[0] = rightmost digit
);

    // ------------------------------------------------------------------
    // Synchronise the buttons (they are not related to the clock)
    // ------------------------------------------------------------------
    reg [2:0] b1 = 3'b000, b2 = 3'b000;
    always @(posedge clk) begin
        b1 <= {btnC, btnU, btnD};
        b2 <= b1;
    end
    wire reset_cnt = b2[2];
    wire all_on    = b2[1];
    wire freeze    = b2[0];

    // ------------------------------------------------------------------
    // 1 Hz blink: toggle every 50,000,000 clocks
    // ------------------------------------------------------------------
    reg [25:0] blink_cnt = 26'd0;
    reg        blink     = 1'b0;
    always @(posedge clk) begin
        if (blink_cnt == 26'd49_999_999) begin
            blink_cnt <= 26'd0;
            blink     <= ~blink;
        end else begin
            blink_cnt <= blink_cnt + 26'd1;
        end
    end

    assign led = {blink, sw[14:0]};
    wire _unused = sw[15];          // LED 15 is the blink light, so switch 15 is not used

    // ------------------------------------------------------------------
    // 10 Hz counter shown on the display
    // ------------------------------------------------------------------
    reg [23:0] tick_cnt = 24'd0;
    reg [15:0] value    = 16'd0;
    always @(posedge clk) begin
        if (tick_cnt == 24'd9_999_999) tick_cnt <= 24'd0;
        else                            tick_cnt <= tick_cnt + 24'd1;

        if (reset_cnt)
            value <= 16'd0;
        else if (tick_cnt == 24'd9_999_999 && !freeze)
            value <= value + 16'd1;
    end

    // ------------------------------------------------------------------
    // Display multiplexing: one digit at a time, about 380 Hz per digit
    // ------------------------------------------------------------------
    reg [17:0] refresh = 18'd0;
    always @(posedge clk) refresh <= refresh + 18'd1;
    wire [1:0] digit = refresh[17:16];

    reg [3:0] nibble;
    always @(*) begin
        case (digit)
            2'd0: begin an = 4'b1110; nibble = value[3:0];   end
            2'd1: begin an = 4'b1101; nibble = value[7:4];   end
            2'd2: begin an = 4'b1011; nibble = value[11:8];  end
            default: begin an = 4'b0111; nibble = value[15:12]; end
        endcase
    end

    // Hex to 7 segments (active low), bit order {G,F,E,D,C,B,A}
    always @(*) begin
        if (all_on) begin
            seg = 7'b0000000;
        end else begin
            case (nibble)
                4'h0: seg = 7'b1000000;
                4'h1: seg = 7'b1111001;
                4'h2: seg = 7'b0100100;
                4'h3: seg = 7'b0110000;
                4'h4: seg = 7'b0011001;
                4'h5: seg = 7'b0010010;
                4'h6: seg = 7'b0000010;
                4'h7: seg = 7'b1111000;
                4'h8: seg = 7'b0000000;
                4'h9: seg = 7'b0010000;
                4'hA: seg = 7'b0001000;
                4'hB: seg = 7'b0000011;
                4'hC: seg = 7'b1000110;
                4'hD: seg = 7'b0100001;
                4'hE: seg = 7'b0000110;
                default: seg = 7'b0001110;   // F
            endcase
        end
    end

    assign dp = all_on ? 1'b0 : 1'b1;

endmodule
