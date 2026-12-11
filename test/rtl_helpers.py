# test/rtl/rtl_helpers.py
import os
import sys
from typing import List, Union

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Trigger

# Add paths to the peripheral models
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__),  ".."))
for sub in ["simasm", "simasm/test", "simasm/test/generic", "simasm/test/spi", "simasm/test/i2c", "simasm/test/uart", "simasm/test/jtag"]:
    p = os.path.join(ROOT_DIR, sub)
    if p not in sys.path:
        sys.path.insert(0, p)

from okpe_sim import OKPE2Simulator
from okpe_asm import OKPE2Assembler
from test_framework import CocotbBus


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

    def backdoor_write_tx_bytes(self, data: Union[bytes, bytearray, List[int]], offset: int = 0):
        """Zero-cycle backdoor TX_BUF refill (matches okpe_sim.py at high baud rates)."""
        for i, b in enumerate(data):
            addr = 0x40 + ((offset + i) & 0x1F)
            self.dut.dut.u_core.ram[addr].value = b & 0xFF

    def backdoor_read_rx_bytes(self, length: int, offset: int = 0) -> List[int]:
        """Zero-cycle backdoor RX_BUF flush (matches okpe_sim.py at high baud rates)."""
        return [
            int(self.dut.dut.u_core.ram[0x60 + ((offset + i) & 0x1F)].value) & 0xFF
            for i in range(length)
        ]

    async def trigger_go(self, reconfig: bool = False):
        cmd = 0b0110 if reconfig else 0b0100
        await self._strobe(mode=0b00, payload=cmd)

    async def trigger_abort(self):
        await self._strobe(mode=0b00, payload=0b0101)

    def send_abort_now(self):
        """Non-blocking abort: flips ui_in[5] with ABORT command; main loop clocks it in."""
        self.stb_state ^= 1
        self.dut.ui_in.value = (0b00 << 6) | ((self.stb_state & 0x1) << 5) | 0b0101

    def clear_sticky_flags(self):
        """Clears sticky flags in uo_out[7:0] by sending a CLEAR_STICKY command."""
        self.stb_state ^= 1
        self.dut.ui_in.value = (0b00 << 6) | ((self.stb_state & 0x1) << 5) | 0b0111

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
            await FallingEdge(self.dut.clk)

        for cyc in range(1,max_cycles):
            await FallingEdge(self.dut.clk)
            status = self.read_status()
            if on_cycle_cb is not None and status["pe_ready"]:
                on_cycle_cb()
            if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
                return cyc
        raise TimeoutError(f"OKPE2 did not return to IDLE within {max_cycles} cycles")
