# build.tcl: build the Basys 3 board test without a Vivado project.
# In the Vivado Tcl console:
#   cd C:/Users/siddh/Desktop/asic/fpga/basys3_board_test
#   source build.tcl

set dir [file dirname [file normalize [info script]]]
set out $dir/out
file mkdir $out

read_verilog $dir/basys3_board_test.v
read_xdc     $dir/basys3_board_test.xdc

synth_design -top basys3_board_test -part xc7a35tcpg236-1
opt_design
place_design
route_design

report_utilization    -file $out/utilization.rpt
report_timing_summary -file $out/timing.rpt
write_bitstream -force $out/basys3_board_test.bit

puts "Bitstream: $out/basys3_board_test.bit"
