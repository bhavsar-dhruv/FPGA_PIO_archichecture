# build.tcl: build the PIO engine for the Basys 3 (no Vivado project needed).
# In the Vivado Tcl console:
#   cd C:/Users/siddh/Desktop/asic/fpga/basys3_pio
#   source build.tcl

set dir [file dirname [file normalize [info script]]]
set out $dir/out
file mkdir $out

read_verilog [glob $dir/rtl/*.v]
read_verilog $dir/basys3_pio_top.v
read_verilog $dir/fpga_la.v
read_xdc     $dir/basys3_pio.xdc

synth_design -top basys3_pio_top -part xc7a35tcpg236-1
opt_design
place_design
route_design

report_utilization    -file $out/utilization.rpt
report_timing_summary -file $out/timing.rpt

# Stop if timing failed: a bitstream that misses timing can behave randomly
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
puts "Worst setup slack (WNS): $wns ns"
if {$wns < 0} {
    error "Timing FAILED (WNS = $wns ns). See out/timing.rpt"
}

write_bitstream -force $out/basys3_pio.bit
puts "Bitstream: $out/basys3_pio.bit"
