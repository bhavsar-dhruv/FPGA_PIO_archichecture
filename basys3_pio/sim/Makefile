# Simulates the Basys 3 wrapper + the PIO engine with Icarus and cocotb.
# Run in WSL:  cd /mnt/c/Users/siddh/Desktop/asic/fpga/basys3_pio/sim && make -B
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
FST ?= -fst
VERILOG_SOURCES = $(wildcard $(PWD)/../rtl/*.v) $(PWD)/../basys3_pio_top.v $(PWD)/../fpga_la.v \
                  $(PWD)/xilinx_stubs.v $(PWD)/tb_fpga.v
TOPLEVEL = tb_fpga
COCOTB_TEST_MODULES = test_fpga
include $(shell cocotb-config --makefiles)/Makefile.sim
