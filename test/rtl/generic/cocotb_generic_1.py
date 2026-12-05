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
    clock = Clock(dut.clk, 50, unit="ns")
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
    clock = Clock(dut.clk, 50, unit="ns")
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

    clock = Clock(dut.clk, 50, unit="ns")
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

    clock = Clock(dut.clk, 50, unit="ns")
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
    clock = Clock(dut.clk, 50, unit="ns")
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
    max_cycles = 1_000_000
    cycles = await host.run_until_idle(max_cycles=max_cycles)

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
    clock = Clock(dut.clk, 50, unit="ns")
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

    clock = Clock(dut.clk, 50, unit="ns")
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
        await FallingEdge(dut.clk)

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

# Test DONE without NOTIFY
@cocotb.test()
async def test_CTRL_1_1(dut):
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
    LOOP 13,@send_13
ENDDEF


; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    SEND_13_PULSES
    DONE
    """

    # Assemble and load
    clock = Clock(dut.clk, 50, unit="ns")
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

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)
    cycles = await host.run_until_idle(max_cycles=1_000_000, on_cycle_cb=lambda: periph.sample([0,1]))  # Sample SCLK and CS_N pins into pinbuf


    done =  host.read_status()["pe_done_sticky"]  # Read pe_done_sticky 


    # 3. Automated Assertions
    # CS_N final value
    data_valid = periph.get_pinbuf_value(1) & 1 == 1 
    # SCLK final value
    data_valid = data_valid and (periph.get_pinbuf_value(0) & 1 == 0)

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert not done, "Timeout: Unexpected pe_done(_sticky) asserted!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Test DONE without NOTIFY
@cocotb.test()
async def test_CTRL_1_2_2a(dut):
    prog = """
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Send pulse without TX_SR data
DEFINE SEND_1_PULSE
@send_1:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=1
    LOOP 1,@send_1 NOTIFY
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    SEND_1_PULSE
    DONE
    """

    # Assemble and load
    clock = Clock(dut.clk, 50, unit="ns")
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

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)
    cycles = await host.run_until_idle(max_cycles=1_000_000, on_cycle_cb=lambda: periph.sample([0,1]))  # Sample SCLK and CS_N pins into pinbuf

    done =  host.read_status()["pe_done_sticky"]  # Read pe_done_sticky 

    # 3. Automated Assertions
    # SCLK final value
    data_valid =  periph.get_pinbuf_value(0) == 0b10100
    dut._log.info(f"SCLK Stream: {periph.get_pinbuf_value(0):#b}")

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert  done, "Timeout: pe_done(_sticky) not seen!"
    assert data_valid, "Error: SCLK final value is not correct!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@cocotb.test()
async def test_CTRL_1_2_2b(dut):
    prog = """
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Send pulse without TX_SR data
DEFINE SEND_16_PULSE
@send_16:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=1
    LOOP 16,@send_16 NOTIFY
ENDDEF


; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    SEND_16_PULSE
    DONE
    """

    # Assemble and load
    clock = Clock(dut.clk, 50, unit="ns")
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

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)
    cycles = await host.run_until_idle(max_cycles=1_000_000, on_cycle_cb=lambda: periph.sample([0,1]))  # Sample SCLK and CS_N pins into pinbuf

    done =  host.read_status()["pe_done_sticky"]  # Read pe_done_sticky 

    # 3. Automated Assertions
    # SCLK final value
    data_valid = periph.get_pinbuf_value(0) == 0b10101010101010101010101010101010100
    dut._log.info(f"SCLK Stream: {periph.get_pinbuf_value(0):#b}")

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert  done, "Timeout: pe_done(_sticky) not seen!"
    assert data_valid, "Error: SCLK final value is not correct!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

def abort_at_cyc_50(host):
    host.send_abort_now()

@cocotb.test()
async def test_CTRL_1_2_3(dut):
    prog = """
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Send pulse without TX_SR data
DEFINE SEND_16_PULSE
@TARGET:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=1
    GOTO @TARGET NOTIFY
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    SEND_16_PULSE
    DONE
    """

    # Assemble and load
    clock = Clock(dut.clk, 50, unit="ns")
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

    # 2. Run the Program 
    pe_done_cnt = 0
    await host.trigger_go(reconfig=True)
    # Wait for the program to start and reach the target loop
    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    abort_sent = False
    for i in range(1,500):
        await FallingEdge(dut.clk)
        if i == 95:
            host.send_abort_now()
            abort_sent = True
        if int(dut.dut.u_core.pe_done.value) == 1:
            pe_done_cnt += 1 
        

    # 4. Host Verification: 
    dut._log.info(f"pe_done_cnt: {pe_done_cnt}")
    assert  pe_done_cnt == 48, "Error: pe_done_cnt value is not correct!"
    assert  abort_sent, "Error: Abort was not sent!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@cocotb.test()
async def test_CTRL_1_2_4a(dut):
    prog = """
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OD P3=OD P4=OD P5=OD P6=OD P7=OD
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Send pulse without TX_SR data
DEFINE SEND_16_PULSE
@TARGET:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=1
    GOTO @TARGET NOTIFY
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
;   Drive GPIO pins low in sequence
    GPIO_WR PIN=2 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=3 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=4 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=5 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=6 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=7 VAL=0 OE=1 TICKS=1

