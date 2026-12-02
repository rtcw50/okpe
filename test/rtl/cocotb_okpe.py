import os
import sys
from typing import List, Optional, Union

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, Timer

# Allow importing okpe_sim.py, okpe_asm.py, test_framework.py, and protocol BFMs
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT_DIR, "simasm"))
sys.path.insert(0, os.path.join(ROOT_DIR, "test"))
sys.path.insert(0, os.path.join(ROOT_DIR, "test/generic"))
 
from okpe_sim import OKPE2Simulator
from okpe_asm import OKPE2Assembler
from test_framework import CocotbBus
from generic_peripheral_model import GenericPeripheralModel


class TTHostBridgeDriver:
    """
    Drives tt_um_okpe2 via the 8-bit ui_in / uo_out Tiny Tapeout Host Bridge.
    Exposes the same high-level API as OKPE2Simulator so tests can run unchanged.
    """

    def __init__(self, dut):
        self.dut = dut
        self.stb_state = 0
        self.dut.ui_in.value = 0
        self.dut.ena.value = 1
        self.dut.ext_drive_en.value = 0
        self.dut.ext_drive_val.value = 0
        self.dut.ext_pullup.value = 0

    async def reset(self):
        self.dut.rst_n.value = 0
        self.dut.ui_in.value = 0
        self.stb_state = 0
        await ClockCycles(self.dut.clk, 5)
        self.dut.rst_n.value = 1
        await ClockCycles(self.dut.clk, 3)

    async def _strobe(self, mode: int, payload: int):
        """Flips ui_in[5] (HOST_STB) and waits 3 clk cycles for 2-FF sync + execution."""
        self.stb_state ^= 1
        ui_val = ((mode & 0x3) << 6) | ((self.stb_state & 0x1) << 5) | (payload & 0x1F)
        self.dut.ui_in.value = ui_val
        await ClockCycles(self.dut.clk, 4)

    async def set_base_addr(self, base_cmd: int, fine_offset: int = 0):
        """
        base_cmd: 0=0x00 (DESC_RAM), 1=0x20 (DESC_RAM2), 2=0x40 (TX_BUF), 3=0x60 (RX_BUF)
        """
        await self._strobe(mode=0b00, payload=(base_cmd & 0x3))
        if fine_offset:
            await self._strobe(mode=0b00, payload=(0x10 | (fine_offset & 0xF)))

    async def write_byte_autoinc(self, byte_val: int):
        hi_nib = (byte_val >> 4) & 0xF
        lo_nib = byte_val & 0xF
        await self._strobe(mode=0b01, payload=hi_nib)
        await self._strobe(mode=0b10, payload=lo_nib)

    async def load_int_list(self, int_list: List[int]):
        """Writes 16-bit little-endian words to DESC_RAM (0x00..0x3F) via ui_in[7:0]."""
        await self.set_base_addr(0)
        for idx, word in enumerate(int_list):
            if idx == 16:
                await self.set_base_addr(1)
            await self.write_byte_autoinc(word & 0xFF)
            await self.write_byte_autoinc((word >> 8) & 0xFF)

    async def host_write_tx_bytes(self, data: Union[bytes, bytearray, List[int]], offset: int = 0):
        """Writes bytes into TX_BUF (0x40..0x5F)."""
        await self.set_base_addr(2, fine_offset=(offset & 0xF))
        for b in data:
            await self.write_byte_autoinc(b & 0xFF)

    async def host_read_rx_bytes(self, length: int, offset: int = 0) -> List[int]:
        """Reads bytes from RX_BUF (0x60..0x7F) across uo_out[7:0]."""
        await self.set_base_addr(3, fine_offset=(offset & 0xF))
        # Put bridge output mux into RAM readback mode (mode=11, payload[0]=1) without toggling strobe
        ui_val = (0b11 << 6) | (self.stb_state << 5) | 0x01
        self.dut.ui_in.value = ui_val
        await ClockCycles(self.dut.clk, 3)

        result = []
        for _ in range(length):
            result.append(int(self.dut.uo_out.value) & 0xFF)
            # Toggle strobe in mode=11, payload=1 to auto-increment HOST_ADDR
            await self._strobe(mode=0b11, payload=0x01)

        # Return mux to status mode
        self.dut.ui_in.value = (0b00 << 6) | (self.stb_state << 5)
        await ClockCycles(self.dut.clk, 3)
        return result

    async def trigger_go(self, reconfig: bool = False):
        cmd = 0b0110 if reconfig else 0b0100
        await self._strobe(mode=0b00, payload=cmd)

    async def trigger_abort(self):
        await self._strobe(mode=0b00, payload=0b0101)

    def read_status(self) -> dict:
        val = int(self.dut.uo_out.value) & 0xFF
        return {
            "pe_ready": (val >> 0) & 1,
            "pe_busy": (val >> 1) & 1,
            "pe_done_sticky": (val >> 2) & 1,
            "tx_buf_half": (val >> 3) & 1,
            "rx_buf_half": (val >> 4) & 1,
            "tx_half_sticky": (val >> 5) & 1,
            "rx_half_sticky": (val >> 6) & 1,
            "host_ack": (val >> 7) & 1,
        }

    async def run_until_idle(self, max_cycles: int = 50000, on_cycle_cb=None) -> int:
        # match wait_ready() behavior from okpe_sim.py, but with optional callback on each cycle
        while not self.read_status()["pe_ready"]:
            await RisingEdge(self.dut.clk)
            await Timer(1, units="ns")  # Wait for uo_out to settle

        for cyc in range(max_cycles):
            await RisingEdge(self.dut.clk)
            await Timer(1, units="ns")  # Wait for uo_out to settle
            status = self.read_status()
            if on_cycle_cb is not None and status["pe_ready"]:
                on_cycle_cb()
            if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
                return cyc
        raise TimeoutError(f"OKPE2 did not return to IDLE within {max_cycles} cycles")


