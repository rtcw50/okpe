import os
import sys
import pytest
import inspect

sys.path.append("../..")
sys.path.append("../../../test")

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from uart_model import UartModel


# Test UART 8N1 TX and RX capability of OKPE:
#   1. OKPE transmits 0x89 (8N1, LSB-first, 115200 baud) on DATA0 (GPIO2).
#   2. UartModel (running on its own 115200 baud clock) receives 0x89 on GPIO2
#      and echoes 0x89 back on DATA1 (GPIO3).
#   3. OKPE waits for the Start bit on GPIO3, samples the 8 data bits in the
#      center of each bit period, verifies the Stop bit, and stores 0x89 in RX_BUF[0].
def test_uart_1(request):
    uart_prog = f"""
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
    asm = OKPE2Assembler()
    ram_image = asm.assemble(uart_prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)

    # Attach Bus and UART Peripheral Model (OKPE TX=GPIO2 -> UART RX=2, UART TX=3 -> OKPE RX=GPIO3)
    bus = PythonSimBus(pe)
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

    pe.host_write_tx_bytes(to_uart)  # Preload TX_BUF[0]

    fname = request.node.name + ".vcd"

    # Run the Program
    done = False
    pe.trigger_go(reconfig=True)
    start_cyc = pe.cycle
    max_cycles = 10000

    # Get past boot cycles
    while not pe.pe_ready:
        pe.step_cycle()

    while pe.state != pe.STATE_IDLE and (pe.cycle - start_cyc) < max_cycles:
        pe.step_cycle()
        uart.sample(pe.cycle)
        if pe.pe_done == 1:
            done = True

    # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
    pe.step_cycle()
    cycles = pe.cycle - start_cyc
    pe.write_vcd(fname)

    print(f"UART Model Received Bytes: {[hex(b) for b in uart.read_rx_bytes()]}")
    print(f"OKPE Received Bytes:       {[hex(b) for b in pe.host_read_rx_bytes(1)]}")

    # Automated Assertions
    assert done, "Timeout: Engine never asserted pe_done!"
    assert uart.read_rx_bytes() == to_uart, "Error: UartModel failed to receive correct byte from OKPE!"
    assert pe.host_read_rx_bytes(1) == [from_uart_exp], "Error: OKPE failed to receive echoed byte from UartModel!"

    print("\n[TEST PASSED] OKPE Master successfully completed 8N1 UART TX + RX echo transaction!")
    asm.reset()
