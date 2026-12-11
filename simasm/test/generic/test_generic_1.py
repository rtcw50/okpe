import os
import sys
import pytest
import inspect
import random

# sim and asm
sys.path.append("../..")
# test_framework
sys.path.append("../../../test")

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from generic_peripheral_model import GenericPeripheralModel
from generic_serial_model import GenericSerialModel

def swap_nibbles(value: int) -> int:
    """Swap the nibbles of an 8-bit integer."""
    return ((value & 0x0F) << 4) | ((value & 0xF0) >> 4)

def get_bit(value: int, bit_position: int) -> int:
    """Return the bit value at the specified position in an integer."""
    return (value >> bit_position) & 1

def reverse_8bits(value: int) -> int:
    """Reverse the bits of an 8-bit integer."""
    reversed_value = 0
    for i in range(8):
        reversed_value |= ((value >> i) & 1) << (7 - i)
    return reversed_value

def asm_and_load(prog: str):
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)
    return pe,asm

def wait_ready(pe: OKPE2Simulator, max_cycles: int = 500):
    start_cyc = pe.cycle
    while not pe.pe_ready and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
    if not pe.pe_ready:
        raise TimeoutError("Timeout: Engine never asserted pe_ready!")


# Test for generic pulses and levels on SCLK and CS 
# Note NOTIFY on final loop which cause pe_done on final sclk falling edge
def test_generic_basic():
    basic_prog = """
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

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(basic_prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # Preload periph to send 0x00 initially; 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500
    wait_ready(pe, max_cycles)
    
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0,1])
        if pe.pe_done == 1:
            done = True
    # Step one extra cycle so pe_done pulse and CS_N is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    p0_data_stream = periph.get_pinbuf_value(0)
    data_valid = p0_data_stream == 0b10101010101010101010101010100
    cs_valid = periph.get_pinbuf_value(1) ==  0b0000000000000000000000000000001
  
 
    print (f"{p0_data_stream:#b}")
    print (f"{periph.get_pinbuf_value(1):#b}")

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    assert True  ==  cs_valid, "Error: Peripheral failed to receive valid cs value from OKPE!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Test for generic pulses and levels on SCLK and CS 
# Note NOTIFY on final loop which cause pe_done on final sclk falling edge
def test_generic_basic_1():
    basic_prog = """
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
    DONE NOTIFY
    """

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(basic_prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # Preload periph to send 0x00 initially; 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500
    wait_ready(pe, max_cycles)
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0,1])
    # Note extended pe_done pulse, due to NOTIFY on LOOP and DONE segments
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse and CS_N is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    p0_data_stream = periph.get_pinbuf_value(0)
    data_valid = p0_data_stream == 0b10101010101010101010101010100
    cs_valid = periph.get_pinbuf_value(1) ==  0b0000000000000000000000000000001
  
 
    print (f"{p0_data_stream:#b}")
    print (f"{periph.get_pinbuf_value(1):#b}")

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    assert True  ==  cs_valid, "Error: Peripheral failed to receive valid cs value from OKPE!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Int Div by 4
def test_clock_1():
    clock_1_prog = """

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

    # Assemble and load
    pe,asm = asm_and_load(clock_1_prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # VCD filename 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500
    wait_ready(pe, max_cycles)
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0])
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    sclk_stream = periph.get_pinbuf_value(0)
    print (f"{sclk_stream:#b}")
    data_valid = sclk_stream ==  0b11001100110011001100110011001100110011000
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Int Div by 10 
def test_clock_2():
    clock_prog = """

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

    # Assemble and load
    pe,asm = asm_and_load(clock_prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # VCD filename 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 1000 
    wait_ready(pe, max_cycles)
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0])
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    sclk_stream = periph.get_pinbuf_value(0)
    data_valid = sclk_stream == 0b11111000001111100000111110000011111000001111100000111110000011111000001111100000111110000011111000000

 
    #print (f"{periph.get_pinbuf_value(0):#b}")

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Int Div by 173, Frac 156 for 100 ticks and get the number of
# cycles it took to determine 115200 baud rate 
def test_clock_3():
    clock_prog = """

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

    # Assemble and load
    pe,asm = asm_and_load(clock_prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # VCD filename 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    max_cycles = 1_000_000

    # Get past boot cycles
    wait_ready(pe)

    start_cyc = pe.cycle
    print(f"Start cyc: {start_cyc}")
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()

    if pe.pe_done == 1:
        done = True

    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    # 20Mhz system clock, desired 115200 baud rate
    # 20Mhz/115200 = 173.61 cycles/baud tick
    # Actual baud cycles is 17361 (100 ticks * 173.61) 
    # Since pe_done fires (for DONE) one-half baud (tick) after last trailing edge,
    # subtract 87 cycles (87 is 173.6/2)
    data_valid = (cycles-87) == 17361 
    print (f"Cycles: {cycles}") 
 

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    assert True  ==  data_valid, "Error: Cycle count for 115200 baud rate is not correct!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# 1.3.1 TICK 1, 128 Test
#
def test_clock_4():
    clock_prog = """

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

    # Assemble and load
    pe,asm = asm_and_load(clock_prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # VCD filename 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 1_000_000
    wait_ready(pe)
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0])
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    sclk_stream = periph.get_pinbuf_value(0)
    data_valid = sclk_stream.bit_count() == 129 
    # print (f"{periph.get_pinbuf_value(0):#b}")
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# 1.4 OE=0 Test
# Configure data pins as output, driven
# Set external pullups on data pins
# OE=0 : pins should read as 1 even if driven low 
# OE=1: pins driven to their value state (overdrives the pullup)
#
def test_clock_5():
    clock_prog = """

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

    # Assemble and load
    pe,asm = asm_and_load(clock_prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # VCD filename 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    pe.set_external_pullup([2,3,4,5])
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 1_000_000
    # Get through boot cycles
    wait_ready(pe)

    # Step through each CONST_SEG, checking the pins
    #CONST_SEG CLK=1 CS=0 OE=0 VAL=0 TICKS=1
    pe.step_cycle()
    pe.step_cycle()
    periph.sample([2,3,4,5])


    #CONST_SEG CLK=1 CS=0 OE=1 VAL=0 TICKS=1
    pe.step_cycle()
    pe.step_cycle()
    periph.sample([2,3,4,5])

    
    # CONST_SEG CLK=1 CS=0 OE=0 VAL=0xF TICKS=1
    pe.step_cycle()
    pe.step_cycle()
    periph.sample([2,3,4,5])


    # CONST_SEG CLK=1 CS=0 OE=1 VAL=0xF TICKS=1
    pe.step_cycle()
    pe.step_cycle()
    periph.sample([2,3,4,5])

    # CONST_SEG CLK=1 CS=0 OE=0 VAL=0xA TICKS=1
    pe.step_cycle()
    pe.step_cycle()
    periph.sample([2,3,4,5])
    # CONST_SEG CLK=1 CS=0 OE=1 VAL=0xA TICKS=1
    pe.step_cycle()
    pe.step_cycle()
    periph.sample([2,3,4,5])
    # CONST_SEG CLK=1 CS=0 OE=0 VAL=0x5 TICKS=1
    pe.step_cycle()
    pe.step_cycle()
    periph.sample([2,3,4,5])
    # CONST_SEG CLK=1 CS=0 OE=1 VAL=0x5 TICKS=1
    pe.step_cycle()
    pe.step_cycle()
    periph.sample([2,3,4,5])

    data_valid = periph.get_pinbuf_value(2) == 0b10111011
    data_valid = data_valid & (periph.get_pinbuf_value(3) == 0b10111110)
    data_valid = data_valid & (periph.get_pinbuf_value(4) == 0b10111011)
    data_valid = data_valid & (periph.get_pinbuf_value(5) == 0b10111110)

    pe.step_cycle()
    pe.step_cycle()
    pe.write_vcd(fname)

    # 3. Automated Assertions
    # Check that Peripheral read the pins correctly 
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid data from OKPE!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Test DONE without NOTIFY
def test_CTRL_1_1():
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # Preload periph to send 0x00 initially; 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500
    wait_ready(pe, max_cycles)
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0,1])
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    # CS_N final value
    data_valid = periph.get_pinbuf_value(1) & 1 == 1 
    # SCLK final value
    data_valid = data_valid and (periph.get_pinbuf_value(0) & 1 == 0)

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert not done, "Timeout: Unexpected pe_done asserted!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Test 1.2.2 (Loop count 1) 
def test_CTRL_1_2_2a():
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # Preload periph to send 0x00 initially; 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500
    wait_ready(pe, max_cycles)
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0,1])
        if pe.pe_done == 1:
            done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    print (f"{periph.get_pinbuf_value(0):#b}")
    data_valid = periph.get_pinbuf_value(0) == 0b10100

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: pe_done not seen!"
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid data from OKPE!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

