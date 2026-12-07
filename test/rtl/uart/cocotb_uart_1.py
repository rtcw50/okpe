import os
import sys

sys.path.append("..")
from rtl_helpers import *

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import CocotbBus 
from uart_model import UartModel



# Test UART 8N1 TX and RX capability of OKPE: 
#   1. OKPE transmits 0x89 (8N1, LSB-first, 115200 baud) on DATA0
#   (GPIO2).  
#   2. UartModel (running on its own 115200 baud clock) receives 0x89
#   on GPIO2 and echoes 0x89 back on DATA1 (GPIO3).
#   3. OKPE waits for the Start bit on GPIO3, samples the 8 data bits 
#   in the center of each bit period, verifies the Stop bit, and 
#   stores 0x89 in RX_BUF[0].

@cocotb.test()
async def test_uart_1(dut):
    prog = f"""
DEFINE UART_BOOT_CONFIG
    ; 20 MHz / 115200 baud = 173.611 -> INT=173, FRAC=156
    CFG_CLK      INT=173 FRAC=156
    ; GPIO2 (DATA0) = UART TX (Push-Pull Out), GPIO3 (DATA1) = UART RX (Input)
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN
    ; CPOL=0, CPHA=0 (samples RX at mid-bit Phase 0!), DIR=LSB (UART is LSB-first)
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=LSB
    CFG_RESERVED 0x0000
ENDDEF

DEFINE UART_TX_BYTE
    CONST CS=1 CLK=0 OE=1 VAL=1 TICKS=2               ; Idle high (mark) for 2 ticks
    CONST CS=1 CLK=0 OE=1 VAL=0 TICKS=1               ; Start bit (0) for 1 tick
    DATA  CS=1 CLK=0 MODE=TX LANES=1 PIN_SEL=0 TICKS=8 ; 8 Data bits (LSB first) on DATA0
    CONST CS=1 CLK=0 OE=1 VAL=1 TICKS=1               ; Stop bit (1) for 1 tick
ENDDEF

DEFINE UART_RX_BYTE
    WAIT  CS=1 CLK=0 OE=1 POL=0 PIN=GPIO3 TIMEOUT=0   ; Wait for falling Start bit on GPIO3 (DATA1)
    CONST CS=1 CLK=0 OE=1 VAL=1 TICKS=1               ; Wait 1 baud tick across Start bit to reach Bit 0 boundary
    DATA  CS=1 CLK=0 MODE=RX LANES=1 PIN_SEL=1 TICKS=8 ; Sample 8 Data bits at mid-bit (CPHA=0) on DATA1
    CONST CS=1 CLK=0 OE=1 VAL=1 TICKS=1               ; Wait 1 baud tick across Stop bit
ENDDEF

; Program starts here (Word 0x00)
UART_BOOT_CONFIG

start_frame:
    UART_TX_BYTE
    UART_RX_BYTE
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
    uart = UartModel(
        bus,
        uart_mode="8N1",
        uart_baud=115200,
        uart_rx_pin=2,
        uart_tx_pin=3,
        auto_echo=True,
        turnaround_bits=2,
    )

    # Transmit a byte to the UART and expect it echoed back
    to_uart = [0x89]
    from_uart_exp = 0x89

    await host.host_write_tx_bytes(to_uart)  # Preload TX FIFO 

    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 10000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)

        status = host.read_status()
        uart.sample(cyc)

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break
        

    # Automated Assertions
    dut._log.info(f"UART Model Received Bytes: {[hex(b) for b in uart.read_rx_bytes()]}")
    received_bytes = await host.host_read_rx_bytes(1)
    dut._log.info(f"OKPE Received Bytes:       {[hex(b) for b in received_bytes]}")

    # Automated Assertions
    assert uart.read_rx_bytes() == to_uart, "Error: UartModel failed to receive correct byte from OKPE!"
    assert received_bytes == [from_uart_exp], "Error: OKPE failed to receive echoed byte from UartModel!"

    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed 8N1 UART TX + RX echo transaction!")
    asm.reset()
