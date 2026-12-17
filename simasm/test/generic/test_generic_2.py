import os
import sys
import pytest
import inspect
import random
import asyncio

sys.path.append("..")
sys.path.append("../..")
sys.path.append("../../../test")

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from generic_peripheral_model import GenericPeripheralModel
from generic_serial_model import GenericSerialModel
from generic_serial_multilane_model import GenericSerialMultiLaneModel

def swap_nibbles(value: int) -> int:
    """Swap the nibbles of an 8-bit integer."""
    return ((value & 0x0F) << 4) | ((value & 0xF0) >> 4)

def get_bit(value: int, bit_position: int) -> int:
    """Return the bit value at the specified position in an integer."""
    return (value >> bit_position) & 1

def reverse_8bits(value: int) -> int:
    """Reverse the bits of an 8-bit integer."""
    reversed_value = 0
    for i in range(8):
        reversed_value |= ((value >> i) & 1) << (7 - i)
    return reversed_value

def asm_and_load(prog: str):
    asm = OKPE2Assembler()
    ram_image = asm.assemble(prog)
    pe = OKPE2Simulator()
    pe.load_int_list(ram_image)
    return pe,asm

# DATA_SEG  Ping-pong Streaming 
# Verify tx_half_strobe, rx_half_strobe, tx_buf_half, rx_buf_half signal functionality 
# We try to transmit 64 bytes (max buffer is 32), when the buffer is half read, fire
# a buffer fill command on the inactive buffer. Repeat until 64 bytes are streamed.
# Permutations:
#    LANES=1, 2, 4

class Simulator:
    def __init__(self, pe, periph):
        # 64 bytes to send, repeatable pseudo-random list
        random.seed(17)
        self.src_buffer = list(random.randbytes(64))
        self.src_ptr = 32  # First 32 bytes preloaded below
        self.rec_buffer = [0] * 64 
        self.rec_ptr = 0
        self.pe = pe
        self.periph = periph
        self.done = False
        self.tx_half_strobe_event = asyncio.Event()
        self.rx_half_strobe_event = asyncio.Event()

        # Preload the full 32-byte TX_BUF (Bytes 0..31)
        self.pe.host_write_tx_bytes(self.src_buffer[:32], offset=0)

        # Preload the peripheral transmit buffer(long shift register)
        # Generate 64 random bytes and shift the bytes into the peripheral's
        # tx_sr.
        random.seed(35)
        self.p_src_buffer = list(random.randbytes(64)) 
        v = 0
        for i in range(64):
            v = v | (self.p_src_buffer[i] << ((63-i)*8))
        periph.write_tx_sr(v)

    async def simulate(self):
        self.done = False
        self.pe.trigger_go(reconfig=True)
        start_cyc = self.pe.cycle
        max_cycles = 10000

        # Get past boot cycles
        while not self.pe.pe_ready:
            self.pe.step_cycle()

        while self.pe.state != self.pe.STATE_IDLE and (self.pe.cycle - start_cyc) < max_cycles:
            self.pe.step_cycle()
            self.periph.sample()

            if self.pe.tx_half_strobe:
                # Signal the host refill task and yield so it can service the buffer
                self.tx_half_strobe_event.set()
                await asyncio.sleep(0)

            if self.pe.rx_half_strobe:
                # Signal the host flush buffer task and yield so it can service the buffer
                self.rx_half_strobe_event.set()
                await asyncio.sleep(0)

            if self.pe.pe_done == 1:
                self.done = True

        # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
        self.pe.step_cycle()
        # Wake up the refill task so it can exit cleanly when self.done is True
        self.tx_half_strobe_event.set()
        self.rx_half_strobe_event.set()
        # This will cleanly allow flush_receive_trigger to see pe.pe_done and exit its loop
        await asyncio.sleep(0)