def test_CTRL_1_2_2b():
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # Preload periph to send 0x00 initially; 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500
    wait_ready(pe, max_cycles)
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0,1])
        if pe.pe_done == 1:
            done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    print (f"{periph.get_pinbuf_value(0):#b}")
    data_valid = periph.get_pinbuf_value(0) == 0b10101010101010101010101010101010100

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: pe_done not seen!"
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid data from OKPE!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

def test_CTRL_1_2_3():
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # Preload periph to send 0x00 initially; 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    pe_done_cnt = 0 
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    for i in range(500):
        pe.step_cycle()
        if pe.pe_done:
            pe_done_cnt = pe_done_cnt + 1
        # assert pe_abort at some cycle
        if i == 50:
            pe.pe_abort = 1
        pe.step_cycle()
        pe.pe_abort = 0  
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    data_valid = pe.state == pe.STATE_IDLE and pe_done_cnt == 48 

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid data from OKPE!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

def test_CTRL_1_2_4a():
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    # Preload periph to send 0x00 initially; 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

    # 2. Run the Program 
    # z states are pulled up
    pe.set_external_pullup([2,3,4,5,6,7])
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 100_000 
    wait_ready(pe, max_cycles)
    # wait 12 cycles for all pin initializations to complete
    for _ in range(12):
        pe.step_cycle()

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([2,3,4,5,6,7])
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)


    # 3. Automated Assertions
    print (f"GPIO2 bit_count: {periph.get_pinbuf_value(2).bit_count()}")
    print (f"GPIO3 bit_count: {periph.get_pinbuf_value(3).bit_count()}")
    print (f"GPIO4 bit_count: {periph.get_pinbuf_value(4).bit_count()}")
    print (f"GPIO5 bit_count: {periph.get_pinbuf_value(5).bit_count()}")
    print (f"GPIO6 bit_count: {periph.get_pinbuf_value(6).bit_count()}")
    print (f"GPIO7 bit_count: {periph.get_pinbuf_value(7).bit_count()}")
    data_valid = periph.get_pinbuf_value(2).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(3).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(4).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(5).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(6).bit_count()  == 256 
    data_valid = data_valid and periph.get_pinbuf_value(7).bit_count()  == 256 

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid data from OKPE!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Pad Drive Mode Section
# Note: 1.2 is output drive mode, 1.3 is open drain mode, only checking input on data pins here
# Peripheral drives 8 bits of data, OKPE should read the same 8 bits of data
@pytest.mark.parametrize("gpio_pin, seed_value", 
                         [(2,0x55),(3,0xAA),(4,0xEF),(5,0xBE),(6,0x12),(7,0x34)],
                         ids=["GPIO2", "GPIO3", "GPIO4", "GPIO5", "GPIO6", "GPIO7"])
