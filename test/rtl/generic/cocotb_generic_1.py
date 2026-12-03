import os
import sys 

sys.path.append("..")
from rtl_helpers import *
from okpe_sim import OKPE2Simulator
from okpe_asm import OKPE2Assembler
from test_framework import CocotbBus
from generic_peripheral_model import GenericPeripheralModel

# Test for generic pulses and levels on SCLK and CS 
# Note NOTIFY on final loop which cause pe_done on final sclk falling edge
@cocotb.test()
async def test_generic_basic(dut):

    prog = """
DEFINE SPI_BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Send pulse without TX_SR data
DEFINE SEND_13_PULSES
@send_13:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=1
    LOOP 13,@send_13 NOTIFY
ENDDEF


; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    SEND_13_PULSES
    DONE
    """
    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    await host.trigger_go(reconfig=True)
    await host.run_until_idle(on_cycle_cb=lambda: periph.sample([0,1]))  # Sample SCLK and CS_N pins into pinbuf
    rtl_rx = await host.host_read_rx_bytes(1)


    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    p0_data_stream = periph.get_pinbuf_value(0)
    data_valid = p0_data_stream == 0b10101010101010101010101010100
    cs_valid = periph.get_pinbuf_value(1) ==  0b0000000000000000000000000000001
  
 
    dut._log.info(f"p0_data_stream: {p0_data_stream:#b}")
    dut._log.info(f"cs_value: {periph.get_pinbuf_value(1):#b}")

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, f"Error: Peripheral failed to receive valid stream from OKPE!"
    assert True  ==  cs_valid, f"Error: Peripheral failed to receive valid cs value from OKPE!"

    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test




# Test for generic pulses and levels on SCLK and CS 
# Note NOTIFY on final loop which cause pe_done on final sclk falling edge
@cocotb.test()
async def test_generic_basic_1(dut):
    prog = """
DEFINE SPI_BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Send pulse without TX_SR data
DEFINE SEND_13_PULSES
@send_13:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=1
    LOOP 13,@send_13 NOTIFY
ENDDEF


; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    SEND_13_PULSES
    DONE
    """
    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    await host.trigger_go(reconfig=True)
    await host.run_until_idle(on_cycle_cb=lambda: periph.sample([0,1]))  # Sample SCLK and CS_N pins into pinbuf
    rtl_rx = await host.host_read_rx_bytes(1)


    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    p0_data_stream = periph.get_pinbuf_value(0)
    data_valid = p0_data_stream == 0b10101010101010101010101010100
    cs_valid = periph.get_pinbuf_value(1) ==  0b0000000000000000000000000000001
  
 
    dut._log.info(f"p0_data_stream: {p0_data_stream:#b}")
    dut._log.info(f"cs_value: {periph.get_pinbuf_value(1):#b}")

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    assert True  ==  cs_valid, "Error: Peripheral failed to receive valid cs value from OKPE!"

    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Int Div by 4
@cocotb.test()
async def test_clock_1(dut):
    prog = """

DEFINE BOOT_CONFIG
    CFG_CLK      INT=4 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF


; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=10
    DONE NOTIFY 
    """

    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    await host.trigger_go(reconfig=True)
    await host.run_until_idle(on_cycle_cb=lambda: periph.sample([0]))  # Sample SCLK and CS_N pins into pinbuf
    rtl_rx = await host.host_read_rx_bytes(1)


    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    sclk_stream = periph.get_pinbuf_value(0)
    dut._log.info(f"sclk_stream: {sclk_stream:#b}")
    data_valid = sclk_stream ==  0b11001100110011001100110011001100110011000

    # Check that Peripheral heard from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Int Div by 10 
@cocotb.test()
async def test_clock_2(dut):
    prog = """
DEFINE BOOT_CONFIG
    CFG_CLK      INT=10 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF


; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=10
    DONE NOTIFY 
    """

    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    await host.trigger_go(reconfig=True)
    await host.run_until_idle(on_cycle_cb=lambda: periph.sample([0]))  # Sample SCLK and CS_N pins into pinbuf
    rtl_rx = await host.host_read_rx_bytes(1)


    # p0 is the SCLK pin of a CONST segment
    sclk_stream = periph.get_pinbuf_value(0)
    data_valid = sclk_stream == 0b11111000001111100000111110000011111000001111100000111110000011111000001111100000111110000011111000000


    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Int Div by 173, Frac 156 for 100 ticks and get the number of
