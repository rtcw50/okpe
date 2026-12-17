# test/rtl/rtl_helpers.py
import os
import sys
import random
from typing import List, Union

import cocotb
from cocotb.clock import Clock, Timer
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

# A proxy controller mimicing a controller MCU
class Controller:
    def __init__(self,  dut, host):
        self.host = host
        self.dut = dut
        self.done = False
        self.cyc = 1
        self.HOST_POLL_NS = 2_000

        # Controller transmit and receive buffers
        random.seed(17)
        self.src_buffer = list(random.randbytes(64))
        self.src_ptr = 32  # First 32 bytes preloaded below
        self.rec_buffer = [0] * 64
        self.rec_ptr = 0

    async def controller_task(self):
        await self.host.write_tx_bytes(self.src_buffer[:32], offset=0)

        # Start OKPE
        await self.host.trigger_go(reconfig=True)
        max_cycles = 10000

        while not self.host.read_status()["pe_ready"]:
            await FallingEdge(self.host.dut.clk)

        while not self.done:
            # Imitate a polling loop
            await Timer(self.HOST_POLL_NS, unit="ns")
            status = self.host.read_status()
            

            tx_pending = status["tx_half_sticky"]
            rx_pending = status["rx_half_sticky"]
            done_pending = status["pe_done_sticky"] or (self.cyc > 10 and status["pe_busy"] == 0)

            if tx_pending or rx_pending:
                tx_half = status["tx_buf_half"]
                rx_half = status["rx_buf_half"]


            if tx_pending and self.src_ptr < len(self.src_buffer):
                chunk = self.src_buffer[self.src_ptr : self.src_ptr + 16]
                message = f"Lower Half TX_BUF[0..15]" if tx_half else f"Upper Half TX_BUF[16..31]"
                self.dut._log.info(f"Host refilling {message} with src[{self.src_ptr}:{self.src_ptr+16}]")
                await self.host.write_tx_bytes(chunk, offset=0 if tx_half else 16)
                status = self.host.read_status()
                self.dut._log.info(f"After Host refilling tx_half_sticky is {status["tx_half_sticky"]}")
                self.src_ptr += 16

            if rx_pending and self.rec_ptr < len(self.rec_buffer):
                message = f"Lower Half RX_BUF[0..15]" if rx_half else f"Upper Half RX_BUF[16..31]"
                self.dut._log.info(f"Host flushing {message} with src[{self.rec_ptr}:{self.rec_ptr+16}]")
                self.rec_buffer[self.rec_ptr : self.rec_ptr + 16] = await self.host.read_rx_bytes(16, offset=0 if rx_half else 16)
                self.rec_ptr += 16

            self.cyc += 1

            if done_pending:
                self.done = True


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

    async def set_base_addr(self, base_cmd: int, offset: int = 0):
        """
        base_cmd: 0=0x00 (DESC_RAM), 1=0x20 (DESC_RAM2), 2=0x40 (TX_BUF), 3=0x60 (RX_BUF)
        """
        await self._strobe(mode=0b00, payload=(base_cmd & 0x3))
        if offset & 0x10:
            await self._strobe(mode=0b00, payload=0x09)  # 0_1001: host_addr[4] = 1
        if offset & 0x0F:
            await self._strobe(mode=0b00, payload=(0x10 | (offset & 0xF)))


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
        await self.set_base_addr(2, offset=(offset & 0x1F))
        for b in data:
            await self.write_byte_autoinc(b & 0xFF)

    async def host_read_rx_bytes(self, length: int, offset: int = 0) -> List[int]:
        """Reads bytes from RX_BUF (0x60..0x7F) across uo_out[7:0]."""
        await self.set_base_addr(3, offset=(offset & 0x1F))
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

    def is_rtl(self) -> bool:
        return hasattr(self.dut.dut, "u_core")
 
    # Don't allow backdoor read/writes as we are trying to keep
    # the RTL and gate-level tests identical by using the tt_bridge command
    # set
    async def write_tx_bytes(self, data, offset: int = 0):
        if False: # was: self.is_rtl():
            self.backdoor_write_tx_bytes(data, offset)
        else:
            await self.bridge_write_tx_bytes(data, offset)
 
    async def read_rx_bytes(self, length: int, offset: int = 0) -> List[int]:
        if False:  #was self.is_rtl():
            return self.backdoor_read_rx_bytes(length, offset)
        return await self.bridge_read_rx_bytes(length, offset)

    # Read/Write buffers through the bridge
    async def bridge_write_tx_bytes(self, data: Union[bytes, bytearray, List[int]], offset: int = 0):
        """Front-door TX_BUF write through tt_host_bridge (async, consumes clk cycles)."""
        await self.host_write_tx_bytes(data, offset=offset)
 
    async def bridge_read_rx_bytes(self, length: int, offset: int = 0) -> List[int]:
        """Front-door RX_BUF read through tt_host_bridge (async, consumes clk cycles)."""
        return await self.host_read_rx_bytes(length, offset=offset)      

    # Direct TX/RX buffer access via the high-level RTL, can't be used for gate-level access
    def backdoor_write_tx_bytes(self, data: Union[bytes, bytearray, List[int]], offset: int = 0):
        """Zero-cycle backdoor TX_BUF refill (matches okpe_sim.py at high baud rates)."""
        for i, b in enumerate(data):
            addr = ((offset + i) & 0x1F)
            self.dut.dut.u_core.tx_buf[addr].value = b & 0xFF

    def backdoor_read_rx_bytes(self, length: int, offset: int = 0) -> List[int]:
        """Zero-cycle backdoor RX_BUF flush (matches okpe_sim.py at high baud rates)."""
        return [
            int(self.dut.dut.u_core.rx_buf[((offset + i) & 0x1F)].value) & 0xFF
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
