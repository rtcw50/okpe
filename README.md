# OKPE 
**OK** **P**rotocol **E**ngine: a general purpose, programmable serial protocol engine.
It's not great, it is just "OK".

# Introduction

OKPE is an experimental hardware design of a generic serial protocol engine. 
That is, I'm designing an ASIC or a module that can be an SPI, I2C, CAN, or 
other serial peripheral or controller by means of a programmable device. Initially, I 
targeted a device with 8 GPIO pins. The engine will consist of one independent 
generator, but architected such that additional GPIO pins and protocol engines 
could be added in the future. 

This is a second iteration of OKPE. The first iteration was abandoned after 
discovering that it borrowed too heavily from prior art defined by Raspberry PI PIO design. 
Working with Gemini 3.8 Flash LLM, I found it duplicated many of PIO's 
patent protected ideas.  So OKPE is a new design, with LLM suggested changes
to avoid PIO patents (it has not been reviewed by any legal authority, however).

The design represents protocols as a series of segment descriptors. Each
descriptor will represent some portion of the protocol signalling requirements.
It uses byte-addressable FIFOs and 8-bit shift registers for serialization/
de-serialization. See the architecture document [OKPE Architecture](./docs/architecture.md) 
for the architecture details.

A goal is to be small: 1K to 2K gates, excluding memory. 

## Use of LLM Models in the Design
Gemini 3.8 Flash, Gemini Argon 4 and
Deepseek V4.1 Flash 1214 were mainly used to assist in thGe design. 
After discarding ideas that too closely resembled Raspberry PI's PIO 
design and presented by Gemini with choices that avoided possible
patent infringement, I chose an architecture consisting of 16-bit 
descriptor (instruction) words and byte-addressable FIFOs and 8-bit shift
registers to handle the serialization and de-serialization of data.
This was very much a collaborative effort between the human programmer (me)
and the AI models. After the initial discussions, I constructed an architecture
specification manually with assistance on content, diagrams, and formatting
from the LLM. I allowed the model to generate a python simulator and,
eventually, the SystemVerilog code from the python simulator. I added minor
enhancements to the python simulator (load_int_list) and a few other
tweaks in the VCD generator. The model generated
the assembler and disassembler. I added some features to the assembler: macro local
labels and symbolic equates. 

In all cases, my role was to guide the model,
suggest usability improvements, suggest ideas for feature improvement, and 
general architecture improvements, such as encoding suggestions. One
particular feature I suggested was JTAG mode, where the the TMS pin
automatically de-asserted at the end of a shift stream. This makes
the JTAG programs more compact.  

Nearly all the tests were manually written to make sure
I knew what the model had done and correct its errors. Some assistance from 
the model was used to debug the tests. For testing, I developed the 
most of the peripheral models to test against. The LLM generated the i2c
peripheral model. Most of the other peripheral models were 
manually written to fully understand the serial protocol being tested.


# Development Process 

Here's the process flow followed:

* Phase 1: Architecture Definition 
     * Write architecture document
     * Define segment semantics and system operation (Define 16-bit encoding + write a simple Python text assembler)
* Phase 2: Assembler and Cycle-Accurate Python Simulator
     * Define and implement the "assembly" syntax for segments
     * Implement assembler and simulator 
     * Implement test bench suitable for use in software and Verilog simulation.
     * Develop python peripheral models to tests OKPE against (uart, spi, and others)
* Phase 3: HDL Implementation 
     * Implement a hardware realization of the architecture
* Phase 4: Co-Simulation with Verilator / Icarus verilog / Cocotb
     * Port python simulator tests to Cocotb tests 
* Phase 5: Hardware realization via Tiny Tapeout flow (tt_tool.py --harden)
     * Local and github workflow clean hardening runs
* Phase 6: Tiny Tapeout FPGA realization
     * Develop the RP2 host driver code to download sequencer code and run OKPE
     * Generate real waveforms verified by a logic analyzer
     * Connect an MCU supporting various serial protocols to verify real world correctness
* Phase 7: Submit the design  

# Project Map 

Here's the directory layout of the OKPE project:
```
├── docs                               - The documentation directory
├── examples                           - FPGA Examples
│   ├── host_interface                 - The hardware interface python module 
│   └── sanity                         - The "sanity" example, run this first on the FPGA
├── simasm                             - Python simulator, segment assembler, segment disassembler
│   └── test                           - Test folder for python simulator, assembler, disassembler
│       ├── asm                        - assembler tests
│       ├── generic                    - A generic serial peripheral for testing written in python
│       ├── i2c                        - An i2c serial peripheral written in python
│       ├── jtag                       - A JTAG serial peripheral written in python 
│       ├── spi                        - An SPI and QuadSPI peripheral
│       └── uart                       - A UART peripheral written in python
├── src                                - The RTL files for the design
├── test                               - Cocotb tests for RTL and gate-level RTL tests
│   ├── generic                        - Tests from the python simulator ported to cocotb
│   ├── i2c
│   ├── jtag
│   ├── sanity
│   ├── spi
│   └── uart
└── utils                              - Miscellaneous scripts
```

