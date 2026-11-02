# generic_peripheral_model.py
# Modified manually from spi_peripheral_model (LLM generated)
#
# Generic peripheral model presents 8 pins that can either receive
# or send data to OKPE
#
# API:
# pinconfig(byte_val): 
#   byte_val is a mask for pin0..7 direction. 0 is input, 1 is output
# write_bus()
#   drive tx_buf onto output pins
# sample()
#   read input pins to self.recv_buf[self.recv_buf_ptr], increment recv_buf_ptr
#   recv_buf_ptr resets to 0 if recv_buf_ptr > 32 
#   drive output pins to tx_buf values
# drive(byte_val)
#   set tx_buf to byte_val and drive output pins 
#
import sys
sys.path.append("..")
from test_framework import PinBus

class GenericPeripheralModel:
    """
    Can attach to PythonSimBus today, or CocotbBus tomorrow.
    """
    def __init__(self, bus: PinBus, p0=0, p1=1, p2=2, p3=3, p4=4, p5=5, p6=6, p7=7):
        self.bus = bus
        self.p0 = p0 
        self.p1 = p1 
        self.p2 = p2 
        self.p3 = p3 
        self.p4 = p4 
        self.p5 = p5 
        self.p6 = p6 
        self.p7 = p7 
        self.pins = [p7, p6, p5, p4, p3, p2, p1, p0]

        # Sample shifts 8 pins in recv_buf (32 byte circular buffer)
        self.recv_buf = [0] * 32 
        self.recv_buf_ptr = 0
        # Drive drives tx_buf onto the bus for peripheral output pins
        self.tx_buf = 0
        # Configure set the periph pin direction (in or out)
        self.pinconfig = 0
        

    def pinconfig(self, byte_val: int):
        """Pre-load the byte to shift out on MISO."""
        self.pinconfig = byte_val & 0xFF

    def write_bus(self):
        for i in range(8):
            val = (self.tx_buf >> (i+1)) & 1
            # output pins only
            if ((self.pinconfig >> i) & 1):
                self.buf.write_pin(i, val) 

    def set_tx_buf(self, byte_val: int):
        self.tx_buf = (byte_val & 0xFF)

    def read_recv_buf(self, bufidx: int) -> int:
        return self.recv_buf[bufidx]

    def latch_input(self, data: int):
        self.recv_buf[self.recv_buf_ptr] = data
        self.recv_buf_ptr = self.recv_buf_ptr + 1
        if self.recv_buf_ptr > 31:
            self.recv_buf_ptr = 0

    def read_recv_pin(self, pinidx: int) -> int:
        return ((self.recv_buf[self.recv_buf_ptr] >> pinidx) & 1)

    def sample(self):
        input_buf = 0
        output_buf = 0
        for i in range(8):
            print (f"pin: {i}")
            if ((self.pinconfig >> (i+1)) & 1) == 0: # input pins
                input_buf |= (self.bus.read_pin(self.pins[i]) << (i+1))
            else:
                output_buf |= (self.tx_buf << (i+1)) & 1

        self.latch_input(input_buf)
        self.drive(output_buf)

    def drive(self, byte_val: int):
        self.set_tx_buf(byte_val)
        self.write_bus()