def test_PADDRIVE_1_1(gpio_pin, seed_value, request):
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)

    # Preload periph to send 0x00 initially; 
    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    # Drive 0x55 on DATA0 pin (2) when CS_N is asserted from the peripheral model. OKPE2 will sample the DATA0 pin and store the value in its RX SR 
    drive_data = seed_value 
    i = 0
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # Get past boot cycles
    wait_ready(pe, max_cycles)

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        # Is CS_N asserted? If so, drive the data pin with the next bit of drive_data
        if pe.sample_pin(1) == 0:
            # MSB first, drive pin DATA0 (2) with the next bit of drive_data
            print(f"OKPE: Reading GPIO{gpio_pin} with bit {(7-i)}:{get_bit(drive_data, 7-i):01b} of {drive_data:#b} at cycle {pe.cycle}")
            periph.drive({gpio_pin:get_bit(drive_data, 7-i)})
            i = (i + 1) % 8

        if pe.pe_done:
            break
        pe.step_cycle()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)
    pe.rx_sr = 0  # Clear RX shift register to ensure we read from RX FIFO

    # 3. Automated Assertions
    #print (f"OKPE: RX SR read: {pe.rx_sr:#04x}")
    #print (f"OKPE: RX SR read: {pe.host_read_rx_bytes(1,0)}")
    assert pe.host_read_rx_bytes(1,0) == [seed_value], "Error: Peripheral failed to receive valid data from OKPE!"

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: pe_done not seen!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# PINMUX Section

