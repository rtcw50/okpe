import os
import sys

sys.path.append("..")
from rtl_helpers import *

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import CocotbBus 
from spi_peripheral_model import SPIPeripheralModel
from quad_spi_flash_fast_read_model import QuadSPIFlashFastReadModel



@cocotb.test()
@cocotb.parametrize(
    (

        ("cpol_val", "cpha_val"), 
        [
        (0,0), 
        (0,1), 
        (1,0), 
        (1,1)
        ],
    )
)
async def test_spi_txrx_msb(dut, cpol_val, cpha_val):
    prog = f"""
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
    clock = Clock(dut.clk, 50, unit="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    await host.load_int_list(ram_image)

    bus = CocotbBus(dut, host)

    spi = SPIPeripheralModel(bus, sck_pin=0, cs_pin=1, mosi_pin=2, miso_pin=3, cpol=cpol_val, cpha=cpha_val, msb_first=True)

    # Init data to send and receive
    to_spi =[0x55,0xAA,0xEF,0xBE]  
    from_spi = [0xDE,0xAD,0xBE,0xEF]
    await host.host_write_tx_bytes(to_spi)  # Preload TX FIFO 
    spi.set_tx_bytes(from_spi)      # Preload the SPI transmit buffer


    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 1000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)
        status = host.read_status()

        spi.sample()

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break
        

    # Automated Assertions
    dut._log.info(f"SPI Received Bytes: {[hex(b) for b in spi.read_rx_bytes()]}")
    dut._log.info(f"SPI Received Bits: {spi.read_rx_bits():#b}")
    dut._log.info(f"Expected: {[hex(b) for b in to_spi]}")
    received_bytes = await host.host_read_rx_bytes(4)
    dut._log.info(f"OKPE Received Bytes: {[hex(b) for b in received_bytes]}")
    dut._log.info(f"Expected: {[hex(b) for b in from_spi]}")

    # Host Verification: Assert completion and inspect RX FIFO

    # Check that spi got data from OKPE
    valid_data = spi.read_rx_bytes() == to_spi 
    assert valid_data == True, "Error: SPI failed to receive data from OKPE!"

    valid_data = await host.host_read_rx_bytes(4) == from_spi

    assert valid_data == True, "Error: OKPE failed to receive data from SPI!"

    print("\n[TEST PASSED] OKPE Master successfully spoke to SPI Peripheral Model!")
    asm.reset()  # Reset the assembler state for the next test


# Reads 32 bytes from QSPI Flash (flash memory model has been written with random data)
#
@cocotb.test()
async def test_spi_flash_fast_read(dut):
    prog = f"""
; =============================================================================
; QSPI Flash Fast Read (0xEB):
;   1. 8-bit Command on DATA0 (1 lane, 8 ticks)
;   2. 24-bit Address on DATA[3:0] (4 lanes, 6 ticks)
;   3. 8 Dummy Clocks with DATA[3:0] in High-Z
;   4. Read 32 Bytes (256 bits) on DATA[3:0] (4 lanes, 64 ticks)
; =============================================================================

DEFINE QSPI_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT DEFAULT=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

QSPI_CONFIG

qspi_fast_read:
    DATA   CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=8    ; 8-bit Cmd
    DATA   CS=0 CLK=1 MODE=TX LANES=4 PIN_SEL=0 TICKS=6    ; 24-bit Addr
    CONST  CS=0 CLK=1 OE=0    VAL=0            TICKS=8    ; 8 Dummy Clocks (Hi-Z)
    DATA   CS=0 CLK=1 MODE=RX LANES=4 PIN_SEL=0 TICKS=64   ; Read 32 Bytes
    CONST  CS=1 CLK=0 OE=0    VAL=0            TICKS=1    ; Deassert CS_N
    DONE   NOTIFY RST_TX RST_RX  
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

    qspi = QuadSPIFlashFastReadModel(bus, sclk_pin=0, cs_pin=1, data_pins=[2,3,4,5], cpol=0, cpha=0)


    # Data in flash to compare against
    from_spi = []
    for i in range(32):
        from_spi.append(qspi.flash_memory.read_byte(qspi.FLASH_ADDRESS+i))

    to_spi =[0xEB,0xC1,0xA5,0x50] # CMD:0xEB, ADDR: 0xC1A550  

    await host.host_write_tx_bytes(to_spi)  # Preload TX FIFO 


    # 2. Run the Program 
    await host.trigger_go(reconfig=True)

    while not host.read_status()["pe_ready"]:
        await FallingEdge(dut.clk)

    i = 0
    max_cycles = 1000
    for cyc in range(1,max_cycles):
        await FallingEdge(dut.clk)
        status = host.read_status()

        qspi.sample()

        if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
            break


    # Automated Assertions
    received_bytes = await host.host_read_rx_bytes(32)
    dut._log.info(f"OKPE Received Bytes: {[hex(b) for b in received_bytes]}")
    dut._log.info(f"Expected: {[hex(b) for b in from_spi]}")

    # Host Verification: Assert completion and inspect RX FIFO

    valid_data = received_bytes == from_spi
    assert valid_data == True, "Error: OKPE failed to receive correct data from SPI!"

    dut._log.info("\n[TEST PASSED] OKPE Master successfully spoke to SPI Peripheral Model!")
    asm.reset()  # Reset the assembler state for the next test