; Pin 2 count after initialization = 256
    GPIO_WR PIN=2 VAL=1 OE=1 TICKS=1
    GPIO_WR PIN=2 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=2 VAL=1 OE=1 TICKS=127
    GPIO_WR PIN=2 VAL=0 OE=1 TICKS=1

; Pin 3 count after initialization = 256
    GPIO_WR PIN=3 VAL=1 OE=1 TICKS=1
    GPIO_WR PIN=3 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=3 VAL=1 OE=1 TICKS=127
    GPIO_WR PIN=3 VAL=0 OE=1 TICKS=1

; Pin 4 count after initialization = 256
    GPIO_WR PIN=4 VAL=1 OE=1 TICKS=1
    GPIO_WR PIN=4 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=4 VAL=1 OE=1 TICKS=127
    GPIO_WR PIN=4 VAL=0 OE=1 TICKS=1

; Pin 5 count after initialization = 256
    GPIO_WR PIN=5 VAL=1 OE=1 TICKS=1
    GPIO_WR PIN=5 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=5 VAL=1 OE=1 TICKS=127
    GPIO_WR PIN=5 VAL=0 OE=1 TICKS=1

; Pin 6 count after initialization = 256
    GPIO_WR PIN=6 VAL=1 OE=1 TICKS=1
    GPIO_WR PIN=6 VAL=0 OE=1 TICKS=1
    GPIO_WR PIN=6 VAL=1 OE=1 TICKS=127
    GPIO_WR PIN=6 VAL=0 OE=1 TICKS=1

; Pin 7 count after initialization = 254
    GPIO_WR PIN=7 VAL=1 OE=1 TICKS=127
;
;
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

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # 2. Run the Program 
    bus.set_external_pullup([2,3,4,5,6,7])
    await host.trigger_go(reconfig=True)
    # Wait pin initialization to complete
    for _ in range(12):
        await FallingEdge(dut.clk)

    cycles = await host.run_until_idle(max_cycles=1_000_000, on_cycle_cb=lambda: periph.sample([2,3,4,5,6,7])) 

    done =  host.read_status()["pe_done_sticky"]  # Read pe_done_sticky 

    # 3. Automated Assertions
    data_valid = periph.get_pinbuf_value(2).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(3).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(4).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(5).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(6).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(7).bit_count()  == 256 
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

def get_bit(value, bit_index):
    return (value >> bit_index) & 1

def pad_drive(dut,periph,drive_data,gpio_pin,i):
    if int(dut.dut.u_core.cs_n_out.value) == 0:
        periph.drive({gpio_pin:get_bit(drive_data, 7-i)})


# The correct, working decorator stack order and syntax
@cocotb.test()
@cocotb.parametrize(
    (
        ("gpio_pin", "seed_value"),
        [
            (2, 0x55),
            (3, 0xAA),
            (4, 0xEF),
            (5, 0xBE),
            (6, 0x12),
            (7, 0x34)
        ]
    )
)
async def test_PADDRIVE_1_1(dut, gpio_pin: int, seed_value: int):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=IN P4=IN P5=IN P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO{gpio_pin} CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=0 MODE=RX LANES=1 PIN_SEL=0 TICKS=8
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

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    drive_data = seed_value

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 1000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)
        status = host.read_status()
        # Drive a bit onto the GPIO pin at SCLK rate, using the seed_value as the data source
        pad_drive(dut,periph,drive_data,gpio_pin,i)
        i = (i + 1) % 8

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break
        
        # Run another system cycle to drive GPIO at SCLK rate
        await FallingEdge(dut.clk)

    done =  host.read_status()["pe_done_sticky"]  # Read pe_done_sticky 

    # 3. Automated Assertions

    # 4. Host Verification: Assert completion and inspect RX FIFO
    result = await host.host_read_rx_bytes(1,0)
    dut._log.info(f"RX FIFO data: {result}")
    assert result == [seed_value], "Error: RX FIFO data does not match expected value!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

def reverse_8bits(value: int) -> int:
    """Reverse the bits of an 8-bit integer."""
    reversed_value = 0
    for i in range(8):
        reversed_value |= ((value >> i) & 1) << (7 - i)
    return reversed_value
 
