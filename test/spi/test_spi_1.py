import os
import sys
import pytest
import inspect

sys.path.append("..")
sys.path.append("../../simasm")

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from spi_peripheral_model import SPIPeripheralModel


# tmp_path is a pytest fixture that provides a temporary directory for test outputs
def test_spi_basic():
    spi_prog = """
DEFINE SPI_BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

DEFINE MY_PREAMBLE
    CONST_SEG CS=0 CLK=1 OE=1 VAL=1 TICKS=20
    CONST_SEG CS=0 CLK=1 OE=1 VAL=0 TICKS=2
    CONST_SEG CS=0 CLK=1 OE=1 VAL=1 TICKS=10
ENDDEF

; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    MY_PREAMBLE
    DATA_SEG  CS=0 CLK=1 MODE=TX LANES=1 RX_PIN=0 TICKS=80
    CONST_SEG CS=1 CLK=0 OE=1 VAL=0 TICKS=1
    DONE      RST_TX RST_RX NOTIFY
    """

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(spi_prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    periph = SPIPeripheralModel(bus, sck_pin=0, cs_pin=1, mosi_pin=4, miso_pin=5)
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
        periph.sample()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    # cycles = pe.run_until_idle(500)
    pe.write_vcd(fname)

    # 3. Automated Assertions
    print(f"Peripheral Received Bytes: {[hex(b) for b in periph.received_bytes]}")

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that Peripheral heard 0x55 from OKPE
    assert 0x55 in periph.received_bytes, "Error: Peripheral failed to receive 0x55 from OKPE!"

    
    print("\n[TEST PASSED] OKPE Master successfully spoke SPI to the Peripheral Model!")
    #Assembler.reset()  # Reset the assembler state for the next test

