# Protocol cards on the real engine RTL (Icarus + cocotb). Run in WSL:
#   cd /mnt/c/Users/siddh/Desktop/asic/fpga/proto_lab/sim && make PROTO=p12_quadrature
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
# Default to the exact sources used for the FPGA. RTL=/path/to/PIO_architecture
# still selects an external source tree for comparisons.
ENGINE_DIR ?= $(if $(RTL),$(RTL)/src,$(abspath ../../basys3_pio/rtl))
VERILOG_SOURCES = $(addprefix $(ENGINE_DIR)/,tt_um_SiddMadeUp_pio.v spi_host.v prog_mem.v pio_sm.v pio_pins.v fifo.v) \
                  $(abspath tb.v)
TOPLEVEL = tb
COCOTB_TEST_MODULES = test_proto
export PROTO
include $(shell cocotb-config --makefiles)/Makefile.sim