@cocotb.test()
@cocotb.parametrize(
    (
        ("gpio_pin", "seed_value", "cpol", "cpha", "dir"),
        [
            (2,0x55,0,0,"MSB"),
            (3,0xAA,1,0,"MSB"),
            (4,0xEF,0,1,"MSB"),
            (5,0xBE,1,1,"MSB"),
            (6,0x12,0,0,"LSB"),
            (7,0x34,1,0,"LSB"),
            (2,0x55,0,1,"LSB"),
            (3,0xAA,1,1,"LSB")
        ]
    )
)
async def test_PINMUX_1_1(dut, gpio_pin: int, seed_value: int, cpol: int, cpha: int, dir: str):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT P6=OUT P7=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO{gpio_pin} CPOL={cpol} CPHA={cpha} DIR={dir}
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=0 MODE=TX LANES=1 PIN_SEL=0 TICKS=8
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

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([seed_value])  # Preload TX FIFO

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 1000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)
        status = host.read_status()
        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break
        
        # Run another system cycle to drive GPIO at SCLK rate
        await FallingEdge(dut.clk)

        if int(dut.dut.u_core.cs_n_out.value) == 0:
            periph.sample([gpio_pin])  # Sample the GPIO pin at SCLK rate

    done =  host.read_status()["pe_done_sticky"]  # Read pe_done_sticky 

    # 3. Automated Assertions

    # 4. Host Verification: Assert completion and inspect RX FIFO
    received_data = periph.get_pinbuf_value(gpio_pin)
    if dir == "LSB":
        received_data = reverse_8bits(received_data)

    dut._log.info(f"OKPE: Received data from GPIO{gpio_pin}: {received_data:#b}, expected: {seed_value:#b}")

    # 3. Automated Assertions
    assert received_data == seed_value, "Error: Peripheral failed to receive valid data from OKPE!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test
 
@cocotb.test()
@cocotb.parametrize(
    (
        ("sclk", "pin_sel", "seed_value"),
        [
            (1, 0, 0x55),
            (1, 1, 0xAA),
            (0, 0, 0xEF),
            (0, 1, 0xBE)
        ]
    )
)
async def test_DATA_SEG_1_1(dut, sclk: int, pin_sel: int, seed_value: int):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=IN P4=IN P5=IN P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK={sclk} CS=0 MODE=RX LANES=1 PIN_SEL={pin_sel} TICKS=8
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

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    periph_drive_pin = 2 if pin_sel == 0 else 3
    drive_data = seed_value

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 1000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)
        status = host.read_status()
        # Drive a bit onto the GPIO pin at SCLK rate, using the seed_value as the data source
        pad_drive(dut,periph,drive_data,periph_drive_pin,i)
        i = (i + 1) % 8

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break
        
        # Run another system cycle to drive GPIO at SCLK rate
        await FallingEdge(dut.clk)

    done =  host.read_status()["pe_done_sticky"]  # Read pe_done_sticky 

    # 3. Automated Assertions

    # 4. Host Verification: Assert completion and inspect RX FIFO
    result = await host.host_read_rx_bytes(1,0)
    dut._log.info(f"RX FIFO data: {result}")
    assert result == [seed_value], "Error: RX FIFO data does not match expected value!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@cocotb.test()
@cocotb.parametrize(
    (
        ("sclk", "pin_sel", "seed_value"),
        [
            (1, 0, 0x55),
            (1, 1, 0xAA),
            (0, 0, 0xEF),
            (0, 1, 0xBE)
        ]
    )
)
async def test_DATA_SEG_1_2(dut, sclk: int, pin_sel: int, seed_value: int):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=IN P4=IN P5=IN P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK={sclk} CS=0 MODE=RX LANES=2 PIN_SEL={pin_sel} TICKS=4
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

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    drive_data = seed_value
    # See note below: RX_SR shifts in 2 bits per TICK, so we need 
    # to drive one bit of the data on each of the two pins 
    # per cycle. DATA0 get the least significant bit 
    # of the two bits.
    # In other words:
    # seed_value -> [ b7 b6 b5 b4 b3 b2 b1 b0 ]  ->  [ DATA1 DATA0 ] [DATA1 DATA0 ] [ DATA1 DATA0 ] [ DATA1 DATA0 ]
    periph_drive_pins = [3, 2] if pin_sel == 0 else [5, 4]

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 1000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)
        status = host.read_status()

        # MSB first, drive pin DATA with the next bit of drive_data
        # RX_SR shifts in 2 bits per TICK, so we need to drive one bit
        # of the data on each of the two pins per cycle. DATA0 get 
        # the least significant bit of the two bits. 
        if dut.dut.u_core.cs_n_out.value == 0:
            for pin in periph_drive_pins:
                driven_bit_index = 7 - (i * 2 + periph_drive_pins.index(pin))
                periph.drive({pin:get_bit(drive_data, driven_bit_index)})
            i = (i + 1) % 4

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break
        
        # Run another system cycle to drive GPIO at SCLK rate
        await FallingEdge(dut.clk)

    done =  host.read_status()["pe_done_sticky"]  # Read pe_done_sticky 

    # 3. Automated Assertions

    # 4. Host Verification: Assert completion and inspect RX FIFO
    result = await host.host_read_rx_bytes(1,0)
    dut._log.info(f"RX FIFO data: {result}")
    assert result == [seed_value], "Error: RX FIFO data does not match expected value!"
    
    dut._log.info(f"\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test