# -----------------------------------------------------------------------------
# Cocotb Verification Tests
# -----------------------------------------------------------------------------

@cocotb.test()
async def test_bridge_ram_read_write_and_spi_loopback(dut):
    """
    Verifies tt_host_bridge RAM loading, TX_BUF write, SPI Mode 0 full-duplex
    loopback on DATA0 (GPIO2), and RX_BUF readback against okpe_sim.py.
    """
    clock = Clock(dut.clk, 50, units="ns")  # 20 MHz
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Program:
    # 0x00: CFG_CLK = 0x0400 (INT=4, FRAC=0)
    # 0x01: CFG_PINS = 0x0017 (GPIO0=PP SCLK, GPIO1=PP CS_N, GPIO2=PP DATA0)
    # 0x02: CFG_PINMUX = (1<<10)|(0<<7)|(0<<5)|(0<<4)|(2<<1)|1 = 0x0405 (MSB-first, DATA0=GPIO2)
    # 0x03: CFG_RSVD = 0x0000
    # 0x04: DATA_SEG TXRX (10), 1-lane (00), PIN_SEL=0 (loopback on DATA0), 16 ticks (15) -> 0x580F
    # 0x05: CTRL_SEG DONE (00) with NOTIFY=1 -> 0xC800
    prog = [0x0400, 0x0015, 0x0405, 0x0000, 0x580F, 0xC800]
    tx_data = [0xA5, 0x3C]

    # 1. Run Golden Python Simulator
    sim = OKPE2Simulator()
    sim.load_int_list(prog)
    sim.host_write_tx_bytes(tx_data)
    sim.trigger_go(reconfig=True)
    sim.run_until_idle()
    golden_rx = sim.host_read_rx_bytes(2)

    # 2. Run Verilator RTL through tt_host_bridge
    await host.load_int_list(prog)
    await host.host_write_tx_bytes(tx_data)
    await host.trigger_go(reconfig=True)
    await host.run_until_idle()
    rtl_rx = await host.host_read_rx_bytes(2)

    assert rtl_rx == golden_rx == tx_data, f"Mismatch! RTL={rtl_rx}, Golden={golden_rx}"


