`timescale 1ns/1ns
// Pin-level SPI driver for the checked-in PIO engine. Each input line
// contains a byte count and a right-aligned SPI frame, or a timed pin drive.
module bench;
  reg clk=0, rst=0, cs=1, sck=0, mosi=0;
  reg [1:0] peer=1;
  wire [7:0] out;
  wire [7:0] other,oe;
  tt_um_SiddMadeUp_pio dut({3'b0,peer,mosi,sck,cs},out,8'hff,other,oe,1'b1,clk,rst);
  always #10 clk=~clk;
  always @(out[0]) if (rst) $display("edge %0d %b",$time,out[0]);
  integer n,i,fd;
  reg [39:0] data;
  reg [39:0] reply;
  reg recording=0;
  always @(cs or sck or mosi or out[7])
    if(recording) $display("spi %0d %b",$time,{cs,sck,mosi,out[7]});
  initial begin
    fd=$fopen("commands","r");
    #200 rst=1;
    #200;
    while ($fscanf(fd,"%d %h",n,data)==2) begin
      if(n<=0) begin
        peer=data[1:0];
        #(-n);
      end else begin
        if(data[8*n-1 -: 8]==6 && !recording) begin
          recording=1;
          $display("spi %0d %b",$time,{cs,sck,mosi,out[7]});
          #500;
        end
        reply=0;
        cs=0;
        #500;
        // Read MISO 100 ns AFTER the rising edge, like the real ESP32 (it reads ~80 ns late).
        // An ideal read just before the edge hid the MISO hold-time bug fixed in spi_host.v (17 Dec 2026).
        for(i=8*n-1;i>=0;i=i-1) begin
          mosi=data[i];
          #500;
          sck=1;
          #100 reply[i]=out[7];
          #400 sck=0;
        end
        #500 cs=1;
        #2000;
        if(data[8*n-1 -: 8]==6) $display("status %02h",reply[7:0]);
        if(data[8*n-1 -: 8]==5) $display("word %04h",reply[15:0]);
      end
    end
    $display("done %0d",$time);
    $finish;
  end
endmodule