@pytest.mark.parametrize("gpio_pin, seed_value, cpol, cpha, dir", 
                         [(2,0x55,0,0,"MSB"),
                          (3,0xAA,1,0,"MSB"),
                          (4,0xEF,0,1,"MSB"),
                          (5,0xBE,1,1,"MSB"),
                          (6,0x12,0,0,"LSB"),
                          (7,0x34,1,0,"LSB"),
                          (2,0x55,0,1,"LSB"),
                          (3,0xAA,1,1,"LSB")],
                         ids=["GPIO2_00M", 
                              "GPIO3_10M", 
                              "GPIO4_01M", 
                              "GPIO5_11M", 
                              "GPIO6_00L", 
                              "GPIO7_10L",
                              "GPIO2_01L",
                              "GPIO3_11L"])
def test_PINMUX_1_1(gpio_pin, seed_value,cpol,cpha,dir, request):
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)

    # Preload periph to send 0x00 initially; 
    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    # Drive 0x55 on DATA0 pin (2) when CS_N is asserted from the peripheral model. OKPE2 will sample the DATA0 pin and store the value in its RX SR 
    drive_data = seed_value 
    i = 0
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500
    pe.host_write_tx_bytes([seed_value])  # Preload TX FIFO with the seed value

    # Get past boot cycles
    wait_ready(pe, max_cycles)
    # step through the first fetch cycle
    pe.step_cycle()

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        print(f"OKPE: Cycle {pe.cycle}, State {pe.state}, pe_done {pe.pe_done}, cs_n {pe.sample_pin(1)}, sclk {pe.sample_pin(0)}, data0 {pe.sample_pin(gpio_pin)}")
        if pe.sample_pin(1) == 0:
            # Peripheral samples the shifted out bit on DATA0 
            periph.sample({gpio_pin})
        if pe.pe_done == 1:
            done = True
        pe.step_cycle()
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    received_data = periph.get_pinbuf_value(gpio_pin)
    if dir == "LSB":
        received_data = reverse_8bits(received_data)

    print(f"OKPE: Received data from GPIO{gpio_pin}: {received_data:#b}, expected: {seed_value:#b}")

    # 3. Automated Assertions
    assert received_data == seed_value, "Error: Peripheral failed to receive valid data from OKPE!"

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: pe_done not seen!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# DATA_SEG Tests
# DATA_SEG RX parameterized test 
# Test CLK=0/1, MODE=RX, LANES=1, PIN_SEL=0/1, TICKS=8 
# SCLK=GPIO0, CS=GPIO1, DATA0=GPIO2 [3], CPOL=0, CPHA=0, DIR=MSB
@pytest.mark.parametrize("sclk, pin_sel, seed_value", 
                         [(1,0,0x55),
                          (1,1,0xAA),
                          (0,0,0xEF),
                          (0,1,0xBE)],
                         ids=["SCLK1_PINSEL0", 
                              "SCLK1_PINSEL1", 
                              "SCLK0_PINSEL0", 
                              "SCLK0_PINSEL1"])
