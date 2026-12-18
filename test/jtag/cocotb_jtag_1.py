import os
import sys

sys.path.append("..")
from rtl_helpers import *

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import CocotbBus 
from jtag_model import JTAGModel


@cocotb.test()
@cocotb.parametrize(
    (
        ("pin_sel"),
        [
            (0), 
            (1) 
        ]
    )
)
async def test_jtag_1(dut, pin_sel):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=JTAG LANES=1 PIN_SEL={pin_sel} TICKS=32
    DONE NOTIFY
    """

 # Assemble and load

    clock = Clock(dut.clk, 50, unit="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    await host.load_int_list(ram_image)

    bus = CocotbBus(dut, host)
    jtag = JTAGModel(bus,sr_len=32,tck=0,tdi=2,tdo=3,tms=4)

    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 
    jtag.set_tx_out(0xDEADBEEF)


    # 2. Run the Program 
    tms_history = []
    await host.trigger_go(reconfig=True)
    max_cycles = 500

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 10000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)

        status = host.read_status()
        jtag.sample()
        # Capture a short history of TMS
        #tms_history.append(dut.dut.u_core.gpio_in[4].value)
        tms_history.append(bus.read_pin(4))

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break
        


    # 3. Automated Assertions
    jtag_recv = jtag.read_rx_sr()
    data_valid = (jtag_recv == 0x55AAEFBE) 
    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    okpe_bytes = await host.host_read_rx_bytes(4)
    for i in okpe_bytes:
        dut._log.info (f"{i:#04x}")
    data_valid = okpe_bytes == [0xDE,0xAD,0xBE,0xEF]
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from JTAG!"
    
    if pin_sel == 1:
        # Check that TMS was asserted for 3 cycles (for 32-bit JTAG transaction)
        assert tms_history.count(1) >= 3, "Error: TMS was not asserted for 3 cycles during JTAG transaction!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@cocotb.test()
@cocotb.parametrize(
    (
        ("pin_sel", "dir"),
        [
            (0,"MSB"), 
            (1,"MSB"),
            (0,"LSB"), 
            (1,"LSB") 
        ],
    )
)
async def test_jtag_2(dut, pin_sel, dir):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR={dir}
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=JTAG LANES=1 PIN_SEL={pin_sel} TICKS=5
    DONE NOTIFY
    """

 # Assemble and load
    clock = Clock(dut.clk, 50, unit="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    await host.load_int_list(ram_image)

    bus = CocotbBus(dut, host)
    jtag = JTAGModel(bus,8,tck=0,tdi=2,tdo=3,tms=4)

    await host.host_write_tx_bytes([0x55])  # Preload TX FIFO 
    jtag.set_tx_out(0xDE)

    if dir == "MSB":
        jtag.set_MSB_first(True)
    else:
        jtag.set_MSB_first(False)


    # 2. Run the Program 
    tms_history = []
    await host.trigger_go(reconfig=True)
    max_cycles = 500

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 10000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)

        status = host.read_status()
        jtag.sample()
        # Capture a short history of TMS
        #tms_history.append(dut.dut.u_core.gpio_in[4].value)
        tms_history.append(bus.read_pin(4))

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break


    # 3. Automated Assertions
    jtag_recv = jtag.read_rx_sr()
    dut._log.info(f"JTAG received::{jtag_recv:#04x}")
    if dir == "MSB":
        data_valid = (jtag_recv == 0xA)
    else:
        data_valid = (jtag_recv == 0x15)
    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    okpe_bytes = await host.host_read_rx_bytes(1)
    for i in okpe_bytes:
        dut._log.info(f"PE received: {i:#04x}")
    if dir == "MSB":
        data_valid = okpe_bytes == [0x1B]
    else:
        # See note in architecture.md 8-bit Serialize Deserialize Operation on the the 
        # upper nibble of the 8-bit shift register is 0xF
        data_valid = okpe_bytes == [0xF0]
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from JTAG!"

    
    if pin_sel == 1:
        # Check that TMS was asserted for 3 cycles (for 32-bit JTAG transaction)
        assert tms_history.count(1) >= 3, "Error: TMS was not asserted for 3 cycles during JTAG transaction!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Corner case test: 1-bit JTAG transaction with TMS asserted for 1 cycle, MSB first
@cocotb.test()
async def test_jtag_3(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=JTAG LANES=1 PIN_SEL=1 TICKS=1
    DONE NOTIFY
    """

 # Assemble and load
    clock = Clock(dut.clk, 50, unit="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    await host.load_int_list(ram_image)

    bus = CocotbBus(dut, host)

    jtag = JTAGModel(bus,8,tck=0,tdi=2,tdo=3,tms=4)

    await host.host_write_tx_bytes([0x55])  # Preload TX FIFO 
    jtag.set_tx_out(0xDE)

    # 2. Run the Program 
    tms_history = []
    await host.trigger_go(reconfig=True)
    max_cycles = 500

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 10000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)

        status = host.read_status()
        jtag.sample()
        # Capture a short history of TMS
        #tms_history.append(dut.dut.u_core.gpio_in[4].value)
        tms_history.append(bus.read_pin(4))

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break


    # 3. Automated Assertions
    jtag_recv = jtag.read_rx_sr()
    dut._log.info(f"JTAG received::{jtag_recv:#04x}")
    data_valid = (jtag_recv == 0x0)

    # Check that Peripheral heard from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    okpe_bytes = await host.host_read_rx_bytes(1)
    for i in okpe_bytes:
        dut._log.info (f"PE received: {i:#04x}")
    data_valid = okpe_bytes == [0x1]
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from JTAG!"

    
    # Check that TMS was asserted for 3 cycles (for 32-bit JTAG transaction)
    assert tms_history.count(1) >= 3, "Error: TMS was not asserted for 3 cycles during JTAG transaction!"
 
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Multi-segment sequence with PIN_SEL=0, DIR=MSB, TICKS=8 followed by
# PIN_SEL=1. So this is a 16-bit JTAG transaction with TMS asserted for 3 cycles, MSB first
@cocotb.test()
async def test_jtag_4(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=JTAG LANES=1 PIN_SEL=0 TICKS=8
    DATA CLK=1 CS=1 MODE=JTAG LANES=1 PIN_SEL=1 TICKS=8
    DONE NOTIFY
    """

 # Assemble and load
    clock = Clock(dut.clk, 50, unit="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    await host.load_int_list(ram_image)

    bus = CocotbBus(dut, host)
    jtag = JTAGModel(bus,16,tck=0,tdi=2,tdo=3,tms=4)

    await host.host_write_tx_bytes([0x55,0xAA])  # Preload TX FIFO 
    jtag.set_tx_out(0xDEAD)


    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    tms_history = []
    max_cycles = 10000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)

        status = host.read_status()
        jtag.sample()
        # Capture a short history of TMS
        #tms_history.append(dut.dut.u_core.gpio_in[4].value)
        tms_history.append(bus.read_pin(4))

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break


    # 3. Automated Assertions
    jtag_recv = jtag.read_rx_sr()
    dut._log.info(f"JTAG received::{jtag_recv:#04x}")
    data_valid = (jtag_recv == 0x55AA)

    # Check that Peripheral heard from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    okpe_bytes = await host.host_read_rx_bytes(2)
    for i in okpe_bytes:
        dut._log.info (f"PE received: {i:#04x}")
    data_valid = okpe_bytes == [0xDE,0xAD]
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from JTAG!"
    
    # Check that TMS was asserted for 3 cycles (for 32-bit JTAG transaction)
    assert tms_history.count(1) >= 3, "Error: TMS was not asserted for 3 cycles during JTAG transaction!"
 
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test