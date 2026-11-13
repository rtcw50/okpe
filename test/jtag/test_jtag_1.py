import os
import sys
import pytest
import inspect

sys.path.append("..")
sys.path.append("../../simasm")

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from jtag_model import JTAGModel

def asm_and_load(prog: str):
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)
    return pe,asm

def test_jtag_1():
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
    DATA CLK=1 CS=1 MODE=JTAG LANES=1 PIN_SEL=0 TICKS=32
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    tck=0
    tdi=2
    tdo=3
    tms=4
    jtag = JTAGModel(bus,32,tck,tdi,tdo,tms)
    pe.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 
    jtag.set_tx_out(0xDEADBEEF)

    # VCD filename 
    fname = str(inspect.currentframe().f_code.co_name) + ".vcd"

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
        jtag.sample()
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    jtag_recv = jtag.read_rx_sr()
    data_valid = (jtag_recv == 0x55AAEFBE) 
    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    okpe_bytes = pe.host_read_rx_bytes(4)
    for i in okpe_bytes:
        print (f"{i:#04x}")
    data_valid = pe.host_read_rx_bytes(4) == [0xDE,0xAD,0xBE,0xEF]
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from JTAG!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test