def test_DATA_SEG_1_1(sclk, pin_sel, seed_value, request):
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)

    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    # Drive 0x55 on DATA0 pin (2) when CS_N is asserted from the peripheral model. OKPE2 will sample the DATA0 pin and store the value in its RX SR 
    drive_data = seed_value 
    i = 0
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    periph_drive_pin = 2 if pin_sel == 0 else 3

    # Get past boot cycles
    wait_ready(pe, max_cycles)

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        # Is CS_N asserted? If so, drive the data pin with the next bit of drive_data
        if pe.sample_pin(1) == 0:
            # MSB first, drive pin DATA0 (2) with the next bit of drive_data
            print(f"OKPE: Reading GPIO{periph_drive_pin} with bit {(7-i)}:{get_bit(drive_data, 7-i):01b} of {drive_data:#b} at cycle {pe.cycle}")
            periph.drive({periph_drive_pin:get_bit(drive_data, 7-i)})
            i = (i + 1) % 8

        if pe.pe_done:
            break
        pe.step_cycle()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)
    pe.rx_sr = 0  # Clear RX shift register to ensure we read from RX FIFO

    # 3. Automated Assertions
    #print (f"OKPE: RX SR read: {pe.rx_sr:#04x}")
    #print (f"OKPE: RX SR read: {pe.host_read_rx_bytes(1,0)}")
    assert pe.host_read_rx_bytes(1,0) == [seed_value], "Error: Peripheral failed to receive valid data from OKPE!"

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: pe_done not seen!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# DATA_SEG Tests
# DATA_SEG RX parameterized test 
# Test CLK=0/1, MODE=RX, LANES=2, PIN_SEL=0/1, TICKS=4 
# SCLK=GPIO0, CS=GPIO1, DATA0=GPIO2,3 [4,5] CPOL=0, CPHA=0, DIR=MSB
@pytest.mark.parametrize("sclk, pin_sel, seed_value", 
                         [(1,0,0x55),
                          (1,1,0xAA),
                          (0,0,0xEF),
                          (0,1,0xBE)],
                         ids=["SCLK1_PINSEL0", 
                              "SCLK1_PINSEL1", 
                              "SCLK0_PINSEL0", 
                              "SCLK0_PINSEL1"])
