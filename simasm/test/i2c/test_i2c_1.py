import os
import sys
import pytest
import inspect

sys.path.append("../..")
sys.path.append("../../../test")

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from i2c_model import I2CModel


def test_i2c_1(request):
    spi_prog = f"""
DEFINE I2C_BOOT_CONFIG
    CFG_CLK      INT=4 FRAC=0
    CFG_PINS     P0=OD P1=OUT P2=OD P3=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=1 CPHA=1 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

DEFINE START
    ; Drive the I2C Start condition
    CONST_SEG CLK=0 CS=0 OE=1 VAL=1 TICKS=1
    CONST_SEG CLK=0 CS=0 OE=1 VAL=0 TICKS=1
ENDDEF

DEFINE SEND_ADDR
    ; Send the device address and R/W bit
    DATA CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=8
ENDDEF

DEFINE SEND_DATA
    DATA CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=8
ENDDEF

DEFINE SEND_DATA_16
    DATA CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=16
ENDDEF

DEFINE ACK_WAIT
    CONST CS=0 CLK=1 OE=0 VAL=0 TICKS=1
    WAIT CS=0 CLK=0 OE=0 POL=0 PIN=GPIO2 TIMEOUT=10
ENDDEF

DEFINE CLOCK_STRETCH_WAIT
    WAIT CS=0 CLK=0 OE=0 POL=1 PIN=GPIO0 TIMEOUT=10
ENDDEF

DEFINE STOP
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=1 ; Gives I2CModel SCL edge to release ACK; drives SDA=0, returns
    CONST CS=0 CLK=0 OE=1 VAL=0 TICKS=1 ; With SCL=1 held steady, raises SDA=0
    CONST CS=0 CLK=0 OE=1 VAL=1 TICKS=1 ; With SCL=1 held steady, raises SDA=1 (STOP)
ENDDEF


; Program starts here (Word 0x00)
I2C_BOOT_CONFIG
; send addr and 1 byte of data
start_frame:
    START
    SEND_ADDR
    ACK_WAIT
    CLOCK_STRETCH_WAIT
    SEND_DATA
    ACK_WAIT
    SEND_DATA_16
    ACK_WAIT
    STOP
    DONE      RST_TX RST_RX NOTIFY
    """

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(spi_prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    i2c = I2CModel(bus, device_addr=0x19, scl_pin=0, sda_pin=2, cpol=1, cpha=1)


    to_i2c =[0x32, 0x3, 0xDE, 0XAD] # Device address 0x19 + 0(W) R/W bit, regnum to read or write, 16-bit payload to device 
    i2c_exp = 0xDEAD

    pe.host_write_tx_bytes(to_i2c)  # Preload TX FIFO 

    fname = request.node.name + ".vcd"

    # 2. Run the Program 
    done = False
    # i2c pullups required
    pe.set_external_pullup([0,2])
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # Get past boot cycles
    while not pe.pe_ready:
        pe.step_cycle()

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        i2c.sample()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # Automated Assertions
    print(f"I2C Received: {i2c.regfile.r[3]:#04x}")
    print(f"Expected: {i2c_exp:#04x}")

    # Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that spi got data from OKPE
    valid_data = i2c.regfile.r[3] == i2c_exp
    assert valid_data == True, "Error: I2C failed to receive data from OKPE!"

  #  valid_data = pe.host_read_rx_bytes(4) == from_i2c 
  #  assert valid_data == True, "Error: OKPE failed to receive data from SPI!"

    print("\n[TEST PASSED] OKPE Master successfully spoke to SPI Peripheral Model!")
    asm.reset()  # Reset the assembler state for the next test
