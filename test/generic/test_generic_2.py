import os
import sys
import pytest
import inspect
import random
import asyncio

sys.path.append("..")
sys.path.append("../../simasm")

from okpe_asm import OKPE2Assembler
from okpe_sim import OKPE2Simulator
from test_framework import PythonSimBus, PinBus
from generic_peripheral_model import GenericPeripheralModel
from generic_serial_model import GenericSerialModel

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
        self.pe = pe
        self.periph = periph
        self.done = False
        self.half_strobe_event = asyncio.Event()

        # Preload the full 32-byte TX_BUF (Bytes 0..31)
        self.pe.host_write_tx_bytes(self.src_buffer[:32], offset=0)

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
                self.half_strobe_event.set()
                await asyncio.sleep(0)

            if self.pe.pe_done == 1:
                self.done = True

        # Step one extra cycle so pe_done pulse return-to-zero is visible in VCD
        self.pe.step_cycle()
        # Wake up the refill task so it can exit cleanly when self.done is True
        self.half_strobe_event.set()


async def fill_write_trigger(sim: Simulator):
    """Host interrupt handler coroutine that refills the inactive 16B half-buffer."""
    while not sim.done:
        await sim.half_strobe_event.wait()
        sim.half_strobe_event.clear()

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
    DATA CLK=1 CS=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=64
    LOOP 7,start_frame ; 1 initial pass + 7 loop passes = 8 passes *  8 bytes = 64 bytes 
    DONE NOTIFY
    """

 # Assemble and load
    pe,asm = asm_and_load(prog)
    p_mode = 1 # periph is receiving data, RX mode, on DATA0 (pin 2)
    p_clk_pin = 0
    p_rx_pin = 2
    p_tx_pin = 3

    # Attach Bus and Peripheral Model
    bus = PythonSimBus(pe)
    # Large input shift register to collect 64 byte stream
    periph = GenericSerialModel(bus,512,p_mode,p_clk_pin,p_rx_pin,p_tx_pin)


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