def test_DATA_SEG_1_2(sclk, pin_sel, seed_value, request):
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)

    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    # Drive 0x55 on DATA0 pin (2) when CS_N is asserted from the peripheral model. OKPE2 will sample the DATA0 pin and store the value in its RX SR 
    drive_data = seed_value 
    i = 0
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # See note below: RX_SR shifts in 2 bits per TICK, so we need to drive one bit of the data on each of the two pins per cycle. DATA0 get the least significant bit of the two bits.
    # In other words:
    # seed_value -> [ b7 b6 b5 b4 b3 b2 b1 b0 ]  ->  [ DATA1 DATA0 ] [DATA1 DATA0 ] [ DATA1 DATA0 ] [ DATA1 DATA0 ]
    periph_drive_pins = [3, 2] if pin_sel == 0 else [5, 4]

    # Get past boot cycles
    wait_ready(pe, max_cycles)

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        # Is CS_N asserted? If so, drive the data pin with the next bit of drive_data
        if pe.sample_pin(1) == 0:
            # MSB first, drive pin DATA with the next bit of drive_data
            # RX_SR shifts in 2 bits per TICK, so we need to drive one bit of the data on each of the two pins per cycle. DATA0 get the least significant bit of the two bits. 
            for pin in periph_drive_pins:
                driven_bit_index = 7 - (i * 2 + periph_drive_pins.index(pin))
                print(f"OKPE: Reading GPIO{pin} with bit {(driven_bit_index)}:{get_bit(drive_data, driven_bit_index):01b} of {drive_data:#b} at cycle {pe.cycle}")
                periph.drive({pin:get_bit(drive_data, driven_bit_index)})
            i = (i + 1) % 4

        if pe.pe_done:
            break
        pe.step_cycle()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    print (f"OKPE: RX FIFO read: {pe.host_read_rx_bytes(1,0)}")
    assert pe.host_read_rx_bytes(1,0) == [seed_value], "Error: Peripheral failed to receive valid data from OKPE!"

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: pe_done not seen!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# DATA_SEG RX parameterized test 
# Test CLK=0/1, MODE=RX, LANES=4, PIN_SEL=0/1 (don't care), TICKS=2 
# SCLK=GPIO1, CS=GPIO2, DATA0=GPIO5,6,7,0  CPOL=0, CPHA=0, DIR=MSB/LSB
# Note: DATA0-3 are on GPIO5,6,7,0 which tests wrapping around the GPIO pins. 
# The peripheral model will drive the data on GPIO5-7 and GPIO0, and 
# OKPE2 will sample the data on those pins and store it in its RX SR. 
@pytest.mark.parametrize("sclk, pin_sel, dir, seed_value", 
                         [(1,0,"MSB",0x55),
                          (1,1,"MSB",0xAA),
                          (0,0,"MSB",0xEF),
                          (0,1,"MSB",0xBE),
                          (1,0,"LSB",0x12),
                          (1,1,"LSB",0x34),
                          (0,0,"LSB",0x82),
                          (0,1,"LSB",0x96),
                          ],
                         ids=["M_SCLK1_PINSEL0", 
                             "M_SCLK1_PINSEL1", 
                             "M_SCLK0_PINSEL0", 
                             "M_SCLK0_PINSEL1",
                             "L_SCLK1_PINSEL0",
                             "L_SCLK1_PINSEL1", 
                             "L_SCLK0_PINSEL0", 
                             "L_SCLK0_PINSEL1" ])
