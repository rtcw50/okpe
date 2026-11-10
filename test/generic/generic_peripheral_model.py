# generic_peripheral_model.py
# Modified manually from spi_peripheral_model (LLM generated)
#
# Generic peripheral model presents 8 pins that can either receive
# or send data to OKPE
#
# API:
#
import sys
sys.path.append("..")
from test_framework import PinBus

class GenericPeripheralModel:
    """
    Can attach to PythonSimBus today, or CocotbBus tomorrow.
    """
    def __init__(self, bus: PinBus):
        self.bus = bus

        # Sample shifts a value into pinbuf, up to 32 bits 
        self.pinbuf : int  = [0] * 8 
        self.bits_shifted : int = 0


    # Shift bits into pinbuf
    def shift_pinval(self, pinidx: int, val: int):
        self.pinbuf[pinidx] = (self.pinbuf[pinidx] << 1) | (val & 1) 
        self.bits_shifted = self.bits_shifted + 1


    # Read pins in list from the bus to pinbuf, pinbuf is a 
    # circular buffer of int.bit_length() 
    def sample(self, pins: list, start: int = 0, stop: int = 1000):
        if (self.bus.pe.cycle >= start and self.bus.pe.cycle < stop):
            for pinidx in pins:
                pinval = self.bus.read_pin(pinidx)
                self.shift_pinval(pinidx, pinval)

    # drive pins to a value, input: {pinidx:value, pinidx:value,... }
    def drive(self, pins: dict, start: int = 0, stop: int = 1000):
        if (self.bus.pe.cycle >= start and self.bus.pe.cycle < stop):
            for pin,value in pins.items():
                print(f"Peripheral driving GPIO{pin} with value {value} at cycle {self.bus.pe.cycle}")
                self.bus.write_pin(pin, value)

    # return the bit value in pinbuf for pinidx at bit position at_position
    def get_pinbuf_value_at(self, pinidx: int, at_position: int) -> int:
        return (self.pinbuf[pinidx] >> at_position) & 1 

    # return the entire value of pinbuf for pinidx
    def get_pinbuf_value(self, pinidx: int):
        return self.pinbuf[pinidx]
        