# Documentation Map
The following documents are in the okpe/docs directory.


| Document | Description |
|---|---|
| [OKPE Architecture](./docs/architecture.md) | Detailed description of OKPE's architecture and instruction set |
| [Assembler Manual](./docs/assembler.md) | Describes how to use the assembler |
| [Disassembler Manual](./docs/disassembler.md) | Describes how to use the disassembler |
| [Hardware Implementation](./docs/hardware_implementation.md) | Describes the tt_host_bridge protocol and FPGA board bring up |
| [Test Plan](./docs/test_plan.md) | Describes the test plan to verify functionality |
| [Tiny Tapeout Info](./docs/info.md) | The requisite Tiny Tapeout documentation file which repeats much of this README.md file |
| [Synthesis and Layout Notes](./docs/synthesis_and_layout.md) | Notes on local hardening to GDSII |



# Brief Architecture Overview
A system diagram of the OKPE system:

```

                           HOST CPU / SYSTEM BUS
              (Byte / Half-Word / Word Read & Write Interface)
                                     │
         ┌───────────────────────────┼───────────────────────────┐
         │                           │                           │
         ▼                           ▼                           ▼
┌─────────────────┐         ┌─────────────────┐         ┌─────────────────┐
│    DESC_RAM     │         │     TX_BUF      │         │     RX_BUF      │
│  0x00 .. 0x3F   │         │  0x40 .. 0x5F   │         │  0x60 .. 0x7F   │
│ (32x16b Words)  │         │   (32 Bytes)    │         │   (32 Bytes)    │
└────────┬────────┘         └────────┬────────┘         └────────▲────────┘
         │                           │◄── TX_PTR[4:0]            │◄── RX_PTR[4:0]
         │ 16-bit Bus                ▼                           │
         │                  ┌─────────────────┐         ┌────────┴────────┐
         ├─────────────────►│  TX_HOLD (8b)   │         │  RX_HOLD (8b)   │
         │ (Preamble Load)  └────────┬────────┘         └────────▲────────┘
         ▼                           │ Parallel                  │ Parallel
┌─────────────────┐                  ▼ Load                      │ Dump
│ Static Config   │         ┌─────────────────┐         ┌────────┴────────┐
│ memory          │         │   TX_SR (8b)    │         │   RX_SR (8b)    │
│ • CFG_CLK       │         │ (1/2/4b Shift)  │         │ (1/2/4b Sample) │
│ • CFG_PINS      │         └────────┬────────┘         └────────▲────────┘
│ • CFG_PINMUX    │                  │                           │
└────────┬────────┘                  │     ┌─────────────────────┘
         │                           ▼     │
         │        ┌────────────────────────┴─────────────────────┐
         │        │        Prefetch Sequencer & Control FSM      │
         │        │  • PC (5b), CUR_SEG (16b), NEXT_SEG Prefetch │
         │        │  • TICK_CNT (7b), BIT_CNT (3b), LOOP_CNT (4b)│
         │        └──────┬───────────────────────────────┬───────┘
         │               │                               │
         ▼               ▼                               ▼
┌─────────────────────────────┐                 ┌─────────────────────────┐
│  Fractional Baud Generator  │                 │   Host Control/Status   │
│  • 8b Int + 8b Frac Divider │                 │  • pe_start / pe_abort  │
│  • Phase 0 / Phase 1 Gen    │                 │  • pe_busy  / pe_done   │
└────────────────┬────────────┘                 │  • tx/rx_half_strobe    │
                 │                              │  • tx/rx_buf_half       │
                 ▼                              └─────────────────────────┘
┌─────────────────────────────────────────────────────────────────────────┐
│                    8-Pin Crossbar & Pad Controller                      │
│  • SCLK Gen (CPOL/CPHA), CS_N Gen, DATA[3:0] Lane Steering, GPIO_WR     │
│  • Per-Pin Mode Control: Input (Hi-Z), Push-Pull, Open-Drain            │
└────┬─────────┬─────────┬─────────┬─────────┬─────────┬─────────┬────────┘
     │         │         │         │         │         │         │
     ▼         ▼         ▼         ▼         ▼         ▼         ▼
   GPIO0     GPIO1     GPIO2     GPIO3     GPIO4     GPIO5   GPIO6..7
```

