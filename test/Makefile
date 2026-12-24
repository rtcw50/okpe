SIM ?= icarus
TOPLEVEL_LANG ?= verilog

PWD := $(shell pwd)
SRC_DIR := $(PWD)/../src
RUNS_DIR := $(PWD)/../runs/wokwi/final/nl
GATE_LEVEL_NETLIST ?= $(if $(wildcard $(PWD)/gate_level_netlist.v),\
    $(PWD)/gate_level_netlist.v,\
    $(RUNS_DIR)/tt_um_rtcw50_okpe.nl.v)
IHP_VERILOG_DIR := $(PDK_ROOT)/ciel/ihp-sg13/versions/$(PDK_VERSION)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog

$(info PDK_ROOT is $(PDK_ROOT))
IHP_VERILOG_FILES := $(addprefix $(IHP_VERILOG_DIR)/,sg13cmos5l_udp.v sg13cmos5l_stdcell.v)
IHP_MISSING_VERILOG_FILES := $(filter-out $(wildcard $(IHP_VERILOG_FILES)),$(IHP_VERILOG_FILES))
ifneq ($(strip $(IHP_MISSING_VERILOG_FILES)),)
$(info Missing expected IHP Verilog files: $(IHP_MISSING_VERILOG_FILES))
$(info Searching /home/runner/pdk for the missing IHP Verilog files...)
IHP_FOUND_VERILOG_FILES := $(shell find /home/runner/pdk -type f \( -name sg13cmos5l_udp.v -o -name sg13cmos5l_stdcell.v \) -print 2>/dev/null)
ifeq ($(strip $(IHP_FOUND_VERILOG_FILES)),)
$(info No matching IHP Verilog files found under /home/runner/pdk.)
else
$(info Found matching IHP Verilog files under /home/runner/pdk:)
$(foreach file,$(IHP_FOUND_VERILOG_FILES),$(info   $(file)))
endif
endif

ifeq ($(GATES),yes)
ifeq ($(wildcard $(GATE_LEVEL_NETLIST)),)
    $(error Gate-level netlist not found: $(GATE_LEVEL_NETLIST))
endif
    COMPILE_ARGS    += -DGL_TEST -DFUNCTIONAL -DUNIT_DELAY="\#1"
    VERILOG_SOURCES += $(IHP_VERILOG_DIR)/sg13cmos5l_udp.v
    VERILOG_SOURCES += $(IHP_VERILOG_DIR)/sg13cmos5l_stdcell.v
    VERILOG_SOURCES += $(RUNS_DIR)/tt_um_rtcw50_okpe.nl.v
else
    VERILOG_SOURCES += $(SRC_DIR)/okpe_core.sv
    VERILOG_SOURCES += $(SRC_DIR)/tt_host_bridge.sv
    VERILOG_SOURCES += $(SRC_DIR)/tt_um_okpe.sv
 
ifeq ($(SIM),verilator)
    EXTRA_ARGS      += --trace --trace-structs -Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-UNOPTFLAT
    COMPILE_ARGS    += -CFLAGS "-std=c++17"
endif

endif


VERILOG_SOURCES += $(PWD)/tb.sv
TOPLEVEL = tb
# Add all protocol test subdirectories to PYTHONPATH
export PYTHONPATH := $(PWD):$(PWD)/sanity:$(PWD)/generic:$(PWD)/spi:$(PWD)/i2c:$(PWD)/uart:$(PWD)/jtag:$(PYTHONPATH)

MODULE = cocotb_sanity,cocotb_generic_1,cocotb_generic_2,cocotb_spi_1,cocotb_i2c_1,cocotb_uart_1,cocotb_jtag_1,cocotb_jtag_2,cocotb_jtag_3


include $(shell cocotb-config --makefiles)/Makefile.sim
