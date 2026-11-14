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

@pytest.mark.parametrize("pin_sel", 
                         [(0), (1) ],
                         ids=["TMS_NON_CONT", "TMS_CONT" ])
def test_jtag_1(pin_sel, request):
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
    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    tms_history = []
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # Get past boot cycles
    while not pe.pe_ready:
        pe.step_cycle()

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        jtag.sample()
        # capture a short history of TMS
        tms_history.append(pe.sample_pin(tms))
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

    
    if pin_sel == 1:
        # Check that TMS was asserted for 3 cycles (for 32-bit JTAG transaction)
        assert tms_history.count(1) >= 3, "Error: TMS was not asserted for 3 cycles during JTAG transaction!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"

    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@pytest.mark.parametrize("pin_sel, dir", 
                         [(0,"MSB"), 
                          (1,"MSB"),
                          (0,"LSB"), 
                          (1,"LSB") ],
                         ids=["TMS_NCONT_MSB", 
                              "TMS_CONT_MSB", 
                              "TMS_NCONT_LSB", 
                              "TMS_CONT_LSB" ])
def test_jtag_2(pin_sel, dir, request):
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
    pe,asm = asm_and_load(prog)

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    tck=0
    tdi=2
    tdo=3
    tms=4
    jtag = JTAGModel(bus,8,tck,tdi,tdo,tms)

    pe.host_write_tx_bytes([0x55])  # Preload TX FIFO 
    jtag.set_tx_out(0xDE)

    if dir == "MSB":
        jtag.set_MSB_first(True)
    else:
        jtag.set_MSB_first(False)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # 2. Run the Program 
    done = False
    tms_history = []
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 500

    # Get past boot cycles
    while not pe.pe_ready:
        pe.step_cycle()

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        jtag.sample()
        # capture a short history of TMS
        tms_history.append(pe.sample_pin(tms))
    # pe_done should be asserted at this point
    if pe.pe_done == 1:
        done = True
    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    # 3. Automated Assertions
    jtag_recv = jtag.read_rx_sr()
    print(f"JTAG received::{jtag_recv:#04x}")
    if dir == "MSB":
        data_valid = (jtag_recv == 0xA)
    else:
        data_valid = (jtag_recv == 0x15)
    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, "Error: Peripheral failed to receive valid stream from OKPE!"
    
    okpe_bytes = pe.host_read_rx_bytes(1)
    for i in okpe_bytes:
        print (f"PE received: {i:#04x}")
    if dir == "MSB":
        data_valid = pe.host_read_rx_bytes(1) == [0x1B]
    else:
        # See note in architecture.md 8-bit Serialize Deserialize Operation on the the 
        # upper nibble of the 8-bit shift register is 0xF
        data_valid = pe.host_read_rx_bytes(1) == [0xF0]
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from JTAG!"

    
    if pin_sel == 1:
        # Check that TMS was asserted for 3 cycles (for 32-bit JTAG transaction)
        assert tms_history.count(1) >= 3, "Error: TMS was not asserted for 3 cycles during JTAG transaction!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test
