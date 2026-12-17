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
        self.dut = dut
        self.host = host
        self.periph = periph
        self.done = False


    # OKPE waiting for controller signals
    async def simulate(self):
        max_cycles = 10000

        for cyc in range(1, max_cycles):
            await FallingEdge(self.dut.clk)
            self.host.cycle = cyc
            self.periph.sample()

        self.done = True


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
    DATA CLK=1 CS=0 MODE=TX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame  ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes
    DONE NOTIFY
    """

    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    periph = GenericSerialMultiLaneModel(bus, 512, mode=1, clk_in=0, cs_in=1, data_in=[2], data_out=[3])
    # Initialize the peripheral's transmit buffer
    random.seed(35)
    p_src_buffer = list(random.randbytes(64))
    v = 0
    for i in range(64):
        v = v | (p_src_buffer[i] << ((63 - i) * 8))
    periph.write_tx_sr(v)

    sim = Simulator(dut, host, periph)
    controller = Controller(dut, host)

    controller_task = cocotb.start_soon(controller.controller_task())
    sim_task = cocotb.start_soon(sim.simulate())

    # Simulate and Controller loops cooperating
    await controller_task
    await sim_task

    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    #dut._log.info(f"pbytes: {[hex(b) for b in p_bytes]}")
    #dut._log.info(f"src: {[hex(b) for b in sim.src_buffer]}")
    assert p_bytes == controller.src_buffer, "Error: Serial Periph failed to receive valid stream from OKPE!"
    dut._log.info("[TEST PASSED] OKPE Master successfully completed")
    asm.reset()


# TX Data lanes = 2
#
@cocotb.test()
async def test_DATA_SEG_3_1_2(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=4 FRAC=0 ; Note slower SCLK rate to allow of 2 lane refill 
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=IN P5=IN P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=0 MODE=TX LANES=2 PIN_SEL=0 TICKS=64
    LOOP 3,start_frame ; 1 initial pass + 3 loop passes = 4 passes *  16 bytes (64 ticks x 2bits_per_tick / 8bits_per_byte) = 64 bytes 
    DONE NOTIFY
    """

    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    periph = GenericSerialMultiLaneModel(bus, 512, mode=1, clk_in=0, cs_in=1, data_in=[2,3], data_out=[3])
    # Initialize the peripheral's transmit buffer
    random.seed(35)
    p_src_buffer = list(random.randbytes(64))
    v = 0
    for i in range(64):
        v = v | (p_src_buffer[i] << ((63 - i) * 8))
    periph.write_tx_sr(v)

    sim = Simulator(dut, host, periph)
    controller = Controller(dut, host)

    controller_task = cocotb.start_soon(controller.controller_task())
    sim_task = cocotb.start_soon(sim.simulate())

    # Simulate and Controller loops cooperating
    await controller_task
    await sim_task

    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    #dut._log.info(f"pbytes: {[hex(b) for b in p_bytes]}")
    #dut._log.info(f"src: {[hex(b) for b in sim.src_buffer]}")
    assert p_bytes == controller.src_buffer, "Error: Serial Periph failed to receive valid stream from OKPE!"
    dut._log.info("[TEST PASSED] OKPE Master successfully completed")
    asm.reset()