async def fill_write_trigger(sim: Simulator):
    """Host interrupt handler coroutine that refills the inactive 16B half-buffer."""
    while not sim.done:
        await sim.tx_half_strobe_event.wait()
        sim.tx_half_strobe_event.clear()

        if sim.done or sim.src_ptr >= len(sim.src_buffer):
            continue

        chunk = sim.src_buffer[sim.src_ptr : sim.src_ptr + 16]
        if sim.pe.tx_buf_half == 1:
            # PE just moved into Upper Half (16..31) -> Refill Lower Half (0..15)
            print(f"[Cycle {sim.pe.cycle}] Host refilling Lower Half TX_BUF[0..15] with src[{sim.src_ptr}:{sim.src_ptr+16}]")
            sim.pe.host_write_tx_bytes(chunk, offset=0)
        else:
            # PE just moved into Lower Half (0..15) -> Refill Upper Half (16..31)
            print(f"[Cycle {sim.pe.cycle}] Host refilling Upper Half TX_BUF[16..31] with src[{sim.src_ptr}:{sim.src_ptr+16}]")
            sim.pe.host_write_tx_bytes(chunk, offset=16)

        sim.src_ptr += 16


async def flush_receive_trigger(sim: Simulator):
    """Host interrupt handler coroutine that flushes the inactive 16B half-buffer."""
    while not sim.done:
        await sim.rx_half_strobe_event.wait()
        sim.rx_half_strobe_event.clear()

        if sim.done or sim.rec_ptr >= len(sim.rec_buffer):
            continue

        if sim.pe.rx_buf_half == 1:
            # PE just moved into Upper Half (16..31) -> Flush Lower Half (0..15)
            print(f"[Cycle {sim.pe.cycle}] Host flushing Lower Half TX_BUF[0..15] into rec_buffer[{sim.rec_ptr}:{sim.rec_ptr+16}]")
            sim.rec_buffer[sim.rec_ptr:sim.rec_ptr+16] = sim.pe.host_read_rx_bytes(16, offset=0)
        else:
            # PE just moved into Lower Half (0..15) -> Flush Upper Half (16..31)
            print(f"[Cycle {sim.pe.cycle}] Host flushing Upper Half TX_BUF[16..31] into rec_buffer[{sim.rec_ptr}:{sim.rec_ptr+16}]")
            sim.rec_buffer[sim.rec_ptr:sim.rec_ptr+16] = sim.pe.host_read_rx_bytes(16, offset=16)

        sim.rec_ptr += 16



@pytest.mark.asyncio
async def test_DATA_SEG_3_1(request):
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
    LOOP 7,start_frame ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 1 # periph is receiving data, RX mode, on DATA0 (pin 2)
    p_clk_pin = 0
    p_cs_pin = 1
    p_rx_pin = [2]
    p_tx_pin = [3]

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to collect 64 byte stream
    periph = GenericSerialMultiLaneModel(bus,512,p_mode,p_clk_pin,p_cs_pin,p_rx_pin,p_tx_pin)


    sim = Simulator(pe, periph)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # Simulator and buffer fill trigger routines
    await asyncio.gather(
        sim.simulate(),
        fill_write_trigger(sim)
    )

    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    print (f"Serial peripheral received: {p_bytes}")
    print (f"Source data: {sim.src_buffer}")

    data_valid = p_bytes == sim.src_buffer 
    assert True  ==  data_valid, "Error: Serial Periph failed to receive valid stream from OKPE!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert sim.done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@pytest.mark.asyncio
async def test_DATA_SEG_3_1_2(request):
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
    DATA CLK=1 CS=0 MODE=TX LANES=2 PIN_SEL=0 TICKS=64
    LOOP 3,start_frame ; 1 initial pass + 3 loop passes = 4 passes *  16 bytes = 64 bytes 
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 1 # periph is receiving data, RX mode, on DATA0,1 (pin 2,3)
    p_clk_pin = 0
    p_cs_pin = 1
    p_rx_pin = [2,3]
    p_tx_pin = [4] 

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to collect 64 byte stream
    periph = GenericSerialMultiLaneModel(bus,512,p_mode,p_clk_pin,p_cs_pin,p_rx_pin,p_tx_pin)


    sim = Simulator(pe, periph)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # Simulator and buffer fill trigger routines
    await asyncio.gather(
        sim.simulate(),
        fill_write_trigger(sim)
    )

    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    print (f"Serial peripheral received: {p_bytes}")
    print (f"Source data: {sim.src_buffer}")

    data_valid = p_bytes == sim.src_buffer 
    assert True  ==  data_valid, "Error: Serial Periph failed to receive valid stream from OKPE!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert sim.done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@pytest.mark.asyncio