@cocotb.test()
async def test_jtag_auto_exit_and_loop(dut):
    """
    Verifies DATA_SEG in JTAG mode (DIR_MODE=11, PIN_SEL=1 auto-TMS on final tick)
    and CTRL_SEG LOOP (JMP_CNT) matching okpe_sim.py.
    """
    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Drive external TDO (DATA1 = GPIO3) high via pull-up
    dut.ext_pullup.value = (1 << 3)

    # 0x00: CFG_CLK = 0x0200 (INT=2)
    # 0x01: CFG_PINS = GPIO0(SCLK)=PP, GPIO1(CS_N)=PP, GPIO2(TDI)=PP, GPIO3(TDO)=IN, GPIO4(TMS)=PP -> 0x0115
    # 0x02: CFG_PINMUX = CS_N=1, SCLK=0, DATA0=2, LSB-first (0) -> 0x0404
    # 0x03: CFG_RSVD = 0x0000
    # 0x04: DATA_SEG JTAG (11), 1-lane (00), PIN_SEL=1 (auto-exit TMS=1 on last tick), 8 ticks (7) -> 0x5C87
    # 0x05: CTRL_SEG DONE with NOTIFY=1 -> 0xC800
    prog = [0x0200, 0x0115, 0x0404, 0x0000, 0x5C87, 0xC800]
    tx_data = [0x96]

    sim = OKPE2Simulator()
    sim.set_external_pullup([3], True)
    sim.load_int_list(prog)
    sim.host_write_tx_bytes(tx_data)
    sim.trigger_go(reconfig=True)
    sim.run_until_idle()
    golden_rx = sim.host_read_rx_bytes(1)

    await host.load_int_list(prog)
    await host.host_write_tx_bytes(tx_data)
    await host.trigger_go(reconfig=True)
    await host.run_until_idle()
    rtl_rx = await host.host_read_rx_bytes(1)

    assert rtl_rx == golden_rx == [0xFF], f"JTAG RX mismatch: RTL={rtl_rx}, Golden={golden_rx}"

# Test for generic pulses and levels on SCLK and CS 
# Note NOTIFY on final loop which cause pe_done on final sclk falling edge
@cocotb.test()
async def test_generic_basic(dut):

    prog = """
DEFINE SPI_BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Send pulse without TX_SR data
DEFINE SEND_13_PULSES
@send_13:
    CONST_SEG CLK=1 CS=0 OE=1 VAL=1 TICKS=1
    LOOP 13,@send_13 NOTIFY
ENDDEF


; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    SEND_13_PULSES
    DONE
    """
    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Assemble and load
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)

    bus = CocotbBus(dut, host)
    periph = GenericPeripheralModel(bus)

    await host.load_int_list(ram_image)
    await host.host_write_tx_bytes([0x55,0xAA,0xEF,0xBE])  # Preload TX FIFO 

    await host.trigger_go(reconfig=True)
    await host.run_until_idle(on_cycle_cb=lambda: periph.sample([0,1]))  # Sample SCLK and CS_N pins into pinbuf
    rtl_rx = await host.host_read_rx_bytes(1)


    # 3. Automated Assertions
    # p0 is the SCLK pin of a CONST segment
    p0_data_stream = periph.get_pinbuf_value(0)
    data_valid = p0_data_stream == 0b10101010101010101010101010100
    cs_valid = periph.get_pinbuf_value(1) ==  0b0000000000000000000000000000001
  
 
    dut._log.info(f"p0_data_stream: {p0_data_stream:#b}")
    dut._log.info(f"cs_value: {periph.get_pinbuf_value(1):#b}")

    # Check that Peripheral heard 0x55 from OKPE
    assert True  ==  data_valid, f"Error: Peripheral failed to receive valid stream from OKPE!"
    assert True  ==  cs_valid, f"Error: Peripheral failed to receive valid cs value from OKPE!"

    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

