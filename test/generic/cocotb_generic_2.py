import os
import sys
import random

sys.path.append("..")

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import Event, FallingEdge, NullTrigger
from rtl_helpers import *
from okpe_asm import OKPE2Assembler
from test_framework import CocotbBus
from generic_serial_multilane_model import GenericSerialMultiLaneModel


async def asm_and_load(dut, prog: str):
    clock = Clock(dut.clk, 50, unit="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    await host.load_int_list(ram_image)
    return host, asm


class Simulator:
    def __init__(self, dut, host, periph):
        random.seed(17)
        self.src_buffer = list(random.randbytes(64))
        self.src_ptr = 32  # First 32 bytes preloaded below
        self.rec_buffer = [0] * 64
        self.rec_ptr = 0
        self.dut = dut
        self.host = host
        self.periph = periph
        self.done = False
        self.tx_half_strobe_event = Event()
        self.rx_half_strobe_event = Event()

        random.seed(35)
        self.p_src_buffer = list(random.randbytes(64))
        v = 0
        for i in range(64):
            v = v | (self.p_src_buffer[i] << ((63 - i) * 8))
        periph.write_tx_sr(v)

    async def simulate(self):
        await self.host.trigger_go(reconfig=True)
        max_cycles = 10000

        while not self.host.read_status()["pe_ready"]:
            await FallingEdge(self.dut.clk)

        for cyc in range(1, max_cycles):
            await FallingEdge(self.dut.clk)
            self.host.cycle = cyc
            status = self.host.read_status()

            self.periph.sample()

            # Check internal 1-cycle strobes (or sticky flags)
            if int(self.dut.dut.u_core.tx_half_strobe.value):
                self.tx_half_strobe_event.set()
                await NullTrigger()  # cocotb equivalent of asyncio.sleep(0)

            if int(self.dut.dut.u_core.rx_half_strobe.value):
                self.rx_half_strobe_event.set()
                await NullTrigger()

            if status["pe_done_sticky"] or (cyc > 10 and status["pe_busy"] == 0):
                break

        self.done = True
        self.tx_half_strobe_event.set()
        self.rx_half_strobe_event.set()
        await NullTrigger()


async def fill_write_trigger(dut, sim: Simulator):
    """Host interrupt handler coroutine that refills the inactive 16B half-buffer."""
    while not sim.done:
        await sim.tx_half_strobe_event.wait()
        sim.tx_half_strobe_event.clear()

        if sim.done or sim.src_ptr >= len(sim.src_buffer):
            continue

        chunk = sim.src_buffer[sim.src_ptr : sim.src_ptr + 16]
        tx_buf_half = sim.host.read_status()["tx_buf_half"]
        if tx_buf_half == 1:
            dut._log.info(f"Host refilling Lower Half TX_BUF[0..15] with src[{sim.src_ptr}:{sim.src_ptr+16}]")
            sim.host.backdoor_write_tx_bytes(chunk, offset=0)
        else:
            dut._log.info(f"Host refilling Upper Half TX_BUF[16..31] with src[{sim.src_ptr}:{sim.src_ptr+16}]")
            sim.host.backdoor_write_tx_bytes(chunk, offset=16)

        sim.src_ptr += 16


async def flush_receive_trigger(dut, sim: Simulator):
    """Host interrupt handler coroutine that flushes the inactive 16B half-buffer."""
    while not sim.done:
        await sim.rx_half_strobe_event.wait()
        sim.rx_half_strobe_event.clear()

        if sim.done or sim.rec_ptr >= len(sim.rec_buffer):
            continue

        rx_buf_half = sim.host.read_status()["rx_buf_half"]
        if rx_buf_half == 1:
            dut._log.info(f"Host flushing Lower Half RX_BUF[0..15] into rec_buffer[{sim.rec_ptr}:{sim.rec_ptr+16}]")
            sim.rec_buffer[sim.rec_ptr : sim.rec_ptr + 16] = sim.host.backdoor_read_rx_bytes(16, offset=0)
        else:
            dut._log.info(f"Host flushing Upper Half RX_BUF[16..31] into rec_buffer[{sim.rec_ptr}:{sim.rec_ptr+16}]")
            sim.rec_buffer[sim.rec_ptr : sim.rec_ptr + 16] = sim.host.backdoor_read_rx_bytes(16, offset=16)

        sim.rec_ptr += 16


# TX Data Lanes = 1
#
@cocotb.test()
async def test_DATA_SEG_3_1(dut):
    prog = """
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame  ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes
    DONE NOTIFY
    """

    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    periph = GenericSerialMultiLaneModel(bus, 512, mode=1, clk_in=0, data_in=[2], data_out=[3])

    sim = Simulator(dut, host, periph)
    # Init TX_BUF with first 32 bytes of source buffer
    await sim.host.host_write_tx_bytes(sim.src_buffer[:32], offset=0)

    # Start refill coroutine in background and run simulation
    fill_task = cocotb.start_soon(fill_write_trigger(dut, sim))
    await sim.simulate()
    await fill_task

    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    assert p_bytes == sim.src_buffer, "Error: Serial Periph failed to receive valid stream from OKPE!"
    dut._log.info("[TEST PASSED] OKPE Master successfully completed")
    asm.reset()

# TX Data lanes = 2
#
@cocotb.test()
async def test_DATA_SEG_3_1_2(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=IN P5=IN P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=TX LANES=2 PIN_SEL=0 TICKS=64
    LOOP 3,start_frame ; 1 initial pass + 3 loop passes = 4 passes *  16 bytes (64 ticks x 2bits_per_tick / 8bits_per_byte) = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    periph = GenericSerialMultiLaneModel(bus, 512, mode=1, clk_in=0, data_in=[2,3], data_out=[3])

    sim = Simulator(dut, host, periph)
    # Init TX_BUF with first 32 bytes of source buffer
    await sim.host.host_write_tx_bytes(sim.src_buffer[:32], offset=0)

    # Start refill coroutine in background and run simulation
    fill_task = cocotb.start_soon(fill_write_trigger(dut, sim))
    await sim.simulate()
    await fill_task

    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    assert p_bytes == sim.src_buffer, "Error: Serial Periph failed to receive valid stream from OKPE!"
    dut._log.info("[TEST PASSED] OKPE Master successfully completed")
    asm.reset()


# TX Data Lanes = 4
#
@cocotb.test()
async def test_DATA_SEG_3_1_3(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=TX LANES=4 PIN_SEL=0 TICKS=64
    LOOP 1,start_frame ; 1 initial pass + 1 loop passes = 2 passes *  32 bytes = 64 bytes 
    DONE NOTIFY
    """

    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    periph = GenericSerialMultiLaneModel(bus, 512, mode=1, clk_in=0, data_in=[2,3,4,5], data_out=[6])

    sim = Simulator(dut, host, periph)
    # Init TX_BUF with first 32 bytes of source buffer
    await sim.host.host_write_tx_bytes(sim.src_buffer[:32], offset=0)

    # Start refill coroutine in background and run simulation
    fill_task = cocotb.start_soon(fill_write_trigger(dut, sim))
    await sim.simulate()
    await fill_task

    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    assert p_bytes == sim.src_buffer, "Error: Serial Periph failed to receive valid stream from OKPE!"
    dut._log.info("[TEST PASSED] OKPE Master successfully completed")
    asm.reset()


# Receive Buffer Flushing Tests
#
# RX Data lanes = 1
#
@cocotb.test()
async def test_DATA_SEG_3_1_4(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=OUT P4=OUT P5=OUT P6=OUT P7=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=RX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    # Mode 2, periph is sending data to OKPE
    periph = GenericSerialMultiLaneModel(bus, 512, mode=2, clk_in=0, data_in=[3], data_out=[2])

    sim = Simulator(dut, host, periph)

    # Start refill coroutine in background and run simulation
    flush_task = cocotb.start_soon(flush_receive_trigger(dut, sim))
    await sim.simulate()
    await flush_task

    dut._log.info (f"Serial OKPE received: {sim.rec_buffer}")
    dut._log.info (f"Source data: {sim.p_src_buffer}")

    data_valid = sim.p_src_buffer == sim.rec_buffer 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test


@cocotb.test()
async def test_DATA_SEG_3_1_5(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=IN P4=OUT P5=OUT P6=OUT P7=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=RX LANES=2 PIN_SEL=0 TICKS=64
    LOOP 3,start_frame ; 1 initial pass + 3 loop passes = 4 passes *  16 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    # Mode 2, periph is sending data to OKPE
    periph = GenericSerialMultiLaneModel(bus, 512, mode=2, clk_in=0, data_in=[4], data_out=[2,3])

    sim = Simulator(dut, host, periph)

    # Start refill coroutine in background and run simulation
    flush_task = cocotb.start_soon(flush_receive_trigger(dut, sim))
    await sim.simulate()
    await flush_task

    dut._log.info (f"Serial OKPE received: {sim.rec_buffer}")
    dut._log.info (f"Source data: {sim.p_src_buffer}")

    data_valid = sim.p_src_buffer == sim.rec_buffer 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test


###
@cocotb.test()
async def test_DATA_SEG_3_1_6(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=IN P4=IN P5=IN P6=OUT P7=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=RX LANES=4 PIN_SEL=0 TICKS=64
    LOOP 1,start_frame ; 1 initial pass + 1 loop passes = 2 passes *  32 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    # Mode 2, periph is sending data to OKPE
    periph = GenericSerialMultiLaneModel(bus, 512, mode=2, clk_in=0, data_in=[6], data_out=[2,3,4,5])

    sim = Simulator(dut, host, periph)

    # Start refill coroutine in background and run simulation
    flush_task = cocotb.start_soon(flush_receive_trigger(dut, sim))
    await sim.simulate()
    await flush_task

    dut._log.info (f"Serial OKPE received: {sim.rec_buffer}")
    dut._log.info (f"Source data: {sim.p_src_buffer}")

    data_valid = sim.p_src_buffer == sim.rec_buffer 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test


# Test TX_RST, outputs the same 8 bytes (tx_ptr resets on loop) 
# on every 64 ticks
#
@cocotb.test()
async def test_DATA_SEG_3_2(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame RST_TX ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    periph = GenericSerialMultiLaneModel(bus, 512, mode=1, clk_in=0, data_in=[2], data_out=[3])

    sim = Simulator(dut, host, periph)
    # Init TX_BUF with first 32 bytes of source buffer
    await sim.host.host_write_tx_bytes(sim.src_buffer[:32], offset=0)

    await sim.simulate()

    # In this case, there are 64 ticks (8 bytes transmitted), 
    # but the TX_PTR is reset to 0 in the loop, so we keep 
    expected = sim.src_buffer[:8] * 8 
    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    dut._log.info (f"Serial peripheral received: {p_bytes}")
    dut._log.info (f"Source data: {sim.src_buffer}")
    dut._log.info (f"Expected: {expected}")

    data_valid = p_bytes == expected 
    assert True  ==  data_valid, "Error: Serial Periph failed to receive valid stream from OKPE!"

    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test


# Test RX_RST, receive buffer's first 8 bytes is continuously
# overwritten (rx_ptr resets on loop) on every 64 ticks. 
#
@cocotb.test()
async def test_DATA_SEG_3_2_1(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=OUT P4=OUT P5=OUT P6=OUT P7=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=1 MODE=RX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame RST_RX; reset rx_ptr on loop, 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    # Mode 2, periph is sending data to OKPE
    periph = GenericSerialMultiLaneModel(bus, 512, mode=2, clk_in=0, data_in=[3], data_out=[2])

    sim = Simulator(dut, host, periph)

    await sim.simulate()

    # Peripheral streams all 64 bytes, which are recycled into 
    # OKPE's first 8 FIFO bytes
    expected = sim.p_src_buffer[56:64]
    received = await host.host_read_rx_bytes(8, 0)
    dut._log.info (f"Serial OKPE received: {received}")
    dut._log.info (f"Source data: {sim.p_src_buffer}")
    dut._log.info (f"Expected: {expected}")

    data_valid =  received == expected 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"
    
    dut._log.info ("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test