async def test_DATA_SEG_3_1_3(request):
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
    DATA CLK=1 CS=0 MODE=TX LANES=4 PIN_SEL=0 TICKS=64
    LOOP 1,start_frame ; 1 initial pass + 1 loop passes = 2 passes *  32 bytes = 64 bytes 
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 1 # periph is receiving data, RX mode, on DATA0,1,2,3 (pin 2,3,4,5)
    p_clk_pin = 0
    p_cs_pin = 1
    p_rx_pin = [2,3,4,5]
    p_tx_pin = [6] 

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to collect 64 byte stream
    periph = GenericSerialMultiLaneModel(bus,512,p_mode,p_clk_pin,p_cs_pin,p_rx_pin,p_tx_pin)


    sim = Simulator(pe, periph)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # Simulator and buffer fill trigger routines
    await asyncio.gather(
        sim.simulate(),
        fill_write_trigger(sim)
    )

    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    print (f"Serial peripheral received: {p_bytes}")
    print (f"Source data: {sim.src_buffer}")

    data_valid = p_bytes == sim.src_buffer 
    assert True  ==  data_valid, "Error: Serial Periph failed to receive valid stream from OKPE!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert sim.done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Receive Buffer Flushing Tests
#
@pytest.mark.asyncio
async def test_DATA_SEG_3_1_4(request):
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
    LOOP 7,start_frame ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 2 # periph is sending data, TX mode, on DATA0 (pin 2)
    p_clk_pin = 0
    p_cs_pin = 1
    p_rx_pin = [3]
    p_tx_pin = [2]

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to emit 64 byte stream
    periph = GenericSerialMultiLaneModel(bus,512,p_mode,p_clk_pin,p_cs_pin,p_rx_pin,p_tx_pin)


    sim = Simulator(pe, periph)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # Simulator and buffer flush trigger routines
    await asyncio.gather(
        sim.simulate(),
        flush_receive_trigger(sim)
    )

    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    print (f"Serial OKPE received: {sim.rec_buffer}")
    print (f"Source data: {sim.p_src_buffer}")

    data_valid = sim.p_src_buffer == sim.rec_buffer 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert sim.done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@pytest.mark.asyncio
async def test_DATA_SEG_3_1_5(request):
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
    DATA CLK=1 CS=0 MODE=RX LANES=2 PIN_SEL=0 TICKS=64
    LOOP 3,start_frame ; 1 initial pass + 3 loop passes = 4 passes *  16 bytes = 64 bytes 
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 2 # periph is sending data, TX mode, on DATA0 (pin 2)
    p_clk_pin = 0
    p_cs_pin = 1
    p_rx_pin = [4]
    p_tx_pin = [2,3]

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to emit 64 byte stream
    periph = GenericSerialMultiLaneModel(bus,512,p_mode,p_clk_pin,p_cs_pin,p_rx_pin,p_tx_pin)


    sim = Simulator(pe, periph)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # Simulator and buffer flush trigger routines
    await asyncio.gather(
        sim.simulate(),
        flush_receive_trigger(sim)
    )

    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    print (f"Serial OKPE received: {sim.rec_buffer}")
    print (f"Source data: {sim.p_src_buffer}")

    data_valid = sim.p_src_buffer == sim.rec_buffer 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert sim.done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@pytest.mark.asyncio
