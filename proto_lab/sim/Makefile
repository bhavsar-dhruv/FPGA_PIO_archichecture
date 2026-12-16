# Protocol cards on the real engine RTL (Icarus + cocotb). Run in WSL:
#   cd /mnt/c/Users/siddh/Desktop/asic/fpga/proto_lab/sim && make PROTO=p12_quadrature
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
RTL := $(HOME)/asic/PIO_architecture
VERILOG_SOURCES = $(addprefix $(RTL)/src/,tt_um_SiddMadeUp_pio.v spi_host.v prog_mem.v pio_sm.v pio_pins.v fifo.v) \
                  $(RTL)/test/tb.v
TOPLEVEL = tb
COCOTB_TEST_MODULES = test_proto
export PROTO
include $(shell cocotb-config --makefiles)/Makefile.sim
