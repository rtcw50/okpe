SIM ?= verilator
TOPLEVEL_LANG ?= verilog

PWD := $(shell pwd)
SRC_DIR := $(PWD)/../../src

VERILOG_SOURCES += $(SRC_DIR)/okpe_core.sv
VERILOG_SOURCES += $(SRC_DIR)/tt_host_bridge.sv
VERILOG_SOURCES += $(SRC_DIR)/tt_um_okpe.sv
VERILOG_SOURCES += $(PWD)/tb.sv

TOPLEVEL = tb
# Add all protocol test subdirectories to PYTHONPATH
export PYTHONPATH := $(PWD):$(PWD)/sanity:$(PWD)/generic:$(PWD)/spi:$(PWD)/i2c:$(PWD)/uart:$(PWD)/jtag:$(PYTHONPATH)

MODULE = cocotb_sanity,cocotb_generic_1,cocotb_generic_2,cocotb_spi_1,cocotb_i2c_1,cocotb_uart_1,cocotb_jtag_1,cocotb_jtag_2,cocotb_jtag_3

EXTRA_ARGS += --trace --trace-structs -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-UNOPTFLAT
COMPILE_ARGS += -CFLAGS "-std=c++17"

include $(shell cocotb-config --makefiles)/Makefile.sim
