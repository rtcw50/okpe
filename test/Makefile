TOPLEVEL_LANG ?= verilog

PWD := $(shell pwd)
SRC_DIR := $(PWD)/../src
RUNS_DIR := $(PWD)/../runs/wokwi/final/nl
IHP_VERILOG_DIR := /home/jrusso/ttsetup/pdk/ciel/ihp-sg13/versions/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog

ifeq ($(GATES),yes)
    SIM = icarus
    TOPLEVEL_LANG = verilog
 
    COMPILE_ARGS    += -DGL_TEST -DFUNCTIONAL -DUNIT_DELAY="\#1"
    VERILOG_SOURCES += $(IHP_VERILOG_DIR)/sg13cmos5l_udp.v
    VERILOG_SOURCES += $(IHP_VERILOG_DIR)/sg13cmos5l_stdcell.v
    VERILOG_SOURCES += $(RUNS_DIR)/tt_um_rtcw50_okpe.nl.v
else
    SIM ?= verilator
    TOPLEVEL_LANG ?= verilog
 
    VERILOG_SOURCES += $(SRC_DIR)/okpe_core.sv
    VERILOG_SOURCES += $(SRC_DIR)/tt_host_bridge.sv
    VERILOG_SOURCES += $(SRC_DIR)/tt_um_okpe.sv
 
    EXTRA_ARGS      += --trace --trace-structs -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-UNOPTFLAT
    COMPILE_ARGS    += -CFLAGS "-std=c++17"
endif


VERILOG_SOURCES += $(PWD)/tb.sv
TOPLEVEL = tb
# Add all protocol test subdirectories to PYTHONPATH
export PYTHONPATH := $(PWD):$(PWD)/sanity:$(PWD)/generic:$(PWD)/spi:$(PWD)/i2c:$(PWD)/uart:$(PWD)/jtag:$(PYTHONPATH)

MODULE = cocotb_sanity,cocotb_generic_1,cocotb_generic_2,cocotb_spi_1,cocotb_i2c_1,cocotb_uart_1,cocotb_jtag_1,cocotb_jtag_2,cocotb_jtag_3


include $(shell cocotb-config --makefiles)/Makefile.sim