OKPE executes segment descriptors that define the waveforms to be 
generated or read into the pins of the 8-bit GPIO port. 
OKPE consists of 3 RAM areas: DESC_RAM, TX_BUF, RX_BUF.

DESC_RAM holds the configuration preamble and the segment descriptors.
DESC_RAM is 16-bit word addressed. The OKPE "program" resides in
DESC_RAM.

TX_BUF is a 32-byte FIFO that holds the data to be transmitted
via the 8-bit shift register. RX_BUF is a 32-byte FIFO holding 
the data received from the shift register input pins.

A sequence of segment descriptors controls how the data is 
transmitted and received. The segment descriptors are 16-bit
instruction words in DESC_RAM and fully described in the 
[OKPE Architecture](./docs/architecture.md).
DESC_RAM must contain the configuration preamble in the 
first four words of DESC_RAM memory. Upon startup, the
configuration preamble is read. Optionally, a startup
may skip the configuration preamble if OKPE was previously
configured.

## Configuration Preamble
The configuration preamble consists of 3 directives (the
fourth word is reserved for future use).
   * CFG_CLK     - defines the baud rate of serial clock pins (a system clock divider)
   * CFG_PINS    - defines the input/output status of the 8 GPIO pins (in, out, open-drain) 
   * CFG_PINMUX  - defines the CS_N, SCLK, DATA pin assignments as well as polarity/phase and data endianess

## Segment Descriptors

There are four types of segment descriptors: CONST_SEG, DATA_SEG, WAIT_SEG, CTRL_SEG.
   * CONST_SEG - defines a constant signal on a pin
   * DATA_SEG  - defines how data is shifted in or out of a pins or pins
   * WAIT_SEG  - waits for an pin transition
   * CTRL_SEG  - Used for segment loops and jumps and also GPIO on pins

### CONST_SEG Example
```
CONST_SEG  CS=0  CLK=ON   OE=1  VAL=1  TICKS=20
```
Here a clock is driven for 20 ticks (CLK=ON TICKS=20, at a frequency defined by the CFG_CLK configuration)
The CS pin is held low (CS=0), and the data value (1) is driven (OE=1, VAL=1 on the DATA0 pin defined by CFG_PINMUX) 

### DATA_SEG Example
```
DATA CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=80
```
Here a clock is driven for 80 ticks (CLK=1, TICKS=80 at a frequency by the CFG_CLK configuration).
The CS pin is held low during the entire tick count (CS=0).
The data is transmitted (driven out, MODE=TX) on a single pin (LANES=1).
The data is driven out via the DATA0 pin (as defined by CFG_PINMUX configuration).
PIN_SEL=0 says use DATA0 in this case. PIN_SEL=1 would select DATA1 for as the transmit
case. The architecture document has more details on PIN_SEL and how it is used for
full-duplex communication.

### CTRL_SEG Example
```
byte_xfer:
<body of kernel>
LOOP  4, byte_xfer NOTIFY RST_RX
```
Here the sequencer loops 4 times over the kernel body. The
kernel body gets executed 5 times. At the finish of the loop
NOTIFY sets OKPE's pe_done signal. RST_RX resets the RX_PTR to 0. 

### WAIT_SEG Example
```
WAIT  CS=0 CLK=0 OE=0 POL=0 PIN=GPIO2 TIMEOUT=10
```

Here, we wait for the GPIO2 pin to transition to (PIN=GPIO2, POL=0).
The pin is sampled every system clock (not at the baud rate).
We maintain the data pins in input state (OE=0).
The clock is held at its idle state (CLK=0).
The CS pins is held low during the wait (CS=0).
Wait a maximum of 10 baud tick before advancing to the next
segment anyway (TIMEOUT=10).


# A Complete Simulation Example

The OKPE simulator, okpe_sim.py, is a cycle-accurate simulator 
that is useful for demonstrating how OKPE works. OKPE's tests
were first developed on the OKPE simulator and then ported to
cocotb for RTL testing. 

The simulator, assembler, and disassembler reside in okpe/simasm.
Any modern Python distribution should work. This example was developed
with Python 3.12.3.

We'll go through the steps to build and run the program in simulation.

### The Program

