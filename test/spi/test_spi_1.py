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


@pytest.mark.parametrize("cpol_val, cpha_val", 
                         [(0,0), (0,1), (1,0), (1,1)],
                         ids=["CPOL0_CPHA0", "CPOL0_CPHA1", "CPOL1_CPHA0", "CPOL1_CPHA1"])
def test_spi_txrx_msb(cpol_val, cpha_val, request):
    spi_prog = f"""
DEFINE SPI_BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL={cpol_val} CPHA={cpha_val} DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    DATA_SEG  CS=0 CLK=1 MODE=TXRX LANES=1 PIN_SEL=1 TICKS=32
    DONE      RST_TX RST_RX NOTIFY
    """

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(spi_prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    spi = SPIPeripheralModel(bus, sck_pin=0, cs_pin=1, mosi_pin=2, miso_pin=3, cpol=cpol_val, cpha=cpha_val, msb_first=True)


    to_spi =[0x55,0xAA,0xEF,0xBE]  
    from_spi = [0xDE,0xAD,0xBE,0xEF]
    pe.host_write_tx_bytes(to_spi)  # Preload TX FIFO 
    spi.set_tx_bytes(from_spi)      # Preload the SPI transmit buffer

    fname = request.node.name + ".vcd"

    # 2. Run the Program 
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # Get past boot cycles
    while not pe.pe_ready:
        pe.step_cycle()

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        spi.sample()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # Automated Assertions
    print(f"SPI Received Bytes: {[hex(b) for b in spi.read_rx_bytes()]}")
    print(f"SPI Received Bits: {spi.read_rx_bits():#b}")
    print(f"Expected: {[hex(b) for b in to_spi]}")
    print(f"OKPE Received Bytes: {[hex(b) for b in pe.host_read_rx_bytes(4)]}")
    print(f"Expected: {[hex(b) for b in from_spi]}")

    # Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that spi got data from OKPE
    valid_data = spi.read_rx_bytes() == to_spi 
    assert valid_data == True, "Error: SPI failed to receive data from OKPE!"

    valid_data = pe.host_read_rx_bytes(4) == from_spi
    assert valid_data == True, "Error: OKPE failed to receive data from SPI!"

    print("\n[TEST PASSED] OKPE Master successfully spoke to SPI Peripheral Model!")
    asm.reset()  # Reset the assembler state for the next test