def test_DATA_SEG_1_4(sclk, pin_sel, dir, seed_value, request):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=IN P1=OUT P2=OUT P3=IN P4=IN P5=IN P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO1 CS=GPIO2 DATA0=GPIO5 CPOL=0 CPHA=0 DIR={dir}
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK={sclk} CS=0 MODE=RX LANES=4 PIN_SEL={pin_sel} TICKS=2
    DONE NOTIFY
    """

    # Assemble and load
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericPeripheralModel(bus)

    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    # Drive 'drive_data' on the data lanes (DATA0-3). OKPE2 will sample the DATA0-3 pins and 
    # store the value in its RX SR 
    # We can easily test DIR=MSB/LSB by reversing the nibbles (for LANES=4) of the seed_value before 
    # driving it on the data pins.
    if dir == "LSB":
        drive_data = swap_nibbles(seed_value)
    else:
        drive_data = seed_value 

    i = 0
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # Drive 4 bits of data on DATA0-3 pins (5,6,7,0) when CS_N is asserted 
    # from the peripheral model. OKPE2 will sample the DATA0-3 pins and 
    # store the value in its RX SR. We'll drive the upper nibble of the 
    # seed_value on the first cycle, and the lower nibble on the second cycle.
    # Note the LSB of the goes to DATA0 (GPIO5), and the MSB goes to DATA3 (GPIO0).
    periph_drive_pins = [0,7,6,5]  # DATA3, DATA2, DATA1, DATA0

    # Get past boot cycles
    wait_ready(pe, max_cycles)

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        # Is CS_N asserted? If so, drive the data pin with the next bit of drive_data
        if pe.sample_pin(1) == 0:
            # MSB first, drive pin DATA with the next bit of drive_data
            # RX_SR shifts in 4 bits per TICK, we drive the upper nibble of 
            # the seed_value on the first cycle, and the lower nibble on the second cycle. 
            # DATA0 gets the least(function) bit_count: Any significant bit of the nibble, 
            # and DATA3 gets the most significant bit of the nibble.
            for pin in periph_drive_pins:
                driven_bit_index = 7 - (i * 4 + periph_drive_pins.index(pin))
                print(f"OKPE: Reading GPIO{pin} with bit {(driven_bit_index)}:{get_bit(drive_data, driven_bit_index):01b} of {drive_data:#b} at cycle {pe.cycle}")
                periph.drive({pin:get_bit(drive_data, driven_bit_index)})
            i = (i + 1) % 2

        if pe.pe_done:
            break
        pe.step_cycle()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    print (f"OKPE: RX FIFO read: {pe.host_read_rx_bytes(1,0)}")
    assert pe.host_read_rx_bytes(1,0) == [seed_value], "Error: Peripheral failed to receive valid data from OKPE!"

    # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: pe_done not seen!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# DATA_SEG RX Sub-byte flush test
# Permute over MSB,LSB and tick count 1..7
@pytest.mark.parametrize("dir, ticks, expected_rx", 
                         [
                             ("MSB",1,0x1), 
                             ("MSB",2,0x3), 
                             ("MSB",3,0x6), 
                             ("MSB",4,0xD), 
                             ("MSB",5,0x1B), 
                             ("MSB",6,0x37), 
                             ("MSB",7,0x6F), 
                             ("LSB",1,0x00),
                             ("LSB",2,0x80),
                             ("LSB",3,0xC0),
                             ("LSB",4,0xE0),
                             ("LSB",5,0xF0), 
                             ("LSB",6,0x78),
                             ("LSB",7,0xBC) 
                             ],
                         ids=["MSB_1", 
                              "MSB_2",
                              "MSB_3",
                              "MSB_4",
                              "MSB_5",
                              "MSB_6",
                              "MSB_7",
                              "LSB_1",
                              "LSB_2",
                              "LSB_3",
                              "LSB_4",
                              "LSB_5",
                              "LSB_6",
                              "LSB_7",
                              ])
def test_DATA_SEG_2_1(dir, ticks, expected_rx, request):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=IN P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR={dir}
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=RX LANES=1 PIN_SEL=0 TICKS={ticks}
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 2 # TX periph is sending data only 
    p_clk_pin = 0
    p_rx_pin = 3
    p_tx_pin = 2

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericSerialModel(bus,8,p_mode,p_clk_pin,p_rx_pin,p_tx_pin)

    periph.write_tx_sr(0xDE)

    if dir == "MSB":
        periph.set_MSB_first(True)
    else:
        periph.set_MSB_first(False)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # Get past boot cycles
    wait_ready(pe, max_cycles)

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    pe.step_cycle()
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    okpe_bytes = pe.host_read_rx_bytes(1)
    print (f"PE received: {okpe_bytes[0]:#04x}")

    data_valid = pe.host_read_rx_bytes(1) == [expected_rx]
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from Serial Peripheral!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# DATA_SEG Multi-byte seamless shift 
# Verify TX_HOLD reload TX_SR from TX FIFO 
def test_DATA_SEG_2_2(request):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=32
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 1 # periph is receiving data, RX mode, on DATA0 (pin 2)
    p_clk_pin = 0
    p_rx_pin = 2
    p_tx_pin = 3

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = GenericSerialModel(bus,32,p_mode,p_clk_pin,p_rx_pin,p_tx_pin)

    # Data to send
    pe.host_write_tx_bytes([0xDE,0xAD,0xBE,0xEF])


    # VCD filename 
    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # Get past boot cycles
    wait_ready(pe, max_cycles)

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    p_bytes = periph.read_rx_sr()
    print (f"Serial peripheral received: {p_bytes:#04x}")

    data_valid = p_bytes == 0xDEADBEEF 
    assert True  ==  data_valid, "Error: Serial Periph failed to receive valid stream from OKPE!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test