The program that we'll build is (line numbers added for reference):
```
loopback.asm: 

1 |; Start preamble
2 |CFG_CLK INT=4 FRAC=0
3 |CFG_PINS P0=IO P1=IO P2=IO P3=IN P4=IN P5=IN P6=IN P7=IN 
4 |CFG_PINMUX CS=GPIO1 SCLK=GPIO0 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
5 |CFG_RESERVED 0x0000
6 |
7 |; Start descriptor segments
8 |DATA_SEG CS=0 CLK=1 MODE=TXRX LANES=1 PIN_SEL=0 TICKS=16
9 |DONE NOTIFY RST_TX RST_RX
```
OKPE programs start with a configuration preamble in the first
four words.

**Line 2:** 

**CFG_CLK INT=4 FRAC=0**

CFG_CLK sets the system clock dividers that determine the baud rate.
The default simulator system clock frequency is 20Mhz. If the simulator
is instantiated in a script, then you can pass a 'sys_clk_hz' parameter.
```
sim = OKPESimulator(sys_clk_hz=1_000_000) # 1Mhz system clock
```

**Line 3:**

**CFG_PINS P0=IO P1=IO P2=IO P3=IN P4=IN P5=IN P6=IN P7=IN**

CFG_PINS defines GPIO0,GPIO1,and GPIO2 as input/output pins. The remaining
pins are high-z inputs.

**Line 4:**

**CFG_PINMUX CS=GPIO1 SCLK=GPIO0 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB**

CFG_PINMUX assigns CS to GPIO1, SCLK (the serial clock) to GPIO0 and the 
first data bit to GPIO2. We'll see later that only 1 data pin is used in this
example. The data is transmitted MSB first.

**Line 8:**

**DATA_SEG CS=0 CLK=1 MODE=TXRX LANES=1 PIN_SEL=0 TICKS=16**

The DATA_SEG will clock 16 times, shift whatever is in the TX_BUF to the 
data pin (GPIO2). For this example the MODE is TXRX which is a loopback
mode where the transmitted data is read back into the receive (RX_BUF)
buffer. This example is convenient as it shows how OKPE operates without
the need for an external peripheral device attached to the GPIO pins.

**Line 9:**

**DONE NOTIFY RST_TX RST_RX**

The DONE instruction is a CTRL_SEG instruction instructing OKPE to
return to the idle state. NOTIFY asserts the pe_done signal so a 
host knows the kernel has completed. RST_TX and RST_RX resets the
RX_PTR and TX_PTR (pointers to received and transmit buffers)
to zero. 

### Assembling the program

```
$ python ../../simasm/okpe_asm.py loopback.asm -o loopback.hex
Assembled 6 words -> loopback.hex
$ cat loopback.hex
0400 // [0x00] CFG_CLK INT=4 FRAC=0
0015 // [0x01] CFG_PINS P0=IO P1=IO P2=IO P3=IN P4=IN P5=IN P6=IN P7=IN 
0405 // [0x02] CFG_PINMUX CS=GPIO1 SCLK=GPIO0 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
0000 // [0x03] CFG_RESERVED 0x0000
580F // [0x04] DATA_SEG CS=0 CLK=1 MODE=TXRX LANES=1 PIN_SEL=0 TICKS=16
CE00 // [0x05] DONE NOTIFY RST_TX RST_RX
```

### Simulating the program

```
$ python ../../simasm/okpe_sim.py -h
usage: okpe_sim.py [-h] [-v VCD] [-l [LOG]] [--tx [TX ...]] [--rx-len RX_LEN]
                   [--max-cycles MAX_CYCLES]
                   hexfile

OKPE Cycle-Accurate Simulator

positional arguments:
  hexfile               Input .hex file generated by okpe_asm.py

options:
  -h, --help            show this help message and exit
  -v VCD, --vcd VCD     Output VCD filename (default: okpe2.vcd)
  -l [LOG], --log [LOG]
                        Enable logging: --log FILE | --log
  --tx [TX ...]         Hex bytes to preload into TX_BUF (e.g. --tx 0x55 0xAA)
  --rx-len RX_LEN       Number of RX_BUF bytes to print after completion
  --max-cycles MAX_CYCLES
                        Maximum system clock cycles to simulate


$ python ../../simasm/okpe_sim.py loopback.hex --vcd loopback.vcd --tx 0xA5 0x3C --rx-len 2 -l
[INFO] Preloaded TX_BUF (2 bytes): ['0xA5', '0x3C']
[INFO] Starting execution
[INFO] Simulation finished in 72 cycles. State=IDLE
[INFO] RX_BUF[0..1]: ['0xA5', '0x3C']
[INFO] Wrote waveform to loopback.vcd
```
Finally, use gtkwave to look at the signals.

![loopback VCD](./examples/sim/loopback_sim.png)

























