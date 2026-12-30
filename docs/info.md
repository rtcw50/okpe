<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This is OKPE, a serial protocol engine. OKPE is a programmable device
that runs a sequence of segment descriptors. An OKPE "program" 
consists of a sequence of 16-bit words in segment memory of the
device. The first four words are called the configuration preamble.
The remaining words are segments descriptors. The available memory
for the preamble and descriptors is 32 16-bit words. A transmit buffer,
called TX_BUF, is 32 8-bit bytes. A receiver buffer, called RX_BUF,
is 32 8-bit bytes. 

The configuration preamble contains 3 configuration words and 1
reserved word for future use. The configuration words are CFG_CLK
which defines the baud rate of the serial interface. The CFG_PINMUX
defines the assignment of pins to the 8-pin IO bus and other features
The CFG_PINS configuration defines the IO state of the 8-bit IO bus 
(input, output, open-drain).

Segment descriptors follow the configuration words and are further 
classified by their type: CONST, DATA, CONTROL, or WAIT. CONST
segment output a constant waveform. DATA segments shift data out
or read data in from internal transmit and receive buffers. 
CONTROL segments allow jumps and loops to be defined. WAIT segments
stall the machine until an event on a pin occurs.

OKPE is designed with the Tiny Tapeout pinout. 8 bidirectional IO pins
serve as the pins for the external serial interface. 8 Tiny Tapeout output
pins serve to received signals from the OKPE core to a host controller interface. 
The 8 Tiny Tapeout input pins support a protocol where the host controller interface
can load OKPE memory and send the OKPE core signals.


## How to test

The OKPE project contains both a python-based simulator and a SystemVerilog RTL representation.
The project also contains a python assembler and disassembler.

To test the assembler, disassembler, and python simulator (okpe_sim.py), cd to okpe/simasm/test and
and type "./run.sh". This will run the simulator, assembler, and disassembler tests. The tests
contain python models of various serial protocol device including jtag, i2c, spi, and uart.
A generic serial model is also present. "./clean.sh" will clean up generated .vcd files.

To test the RTL, cd to okpe/test and type "make". These are cocotb-based tests that use the same
python-based serial protocol models used by the python simulator.  The tests
require the Icarus iverilog simulator. The tests can also be run on the RTL with
"SIM=verilator make" which is slightly faster.

Gate-level tests run with "make -B GATES=yes".


## External hardware

No particular hardware is required to use OKPE. But, obviously,
OKPE is designed to connect to the outside world's varied serial peripherals.
The [Test Folder](../test) contains a variety of test protocols.
Also the [Examples Folder](../examples) contain examples of OKPE, both
in simulation and on the FPGA.


