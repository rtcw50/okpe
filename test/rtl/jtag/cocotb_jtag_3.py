import os
import sys
import random

sys.path.append("..")
from rtl_helpers import *
from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from jtag_full_model import JTAGFullModel


def asm_and_load(prog: str):
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)
    return pe,asm

@cocotb.test()
async def test_jtag_3_1(dut):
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

; 5. From Exit1-IR or Exit1-DR -> Shift-IR,DR (TMS sequence: 0, 1, 0)
;    (Remember: MODE=JTAG with PIN_SEL=1 already put the TAP into Exit1 on the final bit!)
DEFINE JTAG_EXIT1_TO_SHIFT_R
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=1   ; TMS=0 -> Pause-R 
    CONST CS=0 CLK=1 OE=1 VAL=4 TICKS=1   ; TMS=1 -> Exit2-R 
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=1   ; TMS=0 -> Shift-R 
ENDDEF

; SAMPLE_PRELOAD INST is 0xE (0b1110), send 1110 to tdi (GPIO2) LSB first
DEFINE JTAG_LOAD_IR_SAMPLE_PRELOAD
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=1  ; Bit 0, TDI=0, TMS=0 
    CONST CS=0 CLK=1 OE=1 VAL=1 TICKS=2  ; Bits 1,2: TDI=1, TMS=0 (2 ticks) 
    CONST CS=0 CLK=1 OE=1 VAL=5 TICKS=1  ; Bit 3: TDI=1, TMS=1 shifts to Exit1-IR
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
    JTAG_LOAD_IR_SAMPLE_PRELOAD
    RESET_RX_PTR
    JTAG_EXIT1_TO_IDLE

    ; Shift 256-bit DR (auto-exits to Exit1-DR on the 32nd bit!)
    JTAG_IDLE_TO_SHIFT_DR
    ; First 128 bits (no TMS toggle: PIN_SEL=0)
    DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=0 TICKS=128
    ; Next 128 bits for 256 total
    DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=1 TICKS=128
    ; Loop back to ShiftDR to prepare for shift out
    JTAG_EXIT1_TO_SHIFT_R
    

    ; Now shift out the BSR
    ; First 128 bits (no TMS toggle: PIN_SEL=0)
    DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=0 TICKS=128
    ; Next 128 bits for 256 total
    DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=1 TICKS=128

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


    # 0xE: SAMPLE_PRELOAD JTAG instruction  
    # 248 random bits shifted in and then shifted out
    # Shifted in data is not used.
    random.seed(81)
    # 31 bytes of data since the 0xE instruction is in the tx FIFO
    # FIFO is 32 bytes max and we're not ping-ponging the buffer
    shift_data = list(random.randbytes(32))

    await host.host_write_tx_bytes(shift_data)  # Preload TX FIFO 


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
    
    okpe_bytes = await host.host_read_rx_bytes(32)
    dut._log.info (f"Received: {[hex(b) for b in okpe_bytes]}")
    dut._log.info (f"Expected: {[hex(b) for b in shift_data]}")
    # Check pre-determined IDCODE (hardcoded in JTAGFullModel: 0xABCD1234)
    data_valid = okpe_bytes == shift_data 
    assert True  ==  data_valid, "Error: OKPE failed to receive valid stream from JTAG!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test
