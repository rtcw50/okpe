import os
import sys

sys.path.append("..")
from rtl_helpers import *
from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import CocotbBus 
from jtag_full_model import JTAGFullModel


@cocotb.test()
async def test_jtag_2_1(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=LSB
    CFG_RESERVED 0x0000
ENDDEF

; 1. TAP Reset -> Run-Test/Idle (5 ticks of TMS=1, then 1 tick of TMS=0)
DEFINE JTAG_RESET_TO_IDLE
    CONST CS=0 CLK=1 OE=1 VAL=4 TICKS=5   ; 5x TMS=1 -> Test-Logic-Reset
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=1   ; 1x TMS=0 -> Run-Test/Idle
ENDDEF

; 2. From Run-Test/Idle -> Shift-IR (TMS sequence: 1, 1, 0, 0)
DEFINE JTAG_IDLE_TO_SHIFT_IR
    CONST CS=0 CLK=1 OE=1 VAL=4 TICKS=2   ; TMS=1, 1 -> Select-DR-Scan -> Select-IR-Scan
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=2   ; TMS=0, 0 -> Capture-IR -> Shift-IR
ENDDEF

; 3. From Run-Test/Idle -> Shift-DR (TMS sequence: 1, 0, 0)
DEFINE JTAG_IDLE_TO_SHIFT_DR
    CONST CS=0 CLK=1 OE=1 VAL=4 TICKS=1   ; TMS=1    -> Select-DR-Scan
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=2   ; TMS=0, 0 -> Capture-DR -> Shift-DR
ENDDEF

; 4. From Exit1-IR or Exit1-DR -> Update -> Run-Test/Idle (TMS sequence: 1, 0)
;    (Remember: MODE=JTAG with PIN_SEL=1 already put the TAP into Exit1 on the final bit!)
DEFINE JTAG_EXIT1_TO_IDLE
    CONST CS=0 CLK=1 OE=1 VAL=4 TICKS=1   ; TMS=1 -> Update-DR / Update-IR
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=1   ; TMS=0 -> Run-Test/Idle
ENDDEF

DEFINE RESET_RX_PTR
    GOTO @NEXT_SEG RST_RX  ; A GOTO or JMP_AL segment is a zero-cycle segment due to prefetching
@NEXT_SEG:
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG
start_frame:
    JTAG_RESET_TO_IDLE

    ; Load 4-bit IR (auto-exits to Exit1-IR on the 4th bit!)
    JTAG_IDLE_TO_SHIFT_IR
    DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=1 TICKS=4
    RESET_RX_PTR
    JTAG_EXIT1_TO_IDLE

    ; Shift 32-bit DR (auto-exits to Exit1-DR on the 32nd bit!)
    JTAG_IDLE_TO_SHIFT_DR
    DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=1 TICKS=32
    JTAG_EXIT1_TO_IDLE

    DONE RST_TX RST_RX NOTIFY

    """

 # Assemble and load

    clock = Clock(dut.clk, 50, unit="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    await host.load_int_list(ram_image)

    bus = CocotbBus(dut, host)
    jtag = JTAGFullModel(bus,tck=0,tdi=2,tdo=3,tms=4)


    # 0xD: IDCODE JTAG instruction  
    # IDCODE is captureed and shifted out.
    # Shifted in data is not used.
    await host.host_write_tx_bytes([0xD,0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 


    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 10000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)

        status = host.read_status()
        jtag.sample()

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break

    # 3. Automated Assertions
    
    okpe_bytes = await host.host_read_rx_bytes(4)
    for i in okpe_bytes:
        dut._log.info (f"{i:#04x}")
    # Check pre-determined IDCODE (hardcoded in JTAGFullModel: 0xABCD1234)
    data_valid = okpe_bytes == [0x34,0x12,0xCD,0xAB]
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from JTAG!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test