# cycles it took to determine 115200 baud rate 
@cocotb.test()
async def test_clock_3(dut):
    prog = """

DEFINE BOOT_CONFIG
    CFG_CLK      INT=173 FRAC=156
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF


; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=100
    DONE NOTIFY 
    """
    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    await host.trigger_go(reconfig=True)
    cycles = await host.run_until_idle(max_cycles=1_000_000, on_cycle_cb=lambda: periph.sample([0]))  # Sample SCLK and CS_N pins into pinbuf

    # 3. Automated Assertions
    # 20Mhz system clock, desired 115200 baud rate
    # 20Mhz/115200 = 173.61 cycles/baud tick
    # Actual baud cycles is 17361 (100 ticks * 173.61) 
    # Since pe_done fires (for DONE) one-half baud (tick) after last trailing edge,
    # subtract 87 cycles (87 is 173.6/2)
    data_valid = (cycles-87) == 17361 
    dut._log.info(f"Cycles: {cycles}") 
 
    assert True  ==  data_valid, "Error: Cycle count for 115200 baud rate is not correct!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# 1.3.1 TICK 1, 128 Test
#
@cocotb.test()
async def test_clock_4(dut):
    prog = """

DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF


; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=1
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=128
    DONE NOTIFY 
    """
    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    await host.trigger_go(reconfig=True)
    cycles = await host.run_until_idle(max_cycles=1_000_000, on_cycle_cb=lambda: periph.sample([0]))  # Sample SCLK and CS_N pins into pinbuf
    rtl_rx = await host.host_read_rx_bytes(1)


    # 3. Automated Assertions
    sclk_stream = periph.get_pinbuf_value(0)
    data_valid = sclk_stream.bit_count() == 129 
    dut._log.info(f"SCLK Stream: {periph.get_pinbuf_value(0):#b}")

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# 1.4 OE=0 Test
# Configure data pins as output, driven
# Set external pullups on data pins
# OE=0 : pins should read as 1 even if driven low 
# OE=1: pins driven to their value state (overdrives the pullup)
#
@cocotb.test()
async def test_clock_5(dut):
    prog = """
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    CONST_SEG CLK=1 CS=0 OE=0 VAL=0 TICKS=1
    CONST_SEG CLK=1 CS=0 OE=1 VAL=0 TICKS=1
    CONST_SEG CLK=1 CS=0 OE=0 VAL=0xF TICKS=1
    CONST_SEG CLK=1 CS=0 OE=1 VAL=0xF TICKS=1
    CONST_SEG CLK=1 CS=0 OE=0 VAL=0xA TICKS=1
    CONST_SEG CLK=1 CS=0 OE=1 VAL=0xA TICKS=1
    CONST_SEG CLK=1 CS=0 OE=0 VAL=0x5 TICKS=1
    CONST_SEG CLK=1 CS=0 OE=1 VAL=0x5 TICKS=1
    DONE NOTIFY 
    """

    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 
    bus.set_external_pullup([2,3,4,5])

    # 2. Run the Program 

    await host.trigger_go(reconfig=True)

    # Get through boot cycles
    while not host.read_status()["pe_ready"]:
        await RisingEdge(dut.clk)
        await Timer(1, units="ns")  # Wait for uo_out to settle

    # Step through each CONST_SEG, checking the pins
    #CONST_SEG CLK=1 CS=0 OE=0 VAL=0 TICKS=1
    await bus.step_cycle()
    await bus.step_cycle()
    periph.sample([2,3,4,5])


    #CONST_SEG CLK=1 CS=0 OE=1 VAL=0 TICKS=1
    await bus.step_cycle()
    await bus.step_cycle()
    periph.sample([2,3,4,5])

    
    # CONST_SEG CLK=1 CS=0 OE=0 VAL=0xF TICKS=1
    await bus.step_cycle()
    await bus.step_cycle()
    periph.sample([2,3,4,5])


    # CONST_SEG CLK=1 CS=0 OE=1 VAL=0xF TICKS=1
    await bus.step_cycle()
    await bus.step_cycle()
    periph.sample([2,3,4,5])

    # CONST_SEG CLK=1 CS=0 OE=0 VAL=0xA TICKS=1
    await bus.step_cycle()
    await bus.step_cycle()
    periph.sample([2,3,4,5])
    # CONST_SEG CLK=1 CS=0 OE=1 VAL=0xA TICKS=1
    await bus.step_cycle()
    await bus.step_cycle()
    periph.sample([2,3,4,5])
    # CONST_SEG CLK=1 CS=0 OE=0 VAL=0x5 TICKS=1
    await bus.step_cycle()
    await bus.step_cycle()
    periph.sample([2,3,4,5])
    # CONST_SEG CLK=1 CS=0 OE=1 VAL=0x5 TICKS=1
    await bus.step_cycle()
    await bus.step_cycle()
    periph.sample([2,3,4,5])

    data_valid = periph.get_pinbuf_value(2) == 0b10111011
    data_valid = data_valid & (periph.get_pinbuf_value(3) == 0b10111110)
    data_valid = data_valid & (periph.get_pinbuf_value(4) == 0b10111011)
    data_valid = data_valid & (periph.get_pinbuf_value(5) == 0b10111110)

    await bus.step_cycle()
    await bus.step_cycle()

    # 3. Automated Assertions
    # Check that Peripheral read the pins correctly 
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid data from OKPE!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

