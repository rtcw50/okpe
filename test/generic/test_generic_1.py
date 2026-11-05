import os
import sys
import pytest
import inspect

sys.path.append("..")
sys.path.append("../../simasm")

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from generic_peripheral_model import GenericPeripheralModel

def asm_and_load(prog: str):
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)
    return pe,asm


# Test for generic pulses and levels on SCLK and CS 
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
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0,1], 4, 100)
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    # cycles = pe.run_until_idle(500)
    pe.write_vcd(fname)

    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    p0_data_stream = periph.get_pinbuf_value(0)
    data_valid = (p0_data_stream & 0b001010101010101010101010101010
) == 0b001010101010101010101010101010
    cs_valid = periph.get_pinbuf_value(1) == 0b100000000000000000000000000001
  
 
    #print (f"{p0_data_stream.bit_length()}")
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
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0], 5, 100)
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
    data_valid = (sclk_stream & 0b110011001100110011001100110011001100110) == \
    0b110011001100110011001100110011001100110
 
    #print (f"{periph.get_pinbuf_value(0):#b}")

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
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        periph.sample([0], 5, 1000)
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
    data_valid = sclk_stream == 0b111110000011111000001111100000111110000011111000001111100000111110000011111000001111100000111110

 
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
    start_cyc = pe.cycle
    max_cycles = 1_000_000
    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    #pe.write_vcd(fname)

    # 3. Automated Assertions
    # 20Mhz system clock, desired 115200 baud rate
    # 20Mhz/115200 = 173.61 cycles/baud tick
    # Actual baud cycles is 17361 (100 ticks * 173.61) (4 preamble + 1 fetch cycle
    # = 17361 + 5 = 17366
    data_valid = cycles == 17366 
    #print (f"{cycles}") 

 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test