# TX Data Lanes = 4
#
@cocotb.test()
async def test_DATA_SEG_3_1_3(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=8 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT P6=IN P7=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=0 MODE=TX LANES=4 PIN_SEL=0 TICKS=64
    LOOP 1,start_frame ; 1 initial pass + 1 loop passes = 2 passes *  32 bytes = 64 bytes 
    DONE NOTIFY
    """

    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    periph = GenericSerialMultiLaneModel(bus, 512, mode=1, clk_in=0, cs_in=1, data_in=[2,3,4,5], data_out=[6])

    # Initialize the peripheral's transmit buffer
    random.seed(35)
    p_src_buffer = list(random.randbytes(64))
    v = 0
    for i in range(64):
        v = v | (p_src_buffer[i] << ((63 - i) * 8))
    periph.write_tx_sr(v)

    sim = Simulator(dut, host, periph)
    controller = Controller(dut, host)

    controller_task = cocotb.start_soon(controller.controller_task())
    sim_task = cocotb.start_soon(sim.simulate())

    # Simulate and Controller loops cooperating
    await controller_task
    await sim_task

    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    #dut._log.info(f"pbytes: {[hex(b) for b in p_bytes]}")
    #dut._log.info(f"src: {[hex(b) for b in sim.src_buffer]}")
    assert p_bytes == controller.src_buffer, "Error: Serial Periph failed to receive valid stream from OKPE!"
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
    CFG_CLK      INT=8 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=OUT P4=OUT P5=OUT P6=OUT P7=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=0 MODE=RX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    # Mode 2, periph is sending data to OKPE
    periph = GenericSerialMultiLaneModel(bus, 512, mode=2, clk_in=0, cs_in=1, data_in=[3], data_out=[2])

     # Initialize the peripheral's transmit buffer
    random.seed(35)
    p_src_buffer = list(random.randbytes(64))
    v = 0
    for i in range(64):
        v = v | (p_src_buffer[i] << ((63 - i) * 8))
    periph.write_tx_sr(v)

    sim = Simulator(dut, host, periph)
    controller = Controller(dut, host)

    controller_task = cocotb.start_soon(controller.controller_task())
    sim_task = cocotb.start_soon(sim.simulate())

    # Simulate and Controller loops cooperating
    await controller_task
    await sim_task

    #dut._log.info (f"Serial OKPE received: {controller.rec_buffer}")
    #dut._log.info (f"Source data: {p_src_buffer}")

    data_valid = p_src_buffer == controller.rec_buffer 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@cocotb.test()
async def test_DATA_SEG_3_1_5(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=4 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=IN P4=OUT P5=OUT P6=OUT P7=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=0 MODE=RX LANES=2 PIN_SEL=0 TICKS=64
    LOOP 3,start_frame ; 1 initial pass + 3 loop passes = 4 passes *  16 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    # Mode 2, periph is sending data to OKPE
    periph = GenericSerialMultiLaneModel(bus, 512, mode=2, clk_in=0, cs_in=1, data_in=[4], data_out=[2,3])

     # Initialize the peripheral's transmit buffer
    random.seed(35)
    p_src_buffer = list(random.randbytes(64))
    v = 0
    for i in range(64):
        v = v | (p_src_buffer[i] << ((63 - i) * 8))
    periph.write_tx_sr(v)

    sim = Simulator(dut, host, periph)
    controller = Controller(dut, host)

    controller_task = cocotb.start_soon(controller.controller_task())
    sim_task = cocotb.start_soon(sim.simulate())

    # Simulate and Controller loops cooperating
    await controller_task
    await sim_task

    #dut._log.info (f"Serial OKPE received: {controller.rec_buffer}")
    #dut._log.info (f"Source data: {p_src_buffer}")

    data_valid = p_src_buffer == controller.rec_buffer 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"
    
    dut._log.info("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@cocotb.test()
async def test_DATA_SEG_3_1_6(dut):
    prog = f"""
DEFINE BOOT_CONFIG
    CFG_CLK      INT=8 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=IN P3=IN P4=IN P5=IN P6=OUT P7=OUT
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
BOOT_CONFIG

start_frame:
    DATA CLK=1 CS=0 MODE=RX LANES=4 PIN_SEL=0 TICKS=64
    LOOP 1,start_frame ; 1 initial pass + 1 loop passes = 2 passes *  32 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    # Mode 2, periph is sending data to OKPE
    periph = GenericSerialMultiLaneModel(bus, 512, mode=2, clk_in=0, cs_in=1, data_in=[6], data_out=[2,3,4,5])

     # Initialize the peripheral's transmit buffer
    random.seed(35)
    p_src_buffer = list(random.randbytes(64))
    v = 0
    for i in range(64):
        v = v | (p_src_buffer[i] << ((63 - i) * 8))
    periph.write_tx_sr(v)

    sim = Simulator(dut, host, periph)
    controller = Controller(dut, host)

    controller_task = cocotb.start_soon(controller.controller_task())
    sim_task = cocotb.start_soon(sim.simulate())

    # Simulate and Controller loops cooperating
    await controller_task
    await sim_task

    #dut._log.info (f"Serial OKPE received: {controller.rec_buffer}")
    #dut._log.info (f"Source data: {p_src_buffer}")

    data_valid = p_src_buffer == controller.rec_buffer 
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
    DATA CLK=1 CS=0 MODE=TX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame RST_TX ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    periph = GenericSerialMultiLaneModel(bus, 512, mode=1, clk_in=0, cs_in=1, data_in=[2], data_out=[3])

    # Initialize the peripheral's transmit buffer
    random.seed(35)
    p_src_buffer = list(random.randbytes(64))
    v = 0
    for i in range(64):
        v = v | (p_src_buffer[i] << ((63 - i) * 8))
    periph.write_tx_sr(v)

    sim = Simulator(dut, host, periph)
    controller = Controller(dut, host)

    controller_task = cocotb.start_soon(controller.controller_task())
    sim_task = cocotb.start_soon(sim.simulate())

    # Simulate and Controller loops cooperating
    await controller_task
    await sim_task

    # In this case, there are 64 ticks (8 bytes transmitted), 
    # but the TX_PTR is reset to 0 in the loop, so we keep 
    expected = controller.src_buffer[:8] * 8 
    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    #dut._log.info (f"Serial peripheral received: {p_bytes}")
    #dut._log.info (f"Source data: {sim.src_buffer}")
    #dut._log.info (f"Expected: {expected}")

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
    DATA CLK=1 CS=0 MODE=RX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame RST_RX; reset rx_ptr on loop, 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """
    host, asm = await asm_and_load(dut, prog)
    bus = CocotbBus(dut, host)
    # Mode 2, periph is sending data to OKPE
    periph = GenericSerialMultiLaneModel(bus, 512, mode=2, clk_in=0, cs_in=1, data_in=[3], data_out=[2])

     # Initialize the peripheral's transmit buffer
    random.seed(35)
    p_src_buffer = list(random.randbytes(64))
    v = 0
    for i in range(64):
        v = v | (p_src_buffer[i] << ((63 - i) * 8))
    periph.write_tx_sr(v)

    sim = Simulator(dut, host, periph)
    controller = Controller(dut, host)

    controller_task = cocotb.start_soon(controller.controller_task())
    sim_task = cocotb.start_soon(sim.simulate())

    # Simulate and Controller loops cooperating
    await controller_task
    await sim_task

    # Peripheral streams all 64 bytes, which are recycled into 
    # OKPE's first 8 FIFO bytes
    expected = p_src_buffer[56:64]
    received = await host.host_read_rx_bytes(8, 0)
    #dut._log.info (f"Serial OKPE received: {received}")
    #dut._log.info (f"Source data: {sim.p_src_buffer}")
    #dut._log.info (f"Expected: {expected}")

    data_valid =  received == expected 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"
    
    dut._log.info ("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test