async def test_DATA_SEG_3_1_6(request):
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
    DATA CLK=1 CS=0 MODE=RX LANES=4 PIN_SEL=0 TICKS=64
    LOOP 1,start_frame ; 1 initial pass + 1 loop passes = 2 passes *  32 bytes = 64 bytes 
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 2 # periph is sending data, TX mode, on DATA0 (pin 2)
    p_clk_pin = 0
    p_cs_pin = 1
    p_rx_pin = [6]
    p_tx_pin = [2,3,4,5]

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to emit 64 byte stream
    periph = GenericSerialMultiLaneModel(bus,512,p_mode,p_clk_pin,p_cs_pin,p_rx_pin,p_tx_pin)


    sim = Simulator(pe, periph)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # Simulator and buffer flush trigger routines
    await asyncio.gather(
        sim.simulate(),
        flush_receive_trigger(sim)
    )

    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    print (f"Serial OKPE received: {sim.rec_buffer}")
    print (f"Source data: {sim.p_src_buffer}")

    data_valid = sim.p_src_buffer == sim.rec_buffer 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert sim.done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test

# Test TX_RST, outputs the same 8 bytes (tx_ptr resets on loop) on every 64 ticks
#
@pytest.mark.asyncio
async def test_DATA_SEG_3_2(request):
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

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 1 # periph is receiving data, RX mode, on DATA0 (pin 2)
    p_clk_pin = 0
    p_cs_pin = 1
    p_rx_pin = [2]
    p_tx_pin = [3]

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to collect 64 byte stream
    periph = GenericSerialMultiLaneModel(bus,512,p_mode,p_clk_pin,p_cs_pin,p_rx_pin,p_tx_pin)


    sim = Simulator(pe, periph)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # Simulator and buffer fill trigger routines
    await asyncio.gather(
        sim.simulate(),
    )

    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    # In this case, there are 64 ticks (8 bytes transmitted), but the TX_PTR
    # is reset to 0 in the loop, so we keep transmitting the first 8 bytes.
    # list of 64 bytes comprised of the first 8 elements of sim.src_buffer 
    expected = sim.src_buffer[:8] * 8 
    p_bytes = list(periph.read_rx_sr().to_bytes(64, byteorder="big"))
    print (f"Serial peripheral received: {p_bytes}")
    print (f"Source data: {sim.src_buffer}")
    print (f"Expected: {expected}")

    data_valid = p_bytes == expected 
    assert True  ==  data_valid, "Error: Serial Periph failed to receive valid stream from OKPE!"
 

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert sim.done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test


# Test RX_RST, receive buffer's first 8 bytes is continuously overwritten 
# (rx_ptr resets on loop) on every 64 ticks. Receive buffer has last 8 bytes
# from peripheral
@pytest.mark.asyncio
async def test_DATA_SEG_3_2_1(request):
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

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 2 # periph is sending data, TX mode, on DATA0 (pin 2)
    p_clk_pin = 0
    p_cs_pin = 1
    p_rx_pin = [3]
    p_tx_pin = [2]

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to emit 64 byte stream
    periph = GenericSerialMultiLaneModel(bus,512,p_mode,p_clk_pin,p_cs_pin,p_rx_pin,p_tx_pin)


    sim = Simulator(pe, periph)

    # VCD filename 
    fname = request.node.name +  ".vcd"

    # Simulator and buffer flush trigger routines
    await asyncio.gather(
        sim.simulate(),
#        flush_receive_trigger(sim)
    )

    pe.write_vcd(fname)

    # 3. Automated Assertions
    
    # Peripheral streams all 64 bytes, which are recycled into OKPE's first 8 FIFO bytes
    expected = sim.p_src_buffer[56:64]
    received = pe.host_read_rx_bytes(8, 0)
    print (f"Serial OKPE received: {received}")
    print (f"Source data: {sim.p_src_buffer}")
    print (f"Expected: {expected}")

    data_valid =  received == expected 
    assert True  ==  data_valid, "Error: Serial OKPE failed to receive valid stream from peripheral!"

        # 4. Host Verification: Assert completion and inspect RX FIFO
    assert sim.done, "Timeout: Engine never asserted pe_done!"
    
    print("\n[TEST PASSED] OKPE Master successfully completed")
    asm.reset()  # Reset the assembler state for the next test
