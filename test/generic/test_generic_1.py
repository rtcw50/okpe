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


# tmp_path is a pytest fixture that provides a temporary directory for test outputs
def test_generic_basic():
    spi_prog = """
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
    ram_image = asm.assemble(spi_prog)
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

